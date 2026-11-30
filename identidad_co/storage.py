import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    LargeBinary,
    MetaData,
    String,
    Table,
    and_,
    create_engine,
    delete,
    event,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.engine import make_url

from .config import Settings
from .models import Identity, Intake, LookupRequest, LookupResponse

SCHEMA = "identidad_api"
metadata = MetaData(schema=SCHEMA)
clients = Table(
    "clientes", metadata,
    Column("id", String(36), primary_key=True),
    Column("nombre", String(120), nullable=False),
    Column("creditos", BigInteger, nullable=False),
    CheckConstraint("creditos >= 0"),
)
keys = Table(
    "claves", metadata,
    Column("id", String(36), primary_key=True),
    Column("cliente_id", ForeignKey(clients.c.id), nullable=False),
    Column("hash", LargeBinary(32), unique=True, nullable=False),
    Column("activa", Boolean, nullable=False),
)
grants = Table(
    "autorizaciones", metadata,
    Column("id", String(36), primary_key=True),
    Column("cliente_id", ForeignKey(clients.c.id), nullable=False),
    Column("documento_hash", LargeBinary(32)),
    Column("referencia_hash", LargeBinary(32)),
    Column("contenido", LargeBinary),
    Column("vence_en", BigInteger, nullable=False),
)
Index("autorizaciones_vencimiento", grants.c.vence_en)
receipts = Table(
    "idempotencia", metadata,
    Column("cliente_id", ForeignKey(clients.c.id), primary_key=True),
    Column("solicitud_hash", LargeBinary(32), primary_key=True),
    Column("autorizacion_id", ForeignKey(grants.c.id), nullable=False),
    Column("vence_en", BigInteger, nullable=False),
    Column("saldo", BigInteger, nullable=False),
)
Index("idempotencia_vencimiento", receipts.c.vence_en)
audit = Table(
    "auditoria", metadata,
    Column("id", String(36), primary_key=True),
    Column("cliente_id", ForeignKey(clients.c.id), nullable=False),
    Column("autorizacion_id", ForeignKey(grants.c.id), nullable=False),
    Column("evento", String(24), nullable=False),
    Column("instante", BigInteger, nullable=False),
)
Index("auditoria_instante", audit.c.instante)


class Denial(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def epoch() -> int:
    return int(time.time())


def key_digest(key: str) -> bytes:
    return hashlib.sha256(key.encode()).digest()


class Store:
    def __init__(self, settings: Settings):
        self.master_key = settings.master_key
        key = hmac.digest(self.master_key, b"identidad-co:encryption:v1", "sha256")
        self.cipher = Fernet(base64.urlsafe_b64encode(key))
        url = make_url(settings.database_url)
        self.sqlite = url.get_backend_name() == "sqlite"
        if not self.sqlite and url.drivername != "postgresql+psycopg":
            raise ValueError("Usa una URL sqlite o postgresql+psycopg.")
        if self.sqlite:
            if not url.database or url.database == ":memory:":
                raise ValueError("SQLite requiere una ruta de archivo persistente.")
            path = Path(url.database)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            except FileExistsError:
                pass
        self.engine = create_engine(url, pool_pre_ping=True)
        if self.sqlite:
            self.engine = self.engine.execution_options(schema_translate_map={SCHEMA: None})

            @event.listens_for(self.engine, "connect")
            def configure_sqlite(connection, _record):
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("PRAGMA busy_timeout=5000")

    def initialize(self) -> None:
        if self.sqlite:
            with self.engine.connect() as connection:
                connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        with self.write() as connection:
            if not self.sqlite:
                connection.execute(text("CREATE SCHEMA IF NOT EXISTS identidad_api"))
                connection.execute(text("REVOKE ALL ON SCHEMA identidad_api FROM PUBLIC"))
            metadata.create_all(connection)
            if not self.sqlite:
                for table in metadata.sorted_tables:
                    connection.execute(text(f"ALTER TABLE identidad_api.{table.name} ENABLE ROW LEVEL SECURITY"))

    def check(self) -> None:
        with self.engine.connect() as connection:
            connection.execute(select(clients.c.id).limit(1))

    @contextmanager
    def write(self):
        with self.engine.connect() as connection:
            if self.sqlite:
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def _fingerprint(self, kind: str, client: str, value: str) -> bytes:
        return hmac.digest(self.master_key, f"{kind}:{client}:{value}".encode(), "sha256")

    def _client_lock(self, connection, client: str):
        statement = select(clients).where(clients.c.id == client)
        if not self.sqlite:
            statement = statement.with_for_update()
        return connection.execute(statement).mappings().first()

    @staticmethod
    def _key_for(connection, client: str) -> dict:
        key = "idco_" + secrets.token_urlsafe(32)
        key_id = str(uuid4())
        connection.execute(insert(keys).values(id=key_id, cliente_id=client, hash=key_digest(key), activa=True))
        return {"cliente_id": client, "clave_id": key_id, "api_key": key}

    def create_client(self, name: str, credits: int) -> dict:
        with self.write() as connection:
            client = str(uuid4())
            connection.execute(insert(clients).values(id=client, nombre=name, creditos=credits))
            return self._key_for(connection, client)

    def issue_key(self, client: str) -> dict:
        with self.write() as connection:
            if not self._client_lock(connection, client):
                raise ValueError("Cliente inexistente.")
            return self._key_for(connection, client)

    def revoke_key(self, key_id: str) -> bool:
        with self.write() as connection:
            client = connection.execute(select(keys.c.cliente_id).where(keys.c.id == key_id)).scalar_one_or_none()
            if client is None:
                return False
            self._client_lock(connection, client)
            return bool(connection.execute(update(keys).where(keys.c.id == key_id).values(activa=False)).rowcount)

    def add_credits(self, client: str, quantity: int) -> int:
        with self.write() as connection:
            result = connection.execute(
                update(clients).where(clients.c.id == client)
                .values(creditos=clients.c.creditos + quantity).returning(clients.c.creditos),
            ).scalar_one_or_none()
            if result is None:
                raise ValueError("Cliente inexistente.")
            return result

    @staticmethod
    def _event(connection, client: str, grant: str, event_type: str, timestamp: int) -> None:
        connection.execute(insert(audit).values(
            id=str(uuid4()), cliente_id=client, autorizacion_id=grant, evento=event_type, instante=timestamp,
        ))

    def register(self, client: str, intake: Intake, duration: int) -> str:
        with self.write() as connection:
            if not self._client_lock(connection, client):
                raise ValueError("Cliente inexistente.")
            return self._insert_grant(connection, client, intake, duration)

    def _insert_grant(self, connection, client: str, intake: Intake, duration: int) -> str:
        grant = str(uuid4())
        timestamp = epoch()
        data = Identity(nombres=intake.nombres, apellidos=intake.apellidos, fuente=intake.fuente)
        content = self.cipher.encrypt(json.dumps({"datos": data.model_dump(), "finalidad": intake.finalidad}).encode())
        connection.execute(insert(grants).values(
            id=grant, cliente_id=client, contenido=content, vence_en=timestamp + duration,
            documento_hash=self._fingerprint("cc", client, intake.numero_documento),
            referencia_hash=self._fingerprint("referencia", client, intake.referencia_autorizacion),
        ))
        self._event(connection, client, grant, "registro", timestamp)
        return grant

    def revoke_grant(self, grant: str) -> bool:
        with self.write() as connection:
            client = connection.execute(select(grants.c.cliente_id).where(grants.c.id == grant)).scalar_one_or_none()
            if client is None:
                return False
            self._client_lock(connection, client)
            self._remove_grant(connection, client, grant)
            return True

    def _remove_grant(self, connection, client: str, grant: str) -> None:
        connection.execute(update(grants).where(grants.c.id == grant).values(
            contenido=None, documento_hash=None, referencia_hash=None,
        ))
        connection.execute(delete(receipts).where(receipts.c.autorizacion_id == grant))
        self._event(connection, client, grant, "revocacion", epoch())

    def purge(self, audit_days: int) -> dict:
        timestamp = epoch()
        with self.write() as connection:
            expired = connection.execute(
                update(grants).where(grants.c.vence_en <= timestamp, grants.c.contenido.is_not(None))
                .values(contenido=None, documento_hash=None, referencia_hash=None),
            ).rowcount
            replay = connection.execute(delete(receipts).where(receipts.c.vence_en <= timestamp)).rowcount
            log = connection.execute(delete(audit).where(audit.c.instante <= timestamp - audit_days * 86400)).rowcount
        return {"registros_depurados": expired, "recibos_depurados": replay, "eventos_depurados": log}

    @staticmethod
    def _authenticate(connection, api_key: str) -> str:
        if len(api_key) == 48 and api_key.startswith("idco_"):
            client = connection.execute(
                select(keys.c.cliente_id).where(keys.c.hash == key_digest(api_key), keys.c.activa),
            ).scalar_one_or_none()
            if client is not None:
                return client
        raise Denial(401, "clave_invalida", "La API Key es obligatoria o inválida.")

    def balance(self, api_key: str) -> int:
        with self.engine.connect() as connection:
            client = self._authenticate(connection, api_key)
            return connection.execute(select(clients.c.creditos).where(clients.c.id == client)).scalar_one()

    def lookup(self, api_key: str, request: LookupRequest, request_key: str | None) -> LookupResponse:
        grant_id = str(request.autorizacion_id)
        with self.write() as connection:
            client = self._authenticate(connection, api_key)
            account = self._client_lock(connection, client)
            self._authenticate(connection, api_key)
            timestamp = epoch()
            record = connection.execute(select(grants).where(
                grants.c.id == grant_id,
                grants.c.cliente_id == client,
                grants.c.documento_hash == self._fingerprint("cc", client, request.numero_documento),
                grants.c.vence_en > timestamp,
                grants.c.contenido.is_not(None),
            )).mappings().first()
            if record is None:
                raise Denial(404, "registro_no_disponible", "No hay un registro autorizado vigente para esta consulta.")

            receipt_where = None
            replay = None
            if request_key is not None:
                digest = self._fingerprint("idempotencia", client, request_key)
                receipt_where = and_(receipts.c.cliente_id == client, receipts.c.solicitud_hash == digest)
                replay = connection.execute(select(receipts).where(receipt_where, receipts.c.vence_en > timestamp)).mappings().first()
                if replay and replay["autorizacion_id"] != grant_id:
                    raise Denial(409, "idempotencia_en_conflicto", "La clave de idempotencia ya está vinculada a otra consulta.")
            if replay is None and account["creditos"] == 0:
                raise Denial(402, "sin_creditos", "El cliente se quedó sin créditos.")

            identity = Identity.model_validate(json.loads(self.cipher.decrypt(record["contenido"]))["datos"])
            balance = replay["saldo"] if replay else account["creditos"] - 1
            if replay is None:
                connection.execute(update(clients).where(clients.c.id == client).values(creditos=balance))
                if receipt_where is not None:
                    connection.execute(delete(receipts).where(receipt_where))
                    connection.execute(insert(receipts).values(
                        cliente_id=client, solicitud_hash=digest, autorizacion_id=grant_id,
                        vence_en=min(timestamp + 86400, record["vence_en"]), saldo=balance,
                    ))
                self._event(connection, client, grant_id, "consulta", timestamp)
            return LookupResponse(
                **identity.model_dump(), nombre_completo=f"{identity.nombres} {identity.apellidos}",
                autorizacion_id=grant_id, creditos_restantes=balance,
                datos_vigentes_hasta=datetime.fromtimestamp(record["vence_en"], timezone.utc),
            )

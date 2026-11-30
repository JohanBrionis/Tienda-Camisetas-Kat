import base64
import hmac
import json
import os
import secrets
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import insert, select, update
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .app import create_app
from .config import Settings
from .models import Document, Intake, LookupRequest, Name
from .storage import Denial, Store, clients, epoch, grants, key_digest, keys

CLIENT_ID = str(UUID(int=1))
VALID_DAYS = 60


class PersonalIntake(Document):
    nombres: Name
    apellidos: Name
    confirmo_datos_propios: Literal[True]


def local_settings(directory: Path | None = None) -> Settings:
    if directory is None:
        windows_appdata = os.environ.get("LOCALAPPDATA")
        if windows_appdata:
            directory = Path(windows_appdata) / "IdentidadColombia"
        else:
            directory = Path.home() / ".local" / "share" / "identidad-colombia"
    directory = directory.resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    key_file = directory / "clave-personal"
    try:
        handle = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = key_file.read_bytes()
    else:
        key = secrets.token_bytes(32)
        with os.fdopen(handle, "wb") as file:
            file.write(key)
    if len(key) != 32:
        raise ValueError("La clave del perfil local está incompleta. Revisa la carpeta de datos.")
    return Settings(f"sqlite:///{(directory / 'personal.sqlite3').as_posix()}", key)


def _grant_id(connection, *, active: bool = True) -> str | None:
    query = select(grants.c.id).where(grants.c.cliente_id == CLIENT_ID, grants.c.contenido.is_not(None))
    if active:
        query = query.where(grants.c.vence_en > epoch())
    return connection.execute(query).scalar_one_or_none()


def create_personal_app(settings: Settings) -> FastAPI:
    app = create_app(settings)
    # El lanzador escucha en 127.0.0.1. Este control también evita accesos con un dominio externo.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])

    token = secrets.token_urlsafe(32)
    app.state.personal_path = f"/personal/{token}"
    digest = hmac.digest(settings.master_key, b"identidad-co:personal:api-key:v1", "sha256")
    api_key = "idco_" + base64.urlsafe_b64encode(digest).decode().rstrip("=")
    template = files("identidad_co").joinpath("personal.html").read_text(encoding="utf-8")
    store = Store(settings)
    try:
        store.initialize()
        store.purge(90)
    finally:
        store.engine.dispose()

    def require_page(header: Annotated[str, Header(alias="X-Identidad-Local")] = "") -> None:
        if not secrets.compare_digest(header.encode(), token.encode()):
            raise Denial(403, "pagina_requerida", "Abre la página de consulta local antes de continuar.")

    @app.get(app.state.personal_path, include_in_schema=False)
    def page(request: Request) -> HTMLResponse:
        with request.app.state.store.engine.connect() as connection:
            configured = _grant_id(connection) is not None
        context = json.dumps({"token": token, "registrado": configured})
        return HTMLResponse(
            template.replace("__CONTEXTO_PERSONAL__", context),
            headers={"X-Frame-Options": "DENY", "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'"},
        )

    @app.post("/personal/registro", dependencies=[Depends(require_page)], include_in_schema=False)
    def register(data: PersonalIntake, request: Request):
        store = request.app.state.store
        intake = Intake(
            numero_documento=data.numero_documento, nombres=data.nombres, apellidos=data.apellidos,
            fuente="registro_cliente", referencia_autorizacion=str(uuid4()), finalidad="Consulta de mis propios datos",
        )
        with store.write() as connection:
            if store._client_lock(connection, CLIENT_ID) is None:
                connection.execute(insert(clients).values(id=CLIENT_ID, nombre="Perfil personal", creditos=VALID_DAYS))
                connection.execute(insert(keys).values(
                    id=str(uuid4()), cliente_id=CLIENT_ID, hash=key_digest(api_key), activa=True,
                ))
            else:
                connection.execute(update(clients).where(clients.c.id == CLIENT_ID).values(creditos=VALID_DAYS))
            previous = _grant_id(connection, active=False)
            if previous is not None:
                store._remove_grant(connection, CLIENT_ID, previous)
            store._insert_grant(connection, CLIENT_ID, intake, VALID_DAYS * 86400)
        return {"estado": "guardado"}

    @app.post("/personal/consulta", dependencies=[Depends(require_page)], include_in_schema=False)
    def lookup(data: Document, request: Request):
        store = request.app.state.store
        with store.engine.connect() as connection:
            grant_id = _grant_id(connection)
        if grant_id is None:
            raise Denial(404, "registro_no_disponible", "Primero guarda tus datos en esta página.")
        result = store.lookup(
            api_key,
            LookupRequest(numero_documento=data.numero_documento, autorizacion_id=grant_id),
            f"consulta-personal-{grant_id}",
        )
        return result.model_dump(include={"nombre_completo", "fuente", "estado_documento"})

    @app.delete("/personal/registro", dependencies=[Depends(require_page)], include_in_schema=False)
    def remove(request: Request):
        store = request.app.state.store
        with store.write() as connection:
            grant_id = _grant_id(connection, active=False)
            if grant_id is not None:
                store._remove_grant(connection, CLIENT_ID, grant_id)
        return {"estado": "borrado"}

    return app

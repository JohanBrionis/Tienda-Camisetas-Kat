import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from identidad_co import storage
from identidad_co.app import create_app
from identidad_co.config import Settings
from identidad_co.models import Intake, LookupRequest
from identidad_co.storage import Denial, Store

POSTGRES_TEST = os.getenv("IDENTIDAD_TEST_POSTGRES_URL")
BACKENDS = ["sqlite", "postgres"] if POSTGRES_TEST else ["sqlite"]
LOOKUP = "/v1/identidad/consultar"


@pytest.fixture(params=BACKENDS)
def service(tmp_path, request):
    url = POSTGRES_TEST if request.param == "postgres" else f"sqlite:///{tmp_path / 'test.sqlite3'}"
    settings = Settings(url, b"a" * 32)
    bootstrap = Store(settings)
    bootstrap.initialize()
    bootstrap.engine.dispose()
    with TestClient(create_app(settings)) as client:
        yield client, client.app.state.store


def intake(numero="9000000001"):
    return Intake(
        numero_documento=numero, nombres="Ana Lucía", apellidos="Persona Ejemplo", fuente="demo",
        referencia_autorizacion="autorizacion-ficticia", finalidad="Prueba local",
    )


def header(client, idem=None):
    result = {"x-api-key": client["api_key"]}
    if idem:
        result["Idempotency-Key"] = idem
    return result


def data(grant, numero="9000000001"):
    return {"tipo_documento": "CC", "numero_documento": numero, "autorizacion_id": grant}


def test_public_divipola_catalog(service):
    api, _ = service
    url = "/v1/catalogos/divipola"
    response = api.get(url, params={"departamento": "05", "limite": 1})
    assert response.status_code == 200
    page = response.json()
    assert page["licencia"] == "CC BY-SA 4.0"
    assert page["total"] > 1 and len(page["datos"]) == 1
    assert page["datos"][0]["codigo_municipio"] == "05001"
    next_page = api.get(url, params={"departamento": "05", "limite": 1, "desde": 1}).json()
    assert next_page["datos"][0]["codigo_departamento"] == "05"
    assert next_page["datos"][0]["codigo_municipio"] != "05001"
    assert api.get(url, params={"limite": 1}).json()["total"] >= 1122
    assert api.get(url, params={"departamento": "Antioquia"}).status_code == 422


def test_contract_and_idempotent_credits(service):
    api, store = service
    customer = store.create_client("Cliente demo", 1)
    grant = store.register(customer["cliente_id"], intake(), 3600)
    assert api.get("/salud").json() == {"estado": "disponible"}
    docs = api.get("/openapi.json").json()
    assert docs["info"]["contact"]["name"] == "Johan Manuel Gonzalez Brionis"
    assert docs["components"]["securitySchemes"]["APIKeyHeader"]["name"] == "x-api-key"
    assert api.post(LOOKUP, json=data(grant)).status_code == 401
    response = api.post(LOOKUP, headers=header(customer, "consulta-0001"), json=data(grant))
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    value = response.json()
    assert (value["nombres"], value["apellidos"], value["estado_documento"]) == ("Ana Lucía", "Persona Ejemplo", "no_verificado")
    assert value["creditos_restantes"] == 0 and "numero_documento" not in value
    assert api.post(LOOKUP, headers=header(customer, "consulta-0001"), json=data(grant)).json() == value
    second_grant = store.register(customer["cliente_id"], intake("9000000002"), 3600)
    assert api.post(LOOKUP, headers=header(customer, "consulta-0001"), json=data(second_grant, "9000000002")).status_code == 409
    assert api.post(LOOKUP, headers=header(customer, "consulta-0002"), json=data(grant)).status_code == 402
    assert api.get("/v1/saldo", headers=header(customer)).json() == {"creditos_disponibles": 0}


def test_isolation_revocation_and_format_validation(service):
    api, store = service
    customer = store.create_client("Cliente A", 3)
    other = store.create_client("Cliente B", 2)
    grant = store.register(customer["cliente_id"], intake(), 3600)
    wrong = api.post(LOOKUP, headers=header(other), json=data(grant))
    assert wrong.status_code == 404
    assert api.post(LOOKUP, headers=header(customer), json=data(grant, "9000000002")).json() == wrong.json()
    assert api.post(LOOKUP, headers=header(customer), json=data(str(uuid4()))).json() == wrong.json()
    invalid = api.post("/v1/documentos/validar", headers=header(customer), json={"numero_documento": "Documento privado"})
    assert invalid.status_code == 422 and "Documento privado" not in invalid.text
    valid = api.post("/v1/documentos/validar", headers=header(customer), json={"numero_documento": "9000000001"})
    assert valid.json() == {"tipo_documento": "CC", "formato_valido": True, "verifica_identidad": False}
    assert api.get("/v1/saldo", headers=header(customer)).json()["creditos_disponibles"] == 3
    assert api.post(LOOKUP, headers=header(customer, "consulta-0003"), json=data(grant)).status_code == 200
    assert store.revoke_grant(grant)
    assert api.post(LOOKUP, headers=header(customer, "consulta-0003"), json=data(grant)).status_code == 404
    rotated = store.issue_key(customer["cliente_id"])
    assert store.revoke_key(customer["clave_id"])
    assert api.get("/v1/saldo", headers=header(customer)).status_code == 401
    assert api.get("/v1/saldo", headers=header(rotated)).json()["creditos_disponibles"] == 2
    assert api.get("/v1/saldo", headers=header(other)).json()["creditos_disponibles"] == 2


def test_expiry_encrypts_and_purges_records(service, monkeypatch):
    api, store = service
    customer = store.create_client("Cliente demo", 1)
    grant = store.register(customer["cliente_id"], intake(), 60)
    with store.engine.connect() as connection:
        value = connection.execute(select(storage.grants).where(storage.grants.c.id == grant)).mappings().one()
    assert b"Persona Ejemplo" not in value["contenido"]
    assert b"9000000001" not in value["documento_hash"] and len(value["documento_hash"]) == 32
    monkeypatch.setattr(storage, "epoch", lambda: value["vence_en"] + 1)
    assert api.post(LOOKUP, headers=header(customer), json=data(grant)).status_code == 404
    assert store.balance(customer["api_key"]) == 1
    assert store.purge(90)["registros_depurados"] >= 1
    with store.engine.connect() as connection:
        value = connection.execute(select(storage.grants).where(storage.grants.c.id == grant)).mappings().one()
    assert value["contenido"] is None and value["documento_hash"] is None and value["referencia_hash"] is None


def test_concurrent_requests_do_not_overdraw(service):
    _, store = service
    customer = store.create_client("Cliente demo", 2)
    grant = store.register(customer["cliente_id"], intake(), 3600)
    request = LookupRequest.model_validate(data(grant))

    def attempt(i):
        try:
            store.lookup(customer["api_key"], request, f"concurrente-{i:03}")
            return 200
        except Denial as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(12)))
    assert results.count(200) == 2 and results.count(402) == 10
    assert store.balance(customer["api_key"]) == 0


@pytest.mark.skipif(not POSTGRES_TEST, reason="Requiere PostgreSQL de pruebas")
def test_postgres_schema_is_private_and_uses_rls():
    store = Store(Settings(POSTGRES_TEST, b"a" * 32))
    try:
        store.initialize()
        with store.engine.connect() as connection:
            schema_public = connection.execute(text("""
                SELECT EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(n.nspacl) a
                               WHERE n.nspname='identidad_api' AND a.grantee=0)
            """)).scalar_one()
            rls = connection.execute(text("""
                SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname='identidad_api' AND c.relkind='r' AND c.relrowsecurity
            """)).scalar_one()
        assert not schema_public and rls == 5
    finally:
        store.engine.dispose()

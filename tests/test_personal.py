import json
import re

from fastapi.testclient import TestClient
from sqlalchemy import select

from identidad_co.personal import create_personal_app, local_settings
from identidad_co.storage import grants

RECORD = {
    "numero_documento": "9000000001", "nombres": "Ana Lucía",
    "apellidos": "Persona Ejemplo", "confirmo_datos_propios": True,
}


def page_access(client):
    page = client.get(client.app.state.personal_path)
    assert page.status_code == 200 and page.headers["Cache-Control"] == "no-store"
    context = json.loads(re.search(r"const context = (\{[^}]+\});", page.text)[1])
    return {"X-Identidad-Local": context["token"]}, context["registrado"]


def test_personal_access_and_matching_document(tmp_path):
    with TestClient(create_personal_app(local_settings(tmp_path)), base_url="http://127.0.0.1") as api:
        access, registered = page_access(api)
        lookup = {"numero_documento": RECORD["numero_documento"]}
        assert not registered
        assert api.get("/personal").status_code == 404
        assert api.get(api.app.state.personal_path, headers={"Host": "example.org"}).status_code == 400
        assert api.post("/personal/registro", json=RECORD).status_code == 403
        assert api.post("/personal/registro", headers=access, json=RECORD | {"confirmo_datos_propios": False}).status_code == 422
        assert api.post("/personal/consulta", headers=access, json=lookup).status_code == 404
        assert api.post("/personal/registro", headers=access, json=RECORD).status_code == 200
        assert page_access(api)[1]
        assert api.post("/personal/consulta", headers=access, json={"numero_documento": "9000000002"}).status_code == 404
        response = api.post("/personal/consulta", headers=access, json=lookup)
        assert response.json() == {
            "nombre_completo": "Ana Lucía Persona Ejemplo",
            "fuente": "registro_cliente", "estado_documento": "no_verificado",
        }
        with api.app.state.store.engine.connect() as connection:
            record = connection.execute(select(grants.c.documento_hash, grants.c.contenido)).one()
        assert RECORD["numero_documento"].encode() not in record.documento_hash
        assert RECORD["apellidos"].encode() not in record.contenido


def test_personal_record_persists_and_can_be_deleted(tmp_path):
    lookup = {"numero_documento": RECORD["numero_documento"]}
    with TestClient(create_personal_app(local_settings(tmp_path)), base_url="http://127.0.0.1") as api:
        previous, _ = page_access(api)
        assert api.post("/personal/registro", headers=previous, json=RECORD).status_code == 200

    with TestClient(create_personal_app(local_settings(tmp_path)), base_url="http://127.0.0.1") as api:
        access, registered = page_access(api)
        assert registered
        assert api.post("/personal/consulta", headers=previous, json=lookup).status_code == 403
        assert api.post("/personal/consulta", headers=access, json=lookup).status_code == 200
        assert api.post("/personal/registro", headers=access, json=RECORD | {"nombres": "Lucía"}).status_code == 200
        assert api.post("/personal/consulta", headers=access, json=lookup).json()["nombre_completo"] == "Lucía Persona Ejemplo"
        assert api.delete("/personal/registro", headers=access).status_code == 200
        assert api.post("/personal/consulta", headers=access, json=lookup).status_code == 404
        with api.app.state.store.engine.connect() as connection:
            for record in connection.execute(select(grants.c.documento_hash, grants.c.contenido)):
                assert record.documento_hash is None and record.contenido is None

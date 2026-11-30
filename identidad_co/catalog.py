import json
from functools import lru_cache
from importlib.resources import files

from .models import Contract


class Territory(Contract):
    codigo_departamento: str
    departamento: str
    codigo_municipio: str
    municipio: str
    tipo: str
    latitud: float | None
    longitud: float | None


class CatalogResponse(Contract):
    fuente: str
    url_fuente: str
    licencia: str
    fecha_corte: str
    total: int
    desde: int
    datos: list[Territory]


@lru_cache(maxsize=1)
def _catalog() -> dict:
    return json.loads(files("identidad_co").joinpath("divipola.json").read_text(encoding="utf-8"))


def territory_page(department: str | None, limit: int, offset: int) -> CatalogResponse:
    catalog = _catalog()
    rows = catalog["datos"]
    if department is not None:
        rows = [row for row in rows if row["codigo_departamento"] == department]
    return CatalogResponse(
        **catalog["metadatos"], total=len(rows), desde=offset, datos=rows[offset:offset + limit],
    )

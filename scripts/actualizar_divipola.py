import json
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

DATASET = "gdxc-w37w"
API = f"https://www.datos.gov.co/resource/{DATASET}.json"
CATALOG = Path(__file__).resolve().parents[1] / "identidad_co" / "divipola.json"


def fetch(url: str, **query):
    suffix = "?" + urlencode(query) if query else ""
    with urlopen(url + suffix, timeout=30) as response:
        return json.load(response)


def coordinate(value: str | None) -> float | None:
    return float(value.replace(",", ".")) if value else None


def main() -> None:
    metadata = fetch(f"https://www.datos.gov.co/api/views/{DATASET}.json")
    if metadata.get("licenseId") != "CC_40_BY_SA":
        raise SystemExit("Revisa la licencia del catálogo antes de redistribuirlo.")
    count = int(fetch(API, **{"$select": "count(*)"})[0]["count"])
    rows = fetch(API, **{
        "$select": "cod_dpto,dpto,cod_mpio,nom_mpio,tipo_municipio,latitud,longitud",
        "$order": "cod_mpio", "$limit": 5000,
    })
    if not 0 < count == len(rows) <= 5000 or len({row["cod_mpio"] for row in rows}) != count:
        raise SystemExit("El catálogo recibido está incompleto o contiene códigos repetidos.")
    if any(not re.fullmatch(r"[0-9]{2}", row["cod_dpto"]) or not re.fullmatch(r"[0-9]{5}", row["cod_mpio"]) for row in rows):
        raise SystemExit("El catálogo contiene códigos inesperados.")
    data = {
        "metadatos": {
            "fuente": "Departamento Administrativo Nacional de Estadística – DANE",
            "url_fuente": "https://www.datos.gov.co/Mapas-Nacionales/DIVIPOLA-C-digos-municipios/gdxc-w37w",
            "licencia": "CC BY-SA 4.0",
            "fecha_corte": metadata["description"],
        },
        "datos": [
            {
                "codigo_departamento": row["cod_dpto"], "departamento": row["dpto"],
                "codigo_municipio": row["cod_mpio"], "municipio": row["nom_mpio"],
                "tipo": row["tipo_municipio"], "latitud": coordinate(row.get("latitud")),
                "longitud": coordinate(row.get("longitud")),
            }
            for row in rows
        ],
    }
    CATALOG.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{count} registros geográficos.")


if __name__ == "__main__":
    main()

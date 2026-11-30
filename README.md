# Identidad Colombia

API REST para consultar registros autorizados de cédula de ciudadanía y validar el formato de un número. Proyecto de **Johan Manuel Gonzalez Brionis**.

La API devuelve los nombres y apellidos de un registro que tu organización cargó con autorización vigente. El cliente presenta su API Key, el número de cédula y el ID de esa autorización. El campo `estado_documento` se reporta como `no_verificado` porque la vigencia oficial se consulta por un canal autorizado de la Registraduría. [Fuentes oficiales y acceso al ANI](docs/fuentes.md)

## Consulta personal en Windows x64

Descarga y extrae todo el ZIP. Ejecuta `Abrir-Consulta-Personal.cmd`. La primera vez, guarda tu cédula, tus nombres y tus apellidos. Las siguientes veces, ingresa solo tu cédula para consultar el nombre completo. [Descargar paquete para Windows x64](descargas/Identidad-Colombia-Demo-Windows-x64.zip?raw=true)

El registro se guarda en `%LOCALAPPDATA%\IdentidadColombia` y se puede borrar desde la página. El nombre proviene de los datos que registraste. La consulta no comprueba la vigencia oficial del documento.

Desde el código fuente, ejecuta `uv sync --locked` y `uv run python demo_windows/arrancar_demo.py --personal`.

## Demo para Windows x64

Descarga y extrae todo el ZIP. Ejecuta `Abrir-Demo.cmd`, deja la ventana abierta y pulsa **Probar consulta** en el navegador. El paquete incluye Python y arranca la API en tu equipo con un registro ficticio. [Descargar demo para Windows x64](descargas/Identidad-Colombia-Demo-Windows-x64.zip?raw=true)

La consola muestra la dirección de la demo cuando el servidor está listo. Si no se abre el navegador automáticamente, copia esa dirección.

## Arranque local

Requiere Python 3.11 o posterior y [uv](https://docs.astral.sh/uv/getting-started/installation/). La base local es SQLite y la prueba usa datos ficticios.

1. Ejecuta `uv sync --locked`.
2. Copia `.env.example` a `.env`. Ejecuta `uv run identidad-co generar-secreto` y guarda el valor en `IDENTIDAD_MASTER_KEY` dentro de `.env`.
3. Ejecuta `uv run --env-file .env identidad-co demo`. El comando crea la base y entrega una API Key local, un número ficticio y su `autorizacion_id`.
4. Arranca el servicio con `uv run --env-file .env uvicorn identidad_co.app:app --host 127.0.0.1 --port 8767`.

## Contrato de la API

| Método y ruta | Acceso | Resultado |
| --- | --- | --- |
| `POST /v1/identidad/consultar` | `x-api-key` y autorización vinculada al cliente y al número | Nombres, apellidos, fuente, caducidad y saldo |
| `POST /v1/documentos/validar` | `x-api-key` | Validación sintáctica del número |
| `GET /v1/saldo` | `x-api-key` | Créditos disponibles |
| `GET /v1/catalogos/divipola` | Público | Catálogo territorial del DANE |
| `GET /salud` | Público | Disponibilidad del almacenamiento |

La URL de demostración es `http://127.0.0.1:8767/v1/identidad/consultar`. Abre [Swagger local](http://127.0.0.1:8767/docs), usa **Authorize** con la API Key o importa la [colección de Postman](ejemplos/Identidad-Colombia.postman_collection.json). La especificación OpenAPI está en [`/openapi.json`](http://127.0.0.1:8767/openapi.json).

### Ejemplo ficticio

```http
POST /v1/identidad/consultar
Content-Type: application/json
x-api-key: TU_CLAVE_LOCAL
Idempotency-Key: consulta-demo-01
```

```json
{
  "tipo_documento": "CC",
  "numero_documento": "9000000001",
  "autorizacion_id": "00000000-0000-4000-8000-000000000001"
}
```

Sustituye `autorizacion_id` por el valor devuelto por el comando `demo`.

```json
{
  "nombres": "Ana Lucía",
  "apellidos": "Persona Ejemplo",
  "fuente": "demo",
  "tipo_documento": "CC",
  "nombre_completo": "Ana Lucía Persona Ejemplo",
  "estado_documento": "no_verificado",
  "autorizacion_id": "00000000-0000-4000-8000-000000000001",
  "datos_vigentes_hasta": "2026-12-01T17:00:00Z",
  "creditos_restantes": 9
}
```

Cada consulta exitosa descuenta un crédito. Reutilizar `Idempotency-Key` para la misma consulta repite la respuesta sin otro cobro durante un máximo de 24 horas y mientras el registro esté vigente. Los errores devuelven `codigo` y `mensaje`. Los códigos principales son `401` para una clave inválida, `402` cuando se agota el saldo, `404` cuando falta un registro autorizado vigente, `409` para un conflicto de idempotencia y `422` para un formato incorrecto. El `404` es uniforme para todos los clientes.

### Datos abiertos

`GET /v1/catalogos/divipola?departamento=68&limite=10&desde=0` devuelve municipios y otras unidades territoriales de Santander. La copia incluye **1.122 registros geográficos** del DANE. Los códigos conservan ceros iniciales. Los campos se renombraron y las coordenadas se convirtieron a números. Aplica [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) al catálogo. [Conjunto original del DANE](https://www.datos.gov.co/Mapas-Nacionales/DIVIPOLA-C-digos-municipios/gdxc-w37w)

Ejecuta `uv run python scripts/actualizar_divipola.py` para renovar la copia. El script comprueba la licencia, el total y la unicidad de los códigos antes de escribirla.

## Operación y despliegue

La [guía de operación](docs/operacion.md) cubre carga autorizada, rotación de credenciales, créditos y despliegue con PostgreSQL o Supabase. `uv run pytest` verifica el contrato y los controles. Si tienes un PostgreSQL desechable, añade `IDENTIDAD_TEST_POSTGRES_URL` para ejecutar la suite en ambos motores.

El código y el catálogo se pueden publicar en GitHub. Los archivos de carga, las claves y las bases de operación se guardan fuera del repositorio.

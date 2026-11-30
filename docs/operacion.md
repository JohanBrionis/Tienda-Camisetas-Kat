# Entrega y operación

Proyecto de **Johan Manuel Gonzalez Brionis**.

## Administrar clientes y consultas

Inicializa la base con `uv run --env-file .env identidad-co inicializar`.

- **Cliente nuevo** Ejecuta `uv run --env-file .env identidad-co crear-cliente --nombre "Cliente A" --creditos 100`. Entrega su API Key por un canal seguro. Conserva los IDs de cliente y clave para administrar la cuenta.
- **Cargar datos autorizados** Prepara un JSON con `numero_documento`, `nombres`, `apellidos`, `fuente`, `referencia_autorizacion` y `finalidad`. `fuente` puede ser `documento_aportado` o `registro_cliente`. Ejecuta `uv run --env-file .env identidad-co registrar --cliente ID --archivo ruta.json --vigencia-horas 24`. Entrega el ID de autorización al integrador. Mantén el archivo de carga y la evidencia fuera de Git.
- **Recargar créditos** Ejecuta `uv run --env-file .env identidad-co recargar --cliente ID --creditos 100`.
- **Rotar y revocar claves** Emite una nueva con `crear-clave --cliente ID` y revoca la anterior con `revocar-clave --clave ID`. Ambos son subcomandos de `uv run --env-file .env identidad-co`.
- **Revocar una autorización** Usa `revocar-autorizacion --autorizacion ID`. La revocación borra el contenido cifrado y la huella asociada al documento. Los recibos de esa autorización se eliminan.
- **Depurar datos** Ejecuta `depurar --dias-auditoria 90` en los intervalos que defina la política del cliente. La aplicación deniega registros caducados al instante. La depuración borra el contenido caducado, los recibos vencidos y los eventos antiguos de la base activa. Gestiona copias de seguridad según la misma política.

El almacenamiento incorpora cifrado de nombres, apellidos y finalidad, y huellas HMAC para números de documento y referencias. La clave principal es necesaria para resolver y descifrar los registros. Guarda una copia segura fuera del repositorio. Cambiar la clave invalida los registros existentes, por lo que su rotación exige un proceso de migración.

## PostgreSQL en Supabase

1. Crea un proyecto de pruebas y usa una base dedicada a este servicio. El rol de la aplicación debe ser propietario del esquema `identidad_api`. Ejecuta con un rol dedicado en operaciones reales. El inicializador crea el esquema privado, retira el acceso de `PUBLIC` al esquema y habilita RLS. Deja ese esquema fuera de los esquemas expuestos por la Data API.
2. Obtén el DSN en **Connect**. Usa el pooler en **Session mode** si tu servidor solo tiene IPv4. Cambia el prefijo de la URL a `postgresql+psycopg://` y configura `sslmode=verify-full` y `sslrootcert` con el certificado que suministra Supabase. Guarda el DSN como `IDENTIDAD_DATABASE_URL`.
3. Ejecuta `uv run --env-file .env identidad-co inicializar` con esa conexión. Verifica `/salud` en el servidor. Conserva la clave principal entre despliegues.

[Conexión de PostgreSQL](https://supabase.com/docs/guides/database/connecting-to-postgres) · [TLS en Supabase](https://supabase.com/docs/guides/platform/ssl-enforcement) · [Seguridad de la base](https://supabase.com/docs/guides/database/secure-data)

## Render

En un servicio web Python, instala uv y sincroniza el archivo de bloqueo durante el build. Puedes usar `pip install uv==0.13.9 && uv sync --locked --no-dev`. Usa como comando de arranque `.venv/bin/uvicorn identidad_co.app:app --host 0.0.0.0 --port $PORT` y configura `/salud` para el chequeo. Carga el DSN PostgreSQL y la clave principal como secretos del servicio. Mantén HTTPS y evita registrar cuerpos y cabeceras de consultas.

La URL del cliente será el dominio asignado al servicio más `/v1/identidad/consultar`. El entorno gratuito de Render puede suspenderse por inactividad y su disco es efímero. Supabase también puede pausar proyectos gratuitos inactivos y aplica cuotas. Usa las capas gratuitas para demostración y verifica el plan y las condiciones antes de operar con datos reales o comprometer disponibilidad. [Render Free](https://render.com/docs/free) · [Planes de Supabase](https://supabase.com/pricing) · [Pausa de proyectos](https://supabase.com/docs/guides/platform/free-project-pausing)

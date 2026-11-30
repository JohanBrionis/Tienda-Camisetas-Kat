import argparse
import json
from pathlib import Path
from uuid import UUID

from cryptography.fernet import Fernet
from sqlalchemy.exc import SQLAlchemyError

from .config import Settings
from .models import Intake
from .storage import Store


def bounded_int(minimum: int, maximum: int):
    def read(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError("Indica un número entero.") from None
        if not minimum <= number <= maximum:
            raise argparse.ArgumentTypeError(f"El valor debe estar entre {minimum} y {maximum}.")
        return number

    return read


def main() -> None:
    parser = argparse.ArgumentParser(prog="identidad-co")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("generar-secreto", help="Genera la clave principal del servidor.")
    commands.add_parser("inicializar", help="Crea las tablas e índices en la base configurada.")
    commands.add_parser("demo", help="Crea un cliente y un registro ficticio.")
    new = commands.add_parser("crear-cliente", help="Crea un cliente y entrega su primera API Key.")
    new.add_argument("--nombre", required=True)
    new.add_argument("--creditos", type=bounded_int(0, 10**9), required=True)
    issue = commands.add_parser("crear-clave", help="Emite una clave adicional para rotación.")
    issue.add_argument("--cliente", required=True, type=UUID)
    revoke_key = commands.add_parser("revocar-clave", help="Deshabilita una API Key por su clave_id.")
    revoke_key.add_argument("--clave", required=True, type=UUID)
    topup = commands.add_parser("recargar", help="Añade créditos a un cliente.")
    topup.add_argument("--cliente", required=True, type=UUID)
    topup.add_argument("--creditos", required=True, type=bounded_int(1, 10**9))
    intake = commands.add_parser("registrar", help="Registra datos con referencia a una autorización existente.")
    intake.add_argument("--cliente", required=True, type=UUID)
    intake.add_argument("--archivo", required=True, type=Path)
    intake.add_argument("--vigencia-horas", type=bounded_int(1, 1440), default=24)
    revoke = commands.add_parser("revocar-autorizacion", help="Elimina el contenido consultable de una autorización.")
    revoke.add_argument("--autorizacion", required=True, type=UUID)
    clean = commands.add_parser("depurar", help="Limpia datos caducados y eventos antiguos.")
    clean.add_argument("--dias-auditoria", type=bounded_int(1, 3650), default=90)
    args = parser.parse_args()
    if args.action == "generar-secreto":
        print(Fernet.generate_key().decode())
        return

    try:
        store = Store(Settings.from_env())
        try:
            result = execute(store, args)
        finally:
            store.engine.dispose()
    except SQLAlchemyError:
        parser.error("Error de almacenamiento. Comprueba la conexión y el esquema.")
    except (OSError, ValueError):
        parser.error("Revisa la configuración, el cliente y el formato del archivo autorizado.")
    print(json.dumps(result, ensure_ascii=False, indent=2))


def execute(store: Store, args: argparse.Namespace) -> dict:
    match args.action:
        case "inicializar":
            store.initialize()
            return {"estado": "inicializado"}
        case "demo":
            store.initialize()
            client = store.create_client("Cliente de demostración", 10)
            example = Intake(
                numero_documento="9000000001", nombres="Ana Lucía", apellidos="Persona Ejemplo",
                fuente="demo", referencia_autorizacion="EJEMPLO-FICTICIO", finalidad="Prueba local",
            )
            grant = store.register(client["cliente_id"], example, 86400)
            return client | {"numero_documento": example.numero_documento, "autorizacion_id": grant}
        case "crear-cliente":
            name = args.nombre.strip()
            if not 1 <= len(name) <= 120:
                raise ValueError("Nombre del cliente inválido.")
            return store.create_client(name, args.creditos)
        case "crear-clave":
            return store.issue_key(str(args.cliente))
        case "revocar-clave":
            return {"revocada": store.revoke_key(str(args.clave))}
        case "recargar":
            return {"creditos_disponibles": store.add_credits(str(args.cliente), args.creditos)}
        case "registrar":
            with args.archivo.open("rb") as file:
                data = file.read(16385)
            if len(data) > 16384:
                raise ValueError("El archivo excede el tamaño permitido.")
            record = Intake.model_validate_json(data)
            grant = store.register(str(args.cliente), record, args.vigencia_horas * 3600)
            return {"autorizacion_id": grant}
        case "revocar-autorizacion":
            return {"revocada": store.revoke_grant(str(args.autorizacion))}
        case "depurar":
            return store.purge(args.dias_auditoria)
    raise ValueError("Comando desconocido.")

import base64
import binascii
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    master_key: bytes = field(repr=False)

    @classmethod
    def from_env(cls) -> "Settings":
        encoded = os.environ.get("IDENTIDAD_MASTER_KEY", "")
        try:
            master_key = base64.b64decode(encoded, altchars=b"-_", validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("IDENTIDAD_MASTER_KEY debe ser una clave de 32 bytes en base64 URL segura.") from exc
        if len(master_key) != 32:
            raise ValueError("Configura IDENTIDAD_MASTER_KEY con el comando generar-secreto.")
        return cls(os.environ.get("IDENTIDAD_DATABASE_URL", "sqlite:///data/identidad.sqlite3"), master_key)

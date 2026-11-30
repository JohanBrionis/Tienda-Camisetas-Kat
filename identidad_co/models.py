from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

CC = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, pattern=r"^[1-9][0-9]{0,9}$")]
Name = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=120)]
Source = Literal["documento_aportado", "registro_cliente", "demo"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Document(Contract):
    tipo_documento: Literal["CC"] = "CC"
    numero_documento: CC = Field(examples=["9000000001"])


class LookupRequest(Document):
    autorizacion_id: UUID


class Identity(Contract):
    nombres: Name
    apellidos: Name
    fuente: Source


class Intake(Document, Identity):
    referencia_autorizacion: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
    finalidad: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class LookupResponse(Identity):
    tipo_documento: Literal["CC"] = "CC"
    nombre_completo: str
    estado_documento: Literal["no_verificado"] = "no_verificado"
    autorizacion_id: UUID
    datos_vigentes_hasta: datetime
    creditos_restantes: int


class FormatResponse(Contract):
    tipo_documento: Literal["CC"] = "CC"
    formato_valido: Literal[True] = True
    verifica_identidad: Literal[False] = False


class BalanceResponse(Contract):
    creditos_disponibles: int


class ErrorResponse(Contract):
    codigo: str
    mensaje: str

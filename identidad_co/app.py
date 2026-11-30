from contextlib import asynccontextmanager
from typing import Annotated

from cryptography.fernet import InvalidToken
from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from sqlalchemy.exc import SQLAlchemyError

from .catalog import CatalogResponse, territory_page
from .config import Settings
from .models import (
    BalanceResponse,
    Document,
    ErrorResponse,
    FormatResponse,
    LookupRequest,
    LookupResponse,
)
from .storage import Denial, Store

API_KEY = APIKeyHeader(name="x-api-key", auto_error=False)
AUTHOR = "Johan Manuel Gonzalez Brionis"
COMMON_ERRORS = {
    401: {"model": ErrorResponse, "description": "API Key ausente, inválida o revocada"},
    422: {"model": ErrorResponse, "description": "Formato de solicitud inválido"},
    503: {"model": ErrorResponse, "description": "Almacenamiento no disponible"},
}


def get_key(value: Annotated[str | None, Depends(API_KEY)]) -> str:
    if not value:
        raise Denial(401, "clave_invalida", "La API Key es obligatoria o inválida.")
    return value


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        ErrorResponse(codigo=code, mensaje=message).model_dump(),
        status_code=status,
        headers={"WWW-Authenticate": "ApiKey"} if status == 401 else None,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        store = Store(settings or Settings.from_env())
        application.state.store = store
        try:
            # Una falta de conexión en el arranque también se informa en /salud.
            yield
        finally:
            store.engine.dispose()

    app = FastAPI(
        title="Identidad Colombia",
        version="0.1.0",
        description="Consulta de registros autorizados y validación sintáctica de CC.",
        contact={"name": AUTHOR, "url": "https://github.com/JohanBrionis"},
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def privacy_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(Denial)
    async def denied(_request: Request, exc: Denial):
        return error(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _exc: RequestValidationError):
        return error(422, "solicitud_invalida", "Revisa los campos y formatos indicados en Swagger.")

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(InvalidToken)
    async def unavailable(_request: Request, _exc: Exception):
        return error(503, "almacenamiento_no_disponible", "El almacenamiento no está disponible.")

    @app.get("/salud", tags=["Operación"], responses={503: COMMON_ERRORS[503]})
    def health(request: Request):
        request.app.state.store.check()
        return {"estado": "disponible"}

    @app.get("/v1/catalogos/divipola", tags=["Datos abiertos"], responses={422: COMMON_ERRORS[422]})
    def divipola(
        departamento: Annotated[str | None, Query(pattern=r"^[0-9]{2}$")] = None,
        limite: Annotated[int, Query(ge=1, le=200)] = 50,
        desde: Annotated[int, Query(ge=0)] = 0,
    ) -> CatalogResponse:
        return territory_page(departamento, limite, desde)

    @app.get("/v1/saldo", tags=["Créditos"], responses=COMMON_ERRORS)
    def balance(request: Request, key: Annotated[str, Depends(get_key)]) -> BalanceResponse:
        return BalanceResponse(creditos_disponibles=request.app.state.store.balance(key))

    @app.post("/v1/documentos/validar", tags=["Identidad"], responses=COMMON_ERRORS)
    def validate_format(
        _document: Document, request: Request, key: Annotated[str, Depends(get_key)],
    ) -> FormatResponse:
        request.app.state.store.balance(key)
        return FormatResponse()

    @app.post(
        "/v1/identidad/consultar", tags=["Identidad"],
        responses={
            **COMMON_ERRORS,
            402: {"model": ErrorResponse, "description": "Sin saldo"},
            404: {"model": ErrorResponse, "description": "Registro autorizado no disponible"},
            409: {"model": ErrorResponse, "description": "Conflicto de idempotencia"},
        },
    )
    def lookup(
        document: LookupRequest,
        request: Request,
        key: Annotated[str, Depends(get_key)],
        request_key: Annotated[
            str | None, Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._-]+$"),
        ] = None,
    ) -> LookupResponse:
        return request.app.state.store.lookup(key, document, request_key)

    return app


app = create_app()

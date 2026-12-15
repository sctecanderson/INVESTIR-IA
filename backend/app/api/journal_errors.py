"""Erros HTTP do Diário: um único formato, sem detalhes internos (SQL, nomes de tabela, rastros).

    {"error": {"code": "INVALID_TRANSITION", "message": "...", "details": [{"field": "...", "message": "..."}]}}

Só as rotas sob `/api/v1/journal` usam este formato; o restante da API segue como era.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TypeVar

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.journal import JournalInputError, TransitionError
from app.services.journal import IdempotencyConflict, TradeNotFound

PREFIX = "/api/v1/journal"
log = logging.getLogger("app.journal.api")
T = TypeVar("T")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: list[dict[str, str]] | None = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def body(code: str, message: str, details: list[dict[str, str]] | None = None) -> dict[str, object]:
    err: dict[str, object] = {"code": code, "message": message}
    if details:
        err["details"] = details
    return {"error": err}


def guarded(fn: Callable[[], T]) -> T:
    """Executa uma chamada ao serviço e traduz toda falha para `ApiError` (sem vazar nada interno)."""
    try:
        return fn()
    except ApiError:
        raise
    except TradeNotFound as exc:
        raise ApiError(404, "OPERATION_NOT_FOUND", str(exc)) from None
    except IdempotencyConflict as exc:
        raise ApiError(409, "IDEMPOTENCY_CONFLICT", str(exc)) from None
    except TransitionError as exc:
        raise ApiError(409, "INVALID_TRANSITION", str(exc)) from None
    except JournalInputError as exc:
        raise ApiError(422, "INVALID_INPUT", str(exc)) from None
    except IntegrityError:
        log.warning("integridade recusada pelo banco no Diário", exc_info=True)
        raise ApiError(409, "CONFLICT", "Conflito com o estado atual da operação; releia e tente novamente.") from None
    except OperationalError:
        log.exception("banco indisponível no Diário")
        raise ApiError(503, "DATABASE_UNAVAILABLE", "Banco de dados indisponível; tente novamente em instantes.") from None
    except SQLAlchemyError:
        log.exception("erro de banco no Diário")
        raise ApiError(500, "INTERNAL_ERROR", "Erro interno.") from None
    except Exception:
        log.exception("erro inesperado no Diário")
        raise ApiError(500, "INTERNAL_ERROR", "Erro interno.") from None


def install(app: FastAPI) -> None:
    def mine(request: Request) -> bool:
        return request.url.path.startswith(PREFIX)

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(body(exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> Response:
        if not mine(request):
            return await request_validation_exception_handler(request, exc)
        details = [{"field": ".".join(str(p) for p in e["loc"]), "message": str(e["msg"])} for e in exc.errors()]
        return JSONResponse(body("VALIDATION_ERROR", "Requisição inválida.", details), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> Response:
        if not mine(request):
            return await http_exception_handler(request, exc)
        codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
        msgs = {404: "Recurso não encontrado.", 405: "Método não permitido: o Diário é append-only."}
        return JSONResponse(body(codes.get(exc.status_code, "HTTP_ERROR"), msgs.get(exc.status_code, "Erro na requisição.")),
                            status_code=exc.status_code, headers=getattr(exc, "headers", None))

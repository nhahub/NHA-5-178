"""One error shape for every endpoint: {"detail": <message>, "code": <machine code>[, "errors": [...]]}.

"detail" keeps FastAPI's conventional key so existing clients keep working.
"""
import logging

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("safety_monitor.api")

DEFAULT_CODES = {400: "bad_request", 404: "not_found", 405: "method_not_allowed", 409: "conflict",
                 413: "payload_too_large", 422: "validation_error", 500: "internal_error",
                 503: "service_unavailable"}


class ApiError(HTTPException):
    def __init__(self, status_code, message, code=None):
        super().__init__(status_code=status_code, detail=message)
        self.code = code or DEFAULT_CODES.get(status_code, "error")


def error_response(status_code, message, code=None, headers=None, **extra):
    body = {"detail": message, "code": code or DEFAULT_CODES.get(status_code, "error"), **extra}
    return JSONResponse(status_code=status_code, content=body, headers=headers)


async def http_error_handler(request: Request, exc: StarletteHTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return error_response(exc.status_code, message, getattr(exc, "code", None), getattr(exc, "headers", None))


async def validation_error_handler(request: Request, exc: RequestValidationError):
    errors = [{"loc": [str(part) for part in e.get("loc", ())], "msg": e.get("msg", ""), "type": e.get("type", "")}
              for e in exc.errors()]
    return error_response(422, "Request validation failed.", "validation_error", errors=errors)


async def database_error_handler(request: Request, exc: SQLAlchemyError):
    logger.exception("Database error on %s %s", request.method, request.url.path)
    if isinstance(exc, (OperationalError, InterfaceError, SQLAlchemyTimeoutError)):
        return error_response(503, "Database is unavailable.", "database_unavailable")
    return error_response(500, "Database operation failed.", "database_error")


def install(app):
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(SQLAlchemyError, database_error_handler)

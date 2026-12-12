"""Consistent error responses: ``{"error": {"code", "message", "details"}}``.

Unexpected exceptions are logged server-side with a request id and returned as a
generic 500 without stack traces.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("app.errors")


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


def not_found(entity: str = "Resource") -> AppError:
    # Same response whether the row does not exist or belongs to another user.
    return AppError(404, "not_found", f"{entity} not found")


def bad_request(message: str, details: Any = None, code: str = "bad_request") -> AppError:
    return AppError(400, code, message, details)


def conflict(message: str, details: Any = None) -> AppError:
    return AppError(409, "conflict", message, details)


def _body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details}}


_STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            _body(exc.code, exc.message, exc.details),
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _STATUS_CODES.get(exc.status_code, "error")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return JSONResponse(
            _body(code, message), status_code=exc.status_code, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(p) for p in err.get("loc", []) if p != "body"),
                "message": err.get("msg", "Invalid value"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            _body("validation_error", "Some fields are invalid", details), status_code=422
        )

    @app.exception_handler(IntegrityError)
    async def _integrity_error(_: Request, exc: IntegrityError) -> JSONResponse:
        # Constraint names are safe to expose; raw SQL and values are not.
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        logger.info("Integrity error on constraint %s", constraint)
        return JSONResponse(
            _body(
                "conflict",
                "The change conflicts with existing data",
                {"constraint": constraint},
            ),
            status_code=409,
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        error_id = uuid.uuid4().hex[:12]
        logger.exception("Unhandled error %s", error_id, exc_info=exc)
        return JSONResponse(
            _body("internal_error", "Something went wrong on our side", {"error_id": error_id}),
            status_code=500,
        )

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import auth, budgets, categories, exports, health, imports, recurring, reports
from app.api.v1 import transactions as transactions_api
from app.core.config import get_settings
from app.core.errors import install_error_handlers

API_PREFIX = "/api/v1"


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # Uvicorn's access log prints query strings, which can contain search terms;
    # our own middleware logs method, path and status only.
    logging.getLogger("uvicorn.access").disabled = True


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    app = FastAPI(
        title="Personal Finance Tracker API",
        version="0.1.0",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
    )
    install_error_handlers(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
        expose_headers=["Content-Disposition"],
    )

    request_logger = logging.getLogger("app.request")

    @app.middleware("http")
    async def guard_and_log(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = uuid.uuid4().hex[:12]
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > settings.max_request_bytes:
            return JSONResponse(
                {"error": {"code": "payload_too_large", "message": "Request is too large",
                           "details": None}},
                status_code=413,
            )
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        # Never log bodies, cookies, headers or query strings.
        request_logger.info(
            "%s %s %s %.1fms id=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            request_id,
        )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith(API_PREFIX) and "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        return response

    for router in (
        health.router,
        auth.router,
        categories.router,
        transactions_api.router,
        budgets.router,
        recurring.router,
        reports.router,
        imports.router,
        exports.router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    return app


app = create_app()

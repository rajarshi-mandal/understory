from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)

STATUS_CODES = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
                405: "method_not_allowed", 409: "conflict", 413: "too_large", 415: "unsupported_media_type",
                422: "invalid_request", 503: "unavailable"}


class APIError(Exception):
    def __init__(self, status: int, error: str, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.status = status
        self.error = error
        self.message = message
        self.problems = problems or []


def not_found(what: str, identifier: str) -> APIError:
    return APIError(404, "not_found", f"No {what} with id {identifier!r}")


def validation_problems(error: ValidationError | RequestValidationError) -> list[str]:
    problems = []
    for item in error.errors():
        location = ".".join(str(part) for part in item.get("loc", ()) if part != "body")
        problems.append(f"{location}: {item.get('msg', 'invalid')}" if location else item.get("msg", "invalid"))
    return problems


def _body(error: str, message: str, problems: list[str] | None = None) -> dict:
    return {"error": error, "message": message, "problems": problems or []}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(APIError)
    async def _api_error(_: Request, exc: APIError) -> JSONResponse:
        return JSONResponse(_body(exc.error, exc.message, exc.problems), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _request_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        problems = validation_problems(exc)
        return JSONResponse(_body("invalid_request", "; ".join(problems[:3]) or "invalid request", problems), 422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = STATUS_CODES.get(exc.status_code, "error")
        return JSONResponse(_body(code, str(exc.detail)), status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(_body("internal_error", "Unexpected server error."), status_code=500)

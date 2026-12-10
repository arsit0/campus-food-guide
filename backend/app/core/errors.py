import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


logger = logging.getLogger("app.errors")


class APIError(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def _error_body(
    request: Request,
    *,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        },
        "request_id": _request_id(request),
    }


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(APIError)
    async def handle_api_error(request: Request, exc: APIError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(
                request,
                code=exc.code,
                message=exc.message,
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = []
        ignored_locations = {"body", "query", "path", "header", "cookie"}
        for issue in exc.errors():
            location = issue.get("loc", ())
            field = ".".join(
                str(part) for part in location if str(part) not in ignored_locations
            )
            fields.append(
                {
                    "field": field or None,
                    "type": str(issue.get("type", "invalid")),
                }
            )
        return JSONResponse(
            status_code=400,
            content=_error_body(
                request,
                code="VALIDATION_ERROR",
                message="请求参数不合法",
                details={"fields": fields},
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        mapping = {
            400: ("VALIDATION_ERROR", "请求参数不合法"),
            401: ("AUTH_REQUIRED", "需要登录"),
            403: ("FORBIDDEN", "无权执行此操作"),
            404: ("NOT_FOUND", "资源不存在"),
            405: ("VALIDATION_ERROR", "请求方法不支持"),
            409: ("CONFLICT", "资源冲突"),
            413: ("FILE_TOO_LARGE", "上传文件超过大小限制"),
            415: ("UNSUPPORTED_MEDIA_TYPE", "文件格式不支持"),
            429: ("RATE_LIMITED", "请求过于频繁"),
        }
        code, message = mapping.get(
            exc.status_code,
            ("INTERNAL_ERROR", "服务器内部错误"),
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(request, code=code, message=message),
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.error(
            "Unhandled exception request_id=%s exception_type=%s",
            _request_id(request),
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content=_error_body(
                request,
                code="INTERNAL_ERROR",
                message="服务器内部错误",
            ),
        )

import logging
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.db.session import ping_database


logger = logging.getLogger("app.health")
router = APIRouter(tags=["health"])


@router.get("/health", include_in_schema=False)
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", include_in_schema=False, response_model=None)
def readiness() -> Any:
    try:
        ping_database()
    except Exception as exc:
        logger.warning(
            "Database readiness check failed exception_type=%s",
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready"},
        )
    return {"status": "ok", "database": "ok"}

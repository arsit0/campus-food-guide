from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.health import router as health_router
from app.api.catalog import router as catalog_router
from app.api.auth import router as auth_router
from app.api.engagement import router as engagement_router
from app.api.admin_auth import router as admin_auth_router
from app.api.admin_management import router as admin_management_router
from app.api.uploads import router as upload_router
from app.api.submissions import router as submission_router
from app.api.notes import router as note_router
from app.api.admin_review import router as admin_review_router
from app.core.config import get_settings
from app.core.errors import install_exception_handlers
from app.core.logging_config import configure_logging


settings = get_settings()
configure_logging(settings.log_level)

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="V1.0 backend foundation; business APIs are added module by module.",
)

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = uuid4().hex
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


install_exception_handlers(app)
app.include_router(health_router)
app.include_router(catalog_router)
app.include_router(auth_router)
app.include_router(engagement_router)
app.include_router(admin_auth_router)
app.include_router(admin_management_router)
app.include_router(upload_router)
app.include_router(submission_router)
app.include_router(note_router)
app.include_router(admin_review_router)
settings.upload_root.mkdir(parents=True,exist_ok=True)
app.mount('/uploads',StaticFiles(directory=str(settings.upload_root),follow_symlink=False),name='uploads')

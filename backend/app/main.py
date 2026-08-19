from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.public import router as public_router
from app.api.v1.router import api_router
from app.api.v1.routes import health
from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.log import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.db.session import dispose_engine

configure_logging(settings.log_level, settings.log_json)
logger = get_logger("startup")

LINKEDIN_VERSION_WARN_MONTHS = 9
LINKEDIN_VERSION_SUNSET_MONTHS = 12


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings.media_storage_root.mkdir(parents=True, exist_ok=True)
    logger.info(
        "service_started",
        environment=settings.app_env,
        version=__version__,
        ai_enabled=settings.ai_enabled,
        mock_platforms=settings.enable_mock_platforms,
    )

    age = settings.linkedin_version_age_months()
    if age is None:
        logger.warning(
            "linkedin_version_invalid",
            value=settings.linkedin_api_version,
            expected="YYYYMM",
        )
    elif age >= LINKEDIN_VERSION_SUNSET_MONTHS:
        logger.warning(
            "linkedin_version_sunset",
            value=settings.linkedin_api_version,
            age_months=age,
            detail="LinkedIn supports a Marketing API version for about twelve months, "
            "after which requests return 426 Upgrade Required. Raise LINKEDIN_API_VERSION.",
        )
    elif age >= LINKEDIN_VERSION_WARN_MONTHS:
        logger.warning(
            "linkedin_version_ageing",
            value=settings.linkedin_api_version,
            age_months=age,
            detail="Plan a LINKEDIN_API_VERSION bump before it sunsets.",
        )

    yield
    await dispose_engine()
    logger.info("service_stopped")


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["x-request-id", "server-timing", "etag"],
)

register_exception_handlers(app)
app.include_router(health.router)
app.include_router(public_router)
app.include_router(api_router, prefix="/api/v1")

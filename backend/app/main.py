from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from dotenv import load_dotenv
load_dotenv()

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from motor.motor_asyncio import AsyncIOMotorClient

from app.ai.api.routes import llm_admin as llm_admin_router
from app.auth.api.routes import auth as auth_router
from app.auth.api.routes import google as google_router
from app.ai.api.routes import chat as chat_router
from app.chat.api.routes import chat_rest as chat_rest_router
from app.core.deps.database import database_connection, get_client
from app.core.deps.settings import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.rate_limit import limiter, configure_limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from app.journals.api.routes import journals as journals_router
from app.journals.api.routes import tags as tags_router
from app.feedback.api.routes import feedback as feedback_router
from app.admin.api.routes import stats as admin_stats_router
from app.memory.api.routes import discoveries as discoveries_router

# Configure logging
configure_logging()
logger = get_logger(__name__)

# Initialize Sentry error monitoring
from app.core.error_monitoring import init_sentry
settings = get_settings()
init_sentry(
    dsn=settings.sentry_dsn,
    environment=settings.environment,
    release=settings.app_version,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[dict[str, AsyncIOMotorClient]]:
    """
    Application lifespan manager.
    Handles startup and shutdown events.
    """
    # Startup
    settings = get_settings()
    logger.info(
        "application_startup",
        environment=settings.environment,
        database=settings.database_name,
    )

    from app.auth.deps import close_token_blacklists
    from app.auth.api.routes.google import close_google_oauth_services
    import sentry_sdk

    async with AsyncExitStack() as resources:
        client = await resources.enter_async_context(database_connection(settings))
        resources.push_async_callback(close_google_oauth_services)
        resources.push_async_callback(close_token_blacklists)
        logger.info("application_started", environment=settings.environment)
        try:
            yield {"mongo_client": client}
        finally:
            sentry_sdk.add_breadcrumb(
                message="application_shutdown",
                category="lifecycle",
                level="info",
            )
    logger.info("application_shutdown")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    from app.core.middleware import RequestLoggingMiddleware, SecurityHeadersMiddleware
    
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="AI-boosted Journaling API with focus on self-knowledge",
        lifespan=lifespan,
    )

    # Security headers middleware
    app.add_middleware(SecurityHeadersMiddleware)

    # Request logging middleware
    app.add_middleware(RequestLoggingMiddleware)

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Rate limiting — slowapi
    configure_limiter(settings)
    app.state.limiter = limiter

    if settings.rate_limit_enabled:
        import re

        @app.exception_handler(RateLimitExceeded)
        async def rate_limit_handler(request, exc):
            detail = str(exc)
            match = re.search(r'per\s+(\d+)\s+(second|minute|hour)', detail)
            if match:
                count = int(match.group(1))
                unit = match.group(2)
                multiplier = {"second": 1, "minute": 60, "hour": 3600}
                retry_after = str(count * multiplier[unit])
            else:
                retry_after = "60"
            return JSONResponse(
                status_code=429,
                content={"detail": detail},
                headers={"Retry-After": retry_after},
            )

        app.add_middleware(SlowAPIMiddleware)

    # Centralized Exception Handlers for Domain & Auth Exceptions
    from app.auth.exceptions import (
        AuthException,
        InvalidCredentialsError,
        TokenRevokedError,
        InvalidTokenError,
        SessionNotFoundError,
    )
    from app.core.exceptions import (
        DocumentNotFoundException,
        DuplicateDocumentException,
        InvalidIdentifierException,
    )

    async def auth_exception_handler(request, exc: AuthException):
        if isinstance(exc, (InvalidCredentialsError, TokenRevokedError, InvalidTokenError)):
            return JSONResponse(status_code=401, content={"detail": str(exc)})
        if isinstance(exc, SessionNotFoundError):
            return JSONResponse(status_code=404, content={"detail": str(exc)})
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    async def document_not_found_handler(request, exc: DocumentNotFoundException):
        return JSONResponse(status_code=404, content={"detail": exc.message})

    async def duplicate_document_handler(request, exc: DuplicateDocumentException):
        return JSONResponse(status_code=400, content={"detail": exc.message})

    async def invalid_identifier_handler(request, exc: InvalidIdentifierException):
        return JSONResponse(status_code=400, content={"detail": exc.message})

    app.add_exception_handler(AuthException, auth_exception_handler)
    app.add_exception_handler(DocumentNotFoundException, document_not_found_handler)
    app.add_exception_handler(DuplicateDocumentException, duplicate_document_handler)
    app.add_exception_handler(InvalidIdentifierException, invalid_identifier_handler)

    # Global handler to mask internal details on 5xx
    from starlette.exceptions import HTTPException as StarletteHTTPException
    @app.exception_handler(Exception)
    async def global_exception_handler(request, exc):
        if isinstance(exc, StarletteHTTPException):
            raise exc
        logger.error("unhandled_exception", error=str(exc), error_type=type(exc).__name__)
        import sentry_sdk
        sentry_sdk.set_context("request", {
            "method": request.method,
            "url": str(request.url),
            "path": request.url.path,
            "query": str(request.url.query),
            "client_ip": request.client.host if request.client else None,
        })
        sentry_sdk.capture_exception(exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    # Register routers
    app.include_router(auth_router.router, prefix="/api/v0")
    app.include_router(google_router.router, prefix="/api/v0")
    app.include_router(journals_router.router, prefix="/api/v0")
    app.include_router(llm_admin_router.router, prefix="/api/v0")
    app.include_router(chat_router.router, prefix="/api/v0")
    app.include_router(chat_rest_router.router, prefix="/api/v0")
    app.include_router(tags_router.router, prefix="/api/v0")
    app.include_router(feedback_router.router, prefix="/api/v0")
    app.include_router(admin_stats_router.router, prefix="/api/v0")
    app.include_router(discoveries_router.router, prefix="/api/v0")

    # Dev-only memory management routes
    if not settings.is_production:
        from app.memory.api.routes import user_model as user_model_router
        app.include_router(user_model_router.router, prefix="/api/v0")
        logger.info("memory_dev_routes_enabled")

    @app.get("/", tags=["health"])
    async def root():
        """Root endpoint - health check."""
        return {
            "status": "healthy",
            "app": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
        }

    @app.get("/health", tags=["health"])
    async def health_check(client: AsyncIOMotorClient = Depends(get_client)):
        """Health check endpoint with database connectivity check."""
        try:
            # Check database connection
            await client.admin.command('ping')
            
            return {
                "status": "healthy",
                "database": "connected",
                "app": settings.app_name,
                "version": settings.app_version
            }
        except Exception as e:
            logger.error("health_check_failed", error=str(e))
            return JSONResponse(
                status_code=503,
                content={
                    "status": "unhealthy",
                    "database": "disconnected",
                    "error": str(e)
                }
            )

    return app


app = create_app()

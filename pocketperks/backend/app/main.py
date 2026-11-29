import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from fastapi import HTTPException as FastAPIHTTPException

from app.config import Settings, get_settings
from app.db import check_database
from app.postgres import check_pool, open_pool
from app.automatic_campaign_templates import ensure_default_templates
from app.auth import allowed_roles, authenticate_request
from app.routers.leads import batch_router, integration_router as leads_integration_router, router as leads_router
from app.routers.auth import router as auth_router
from app.routers.team import router as team_router
from app.routers.campaigns import router as campaigns_router
from app.routers.drafts import router as drafts_router
from app.routers.campaign_runs import router as campaign_runs_router, runs_router
from app.routers.approvals import router as approvals_router
from app.routers.dashboard import router as dashboard_router
from app.routers.lead_replies import router as lead_replies_router
from app.routers.suppressions import router as suppressions_router
from app.routers.instantly_accounts import router as instantly_accounts_router
from app.routers.instantly_webhooks import router as instantly_webhooks_router
from app.services.campaign_queue_worker import run_campaign_queue_worker
from app.services.instantly_sync_worker import run_instantly_sync_worker
from app.services.instantly_replies_worker import run_instantly_replies_worker
from app.services.instantly_lifecycle_worker import run_instantly_lifecycle_worker
from app.services.instantly_webhook_worker import run_instantly_webhook_worker


def create_app(*, auth_enabled: bool = True, queue_worker_enabled: bool = False) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker_tasks = []
        app.state.postgres_pool = None
        if not settings.database_url.strip() and queue_worker_enabled:
            raise RuntimeError("DATABASE_URL is required. PocketPerks runs on PostgreSQL only.")
        if settings.database_url.strip():
            app.state.postgres_pool = await open_pool(settings.database_url)
            await ensure_default_templates(app.state.postgres_pool)
        if queue_worker_enabled:
            worker_tasks.append(asyncio.create_task(
                run_campaign_queue_worker(settings,app.state.postgres_pool), name="pocketperks-personalization-worker"))
            worker_tasks.append(asyncio.create_task(
                run_instantly_sync_worker(settings,app.state.postgres_pool), name="pocketperks-instantly-sync-worker"))
            if settings.instantly_api_key:
                worker_tasks.append(asyncio.create_task(
                    run_instantly_replies_worker(settings,app.state.postgres_pool), name="pocketperks-instantly-replies-worker"))
                worker_tasks.append(asyncio.create_task(
                    run_instantly_lifecycle_worker(settings,app.state.postgres_pool), name="pocketperks-instantly-lifecycle-worker"))
            if settings.instantly_webhook_secret:
                worker_tasks.append(asyncio.create_task(
                    run_instantly_webhook_worker(settings,app.state.postgres_pool), name="pocketperks-instantly-webhook-worker"))
        yield
        for worker_task in worker_tasks:
            worker_task.cancel()
        if worker_tasks:
            await asyncio.gather(*worker_tasks, return_exceptions=True)
        if app.state.postgres_pool is not None:
            await app.state.postgres_pool.close()

    app = FastAPI(title="PocketPerks API", lifespan=lifespan)
    app.state.queue_worker_enabled = queue_worker_enabled
    app.state.settings = settings
    app.state.postgres_pool = None
    app.include_router(auth_router)
    app.include_router(team_router)
    app.include_router(leads_router)
    app.include_router(leads_integration_router)
    app.include_router(batch_router)
    app.include_router(campaigns_router)
    app.include_router(drafts_router)
    app.include_router(campaign_runs_router)
    app.include_router(runs_router)
    app.include_router(approvals_router)
    app.include_router(dashboard_router)
    app.include_router(lead_replies_router)
    app.include_router(suppressions_router)
    app.include_router(instantly_accounts_router)
    app.include_router(instantly_webhooks_router)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-PocketPerks-Import-Key"],
        allow_credentials=True,
    )

    @app.middleware("http")
    async def require_workspace_access(request: Request, call_next):
        path = request.url.path
        if (not auth_enabled or not path.startswith("/api/") or path == "/api/health"
                or (path == "/api/integrations/leads/import" and request.method == "POST")
                or (path.startswith("/api/integrations/leads/import/") and path.endswith("/status") and request.method == "GET")
                or (path == "/api/webhooks/instantly" and request.method == "POST")
                or path in {"/api/auth/sign-in", "/api/auth/refresh", "/api/auth/sign-out",
                            "/api/auth/password-reset", "/api/auth/password-reset/confirm",
                            "/api/auth/email-change/confirm", "/api/auth/invitations/accept",
                            "/api/auth/role-change/confirm"}
                or request.method == "OPTIONS"):
            return await call_next(request)
        try:
            user = await authenticate_request(request, settings)
            if user["role"] not in allowed_roles(path, request.method):
                return JSONResponse(status_code=403, content={"detail": "Your workspace role cannot perform this action."})
            request.state.workspace_user = user
        except FastAPIHTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)
        return await call_next(request)

    @app.middleware("http")
    async def harden_responses(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"error": "request_error", "detail": exc.detail})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": "validation_error", "detail": "Please check the request fields."})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        return JSONResponse(status_code=500, content={"error": "internal_error", "detail": "An unexpected server error occurred."})

    @app.get("/api/health")
    async def health(config: Settings = Depends(get_settings)):
        pool = getattr(app.state, "postgres_pool", None)
        connected = (await check_pool(pool)) if pool is not None else await check_database(config)
        payload = {
            "status": "ok" if connected else "degraded",
            "backend": "ok",
            "database": "connected" if connected else "unavailable",
            "send_mode": config.send_mode,
        }
        if not connected:
            detail = "Check the PostgreSQL connection and apply the database migrations."
            payload.update(error="database_unavailable", detail=detail)
        return JSONResponse(status_code=200 if connected else 503, content=payload)

    @app.get("/api/auth/me")
    async def current_workspace_user(request: Request):
        return request.state.workspace_user

    return app


app = create_app(queue_worker_enabled=True)

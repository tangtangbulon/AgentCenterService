import inspect
from typing import Awaitable, Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse


def create_health_router(service_name: str,
                         readiness_checks: dict[str, Callable[[], Awaitable[bool] | bool]] | None = None) -> APIRouter:
    router = APIRouter()
    checks = readiness_checks or {}

    @router.get("/healthz")
    async def healthz():
        return {"status": "ok", "service": service_name}

    @router.get("/readyz")
    async def readyz():
        results = {}
        for name, fn in checks.items():
            try:
                r = fn()
                if inspect.isawaitable(r):
                    r = await r
                results[name] = bool(r)
            except Exception:
                results[name] = False
        ok = all(results.values())
        return JSONResponse({"status": "ready" if ok else "not_ready", "checks": results},
                            status_code=200 if ok else 503)

    return router

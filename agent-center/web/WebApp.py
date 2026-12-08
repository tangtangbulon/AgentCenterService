import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from ac_core.health import create_health_router
from ac_core.security import TraceMiddleware
from agent.Agents import build_agents
from agent.cancellation import CancellationManager
from agent.prompts.SystemPromptConfig import system_prompt_config
from config.runtime import RuntimeContainer, config_manager, logger
from dao.AppDAO import AppDAO
from dao.ChatSessionDAO import ChatSessionDAO
from web.RequestFilter import GatewayAuthMiddleware
from web.routers.AuthRouter import auth_router
from web.routers.ChatRouter import chat_router
from web.routers.SessionRouter import session_router


def create_app(
    runtime: RuntimeContainer | None = None,
    agents: dict[int, Any] | None = None,
    gateway_secret: str | None = None,
    enable_docs: bool | None = None,
    app_env: str | None = None,
):
    rt = runtime or RuntimeContainer()
    app_dao = AppDAO(rt.session_maker, rt.jwt)
    session_dao = ChatSessionDAO(rt.session_maker)
    cancellation = CancellationManager(rt.redis)
    agent_map = agents if agents is not None else build_agents(rt.get_checkpointer, session_dao, cancellation)

    docs_flag = (
        enable_docs
        if enable_docs is not None
        else (str(config_manager.get("server.enable-docs", "false")).lower() == "true")
    )
    env_name = app_env or str(config_manager.get("security.app-env", "prod"))
    gw_secret = gateway_secret if gateway_secret is not None else str(config_manager.get("security.gateway-secret", ""))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        system_prompt_config.bind(rt.prompt_watcher)
        if rt.nacos.enabled:
            await rt.prompt_watcher.start()
        await cancellation.start()
        for ag in agent_map.values():
            if hasattr(ag, "init"):
                try:
                    await ag.init()
                except Exception:
                    logger.exception("Agent init warning for id=%s", ag.id())

        svc_name = str(config_manager.get("nacos.discovery.name", "agent-center"))
        ip = str(config_manager.get("nacos.discovery.ip") or "127.0.0.1")
        port = int(config_manager.get("server.port", 18089))
        try:
            await rt.nacos.register(svc_name, ip, port)
        except Exception:
            logger.exception("Nacos registration failed")

        try:
            yield
        finally:
            # Ordered graceful shutdown: deregister -> stop watchers -> destroy agents -> close pools
            await rt.nacos.deregister(svc_name, ip, port)
            await cancellation.close()
            await rt.prompt_watcher.stop()
            for ag in agent_map.values():
                if hasattr(ag, "destroy"):
                    try:
                        await ag.destroy()
                    except Exception:
                        logger.exception("Agent destroy error")
            await rt.close()

    app = FastAPI(
        title="AgentCenter",
        lifespan=lifespan,
        docs_url="/docs" if docs_flag else None,
        openapi_url="/openapi.json" if docs_flag else None,
        redoc_url="/redoc" if docs_flag else None,
    )
    app.state.runtime = rt
    app.state.app_dao = app_dao
    app.state.session_dao = session_dao
    app.state.cancellation = cancellation
    app.state.agents = agent_map

    @app.exception_handler(Exception)
    async def system_exception_handler(_request: Request, exc: Exception):
        if isinstance(exc, HTTPException):
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        logger.exception("Unhandled server exception")
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    app.include_router(create_health_router("agent-center"))
    app.include_router(auth_router, prefix="/auth")
    app.include_router(session_router, prefix="/session")
    app.include_router(chat_router, prefix="/chat")

    return TraceMiddleware(
        GatewayAuthMiddleware(
            app,
            jwt_service=rt.jwt,
            gateway_secret=gw_secret,
            enable_docs=docs_flag,
            app_env=env_name,
        )
    )

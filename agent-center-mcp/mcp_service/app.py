import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import orjson
from fastapi import FastAPI
from mcp.server.fastmcp import FastMCP

from ac_core.config import ConfigManager
from ac_core.health import create_health_router
from ac_core.http_client import AsyncHttpClient
from ac_core.logging import setup_logging
from ac_core.nacos_manager import NacosManager
from ac_core.security import InternalAuthMiddleware, TraceMiddleware


@dataclass
class MCPDeps:
    config: ConfigManager
    http_client: AsyncHttpClient
    nacos: NacosManager
    logger: Any


def _default_deps(config_path: str | Path | None = None) -> MCPDeps:
    cfg_path = config_path or (Path(__file__).resolve().parent.parent / "application.yml")
    cfg = ConfigManager.from_yaml(cfg_path)
    logger = setup_logging("agent-center-mcp", level=str(cfg.get("server.logger.level", "INFO")))
    http_client = AsyncHttpClient(timeout=20.0, retries=1)
    nacos = NacosManager(
        server_addr=cfg.get("nacos.server-addr"),
        namespace=cfg.get("nacos.discovery.namespace", "public"),
        username=cfg.get("nacos.username"),
        password=cfg.get("nacos.password"),
        group=cfg.get("nacos.config.group", "DEFAULT_GROUP"),
        enabled=str(cfg.get("nacos.enabled", "true")).lower() != "false",
    )
    return MCPDeps(config=cfg, http_client=http_client, nacos=nacos, logger=logger)


def err_json(code: int, message: str) -> str:
    return orjson.dumps({"error": True, "code": code, "message": message}).decode("utf-8")


async def resolve_base_url(deps: MCPDeps, service_name: str, fallback_url: str) -> str:
    inst = await deps.nacos.select_healthy_instance(service_name)
    if inst and inst.get("ip") and inst.get("port"):
        return f"http://{inst['ip']}:{inst['port']}"
    return fallback_url.rstrip("/")


def build_mcp_server(deps: MCPDeps) -> FastMCP:
    from .tools.course_tools import register as register_course
    from .tools.order_tools import register as register_order
    from .tools.rag_tools import register as register_rag

    host = str(deps.config.get("server.host", "0.0.0.0"))
    port = int(deps.config.get("server.port", 18099))
    mcp = FastMCP(name="AgentCenterServer", host=host, port=port, stateless_http=True)
    register_course(mcp, deps)
    register_order(mcp, deps)
    register_rag(mcp, deps)
    return mcp


def create_mcp_app(
    http_client: AsyncHttpClient | None = None,
    nacos: NacosManager | None = None,
    internal_token: str | None = None,
    config_path: str | Path | None = None,
):
    deps = _default_deps(config_path)
    if http_client is not None:
        deps.http_client = http_client
    if nacos is not None:
        deps.nacos = nacos

    mcp = build_mcp_server(deps)
    mcp_starlette = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        svc_name = str(deps.config.get("nacos.discovery.name", "agent-center-mcp"))
        ip = str(deps.config.get("nacos.discovery.ip") or "127.0.0.1")
        port = int(deps.config.get("server.port", 18099))
        async with mcp.session_manager.run():
            try:
                await deps.nacos.register(svc_name, ip, port)
            except Exception:
                deps.logger.exception("Nacos registration failed for %s", svc_name)
            try:
                yield
            finally:
                await deps.nacos.deregister(svc_name, ip, port)
                await deps.http_client.aclose()

    app = FastAPI(title="AgentCenter MCP Server", lifespan=lifespan)
    app.state.mcp = mcp
    app.state.deps = deps
    app.include_router(create_health_router("agent-center-mcp"))
    app.mount("/", mcp_starlette)

    token = internal_token if internal_token is not None else os.environ.get("AC_INTERNAL_TOKEN", "")
    return TraceMiddleware(InternalAuthMiddleware(app, token=token))

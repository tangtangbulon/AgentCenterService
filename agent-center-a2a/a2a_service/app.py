import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes.agent_card_routes import create_agent_card_routes
from a2a.server.routes.jsonrpc_routes import create_jsonrpc_routes
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from fastapi import FastAPI
from starlette.applications import Starlette

from ac_core.config import ConfigManager
from ac_core.health import create_health_router
from ac_core.logging import setup_logging
from ac_core.nacos_manager import NacosManager, PromptWatcher
from ac_core.security import InternalAuthMiddleware, TraceMiddleware

from .agents import AGENT_CLASSES
from .executor import MyExecutor
from .mcp_client import MCPToolRegistry
from .task_store import BoundedTaskStore

ALL_SLUGS = ("recommend", "buy", "consult", "knowledge", "unknown")


def build_agent_card(cfg: ConfigManager, slug: str, public_base_url: str) -> AgentCard:
    base = public_base_url.rstrip("/")
    card_cfg = cfg.get(f"app.{slug}.card", {}) or {}
    skills_cfg = cfg.get(f"app.{slug}.skills", []) or []
    skills = [
        AgentSkill(
            id=str(s.get("id", slug)),
            name=str(s.get("name", slug)),
            description=str(s.get("description", "")),
            tags=[str(t) for t in (s.get("tags") or [])],
            examples=[str(e) for e in (s.get("examples") or [])],
        )
        for s in skills_cfg
    ]
    return AgentCard(
        name=str(card_cfg.get("name", f"{slug.title()}Agent")),
        description=str(card_cfg.get("description", "")),
        version=str(card_cfg.get("version", "1.0.0")),
        supported_interfaces=[
            AgentInterface(
                url=f"{base}/{slug}/",
                protocol_binding="JSONRPC",
                protocol_version="1.0",
            )
        ],
        capabilities=AgentCapabilities(streaming=True),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=skills,
    )


def create_a2a_app(
    slugs: tuple[str, ...] = ALL_SLUGS,
    agents: dict[str, Any] | None = None,
    nacos: NacosManager | None = None,
    prompt_watcher: PromptWatcher | None = None,
    task_store_factory: Callable[[], BoundedTaskStore] | None = None,
    internal_token: str | None = None,
    public_base_url: str | None = None,
    config_path: str | Path | None = None,
):
    cfg_path = config_path or (Path(__file__).resolve().parent.parent / "application.yml")
    cfg = ConfigManager.from_yaml(cfg_path)
    logger = setup_logging("agent-center-a2a", level=str(cfg.get("server.logger.level", "INFO")))

    if nacos is None:
        nacos = NacosManager(
            server_addr=cfg.get("nacos.server-addr"),
            namespace=cfg.get("nacos.discovery.namespace", "public"),
            username=cfg.get("nacos.username"),
            password=cfg.get("nacos.password"),
            group=cfg.get("nacos.config.group", "DEFAULT_GROUP"),
            enabled=str(cfg.get("nacos.enabled", "true")).lower() != "false",
        )

    if prompt_watcher is None:
        data_ids = [
            cfg.get(f"prompt.{s}.chat.data-id")
            for s in slugs
            if cfg.get(f"prompt.{s}.chat.data-id")
        ]
        prompt_watcher = PromptWatcher(nacos, data_ids, interval=60.0)

    mcp_servers = cfg.get("mcp-servers", []) or []
    mcp_url = str(mcp_servers[0].get("url")) if mcp_servers else os.environ.get("MCP_SERVER_URL", "http://127.0.0.1:18099/mcp")
    tok = internal_token if internal_token is not None else os.environ.get("AC_INTERNAL_TOKEN", "")
    mcp_registry = MCPToolRegistry(mcp_url=mcp_url, internal_token=tok)

    built_agents: dict[str, Any] = {}
    for slug in slugs:
        if agents and slug in agents:
            built_agents[slug] = agents[slug]
        else:
            cls = AGENT_CLASSES[slug]
            built_agents[slug] = cls(cfg=cfg, prompt_watcher=prompt_watcher, mcp_registry=mcp_registry, logger=logger)

    base_url = public_base_url or str(cfg.get("server.public-base-url", "http://127.0.0.1:3600"))
    store_maker = task_store_factory or (lambda: BoundedTaskStore(max_tasks=2000, ttl_seconds=3600.0))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if nacos.enabled:
            await prompt_watcher.start()
        for ag in built_agents.values():
            if hasattr(ag, "init"):
                try:
                    await ag.init()
                except Exception:
                    logger.exception("Agent init warning")
        svc_name = str(cfg.get("nacos.discovery.name", "agent-center-a2a"))
        ip = str(cfg.get("nacos.discovery.ip") or "127.0.0.1")
        port = int(cfg.get("server.port", 3600))
        try:
            await nacos.register(svc_name, ip, port)
        except Exception:
            logger.exception("Nacos registration failed for %s", svc_name)
        try:
            yield
        finally:
            await nacos.deregister(svc_name, ip, port)
            await prompt_watcher.stop()

    app = FastAPI(title="AgentCenter A2A Service", lifespan=lifespan)
    app.state.agents = built_agents
    app.state.cfg = cfg
    app.include_router(create_health_router("agent-center-a2a"))

    executors: dict[str, MyExecutor] = {}
    task_stores: dict[str, BoundedTaskStore] = {}
    for slug in slugs:
        card = build_agent_card(cfg, slug, base_url)
        store = store_maker()
        executor = MyExecutor(built_agents[slug])
        handler = DefaultRequestHandler(agent_executor=executor, task_store=store, agent_card=card)
        routes = create_agent_card_routes(card) + create_jsonrpc_routes(
            handler, rpc_url="/", enable_v0_3_compat=True
        )
        sub_app = Starlette(routes=routes)
        app.mount(f"/{slug}", sub_app)
        executors[slug] = executor
        task_stores[slug] = store

    app.state.executors = executors
    app.state.task_stores = task_stores

    return TraceMiddleware(
        InternalAuthMiddleware(
            app,
            token=tok,
            bypass_paths=("/healthz", "/readyz"),
            bypass_suffixes=("/.well-known/agent-card.json", "/.well-known/agent.json"),
        )
    )

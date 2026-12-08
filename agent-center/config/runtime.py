import asyncio
import base64
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

from ac_core.config import ConfigManager
from ac_core.http_client import AsyncHttpClient
from ac_core.logging import setup_logging
from ac_core.nacos_manager import NacosManager, PromptWatcher
from ac_core.security import JWTService
from ac_core.snowflake import Snowflake

Base = declarative_base()

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
config_manager = ConfigManager.from_yaml(_PROJECT_ROOT / "application.yml")
logger = setup_logging("agent-center", level=str(config_manager.get("server.logger.level", "INFO")))
snowflake = Snowflake()


def decode_pem(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = raw.strip()
    if "BEGIN " in raw:
        return raw.replace("\\n", "\n")
    try:
        decoded = base64.b64decode(raw).decode("utf-8")
        if "BEGIN " in decoded:
            return decoded
    except Exception:
        pass
    return raw


def create_db_engine(url: str | None = None) -> AsyncEngine:
    db_url = url or str(config_manager.get("db.url"))
    kw: dict[str, Any] = {
        "echo": str(config_manager.get("db.echo", "false")).lower() == "true",
        "pool_pre_ping": True,
    }
    if not db_url.startswith("sqlite"):
        kw.update(
            pool_size=int(config_manager.get("db.pool_size", 10)),
            max_overflow=int(config_manager.get("db.max_overflow", 20)),
            pool_timeout=int(config_manager.get("db.pool_timeout", 30)),
            pool_recycle=int(config_manager.get("db.pool_recycle", 1800)),
        )
    return create_async_engine(db_url, **kw)


def create_session_maker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def create_redis_client():
    import redis.asyncio as aioredis

    pwd = config_manager.get("redis.password", None)
    return aioredis.Redis(
        host=str(config_manager.get("redis.host", "127.0.0.1")),
        port=int(config_manager.get("redis.port", 6379)),
        password=str(pwd) if pwd else None,
        decode_responses=True,
        socket_connect_timeout=5.0,
        socket_timeout=5.0,
        health_check_interval=30,
    )


def create_jwt_service(priv: str | None = None, pub: str | None = None) -> JWTService:
    priv_pem = decode_pem(priv or config_manager.get("jwt.private_key"))
    pub_pem = decode_pem(pub or config_manager.get("jwt.public_key"))
    return JWTService(private_key_pem=priv_pem, public_key_pem=pub_pem)


class RuntimeContainer:
    """Holds lifecycle-managed async resources for agent-center (no import-time I/O)."""

    def __init__(
        self,
        db_engine: AsyncEngine | None = None,
        redis_client: Any = None,
        jwt_service: JWTService | None = None,
        nacos: NacosManager | None = None,
        http_client: AsyncHttpClient | None = None,
        checkpointer: Any = None,
    ):
        self.db_engine = db_engine or create_db_engine()
        self.session_maker = create_session_maker(self.db_engine)
        self.redis = redis_client if redis_client is not None else create_redis_client()
        self.jwt = jwt_service or create_jwt_service()
        self.nacos = nacos or NacosManager(
            server_addr=config_manager.get("nacos.server-addr"),
            namespace=config_manager.get("nacos.discovery.namespace", "public"),
            username=config_manager.get("nacos.username"),
            password=config_manager.get("nacos.password"),
            group=config_manager.get("nacos.config.group", "DEFAULT_GROUP"),
            enabled=str(config_manager.get("nacos.enabled", "true")).lower() != "false",
        )
        self.http_client = http_client or AsyncHttpClient(timeout=30.0, retries=1)
        prompt_ids = [
            config_manager.get(k)
            for k in (
                "prompt.route.chat.data-id",
                "prompt.recommend.chat.data-id",
                "prompt.buy.chat.data-id",
                "prompt.consult.chat.data-id",
                "prompt.knowledge.chat.data-id",
                "prompt.unknown.chat.data-id",
                "prompt.text.chat.data-id",
                "prompt.system.chat.data-id",
                "prompt.a2a.intent.data-id",
            )
            if config_manager.get(k)
        ]
        self.prompt_watcher = PromptWatcher(self.nacos, prompt_ids, interval=60.0)
        self._pg_pool = None
        self._pg_lock = asyncio.Lock()
        self.checkpointer = checkpointer

    async def get_checkpointer(self):
        if self.checkpointer is not None:
            return self.checkpointer
        async with self._pg_lock:
            if self.checkpointer is not None:
                return self.checkpointer
            pg_url = config_manager.get("ai.agent.checkpointer.postgres.url")
            if pg_url:
                from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
                from psycopg_pool import AsyncConnectionPool

                self._pg_pool = AsyncConnectionPool(
                    conninfo=str(pg_url),
                    min_size=int(config_manager.get("ai.agent.checkpointer.postgres.min", 5)),
                    max_size=int(config_manager.get("ai.agent.checkpointer.postgres.max", 10)),
                    open=False,
                )
                await self._pg_pool.open()
                saver = AsyncPostgresSaver(self._pg_pool)
                await saver.setup()
                self.checkpointer = saver
            else:
                from langgraph.checkpoint.memory import InMemorySaver

                self.checkpointer = InMemorySaver()
            return self.checkpointer

    async def close(self) -> None:
        if self._pg_pool is not None:
            await self._pg_pool.close()
            self._pg_pool = None
        await self.http_client.aclose()
        await self.db_engine.dispose()
        if hasattr(self.redis, "aclose"):
            await self.redis.aclose()
        elif hasattr(self.redis, "close"):
            res = self.redis.close()
            if asyncio.iscoroutine(res):
                await res

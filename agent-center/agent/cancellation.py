import asyncio
import logging
from typing import Any

log = logging.getLogger("agent-center.cancel")
CHANNEL = "agent_center:stop"


class CancellationManager:
    """O(1) in-memory per-token cancellation check + optional Redis Pub/Sub cross-replica fanout."""

    def __init__(self, redis_client: Any = None):
        self._redis = redis_client
        self._events: dict[tuple[int, str], asyncio.Event] = {}
        self._task: asyncio.Task | None = None

    def register(self, agent_id: int, session_id: str) -> asyncio.Event:
        key = (int(agent_id), session_id)
        ev = asyncio.Event()
        self._events[key] = ev
        return ev

    def is_stopped(self, agent_id: int, session_id: str) -> bool:
        ev = self._events.get((int(agent_id), session_id))
        return ev is not None and ev.is_set()

    def clear(self, agent_id: int, session_id: str) -> None:
        self._events.pop((int(agent_id), session_id), None)

    async def stop(self, agent_id: int, session_id: str) -> None:
        key = (int(agent_id), session_id)
        ev = self._events.get(key)
        if ev is not None:
            ev.set()
        if self._redis is not None and hasattr(self._redis, "publish"):
            try:
                await self._redis.publish(CHANNEL, f"{int(agent_id)}:{session_id}")
            except Exception as e:
                log.debug("Redis publish stop ignored: %s", e)

    async def start(self) -> None:
        if self._redis is None or not hasattr(self._redis, "pubsub"):
            return
        self._task = asyncio.create_task(self._listen())

    async def _listen(self) -> None:
        try:
            pubsub = self._redis.pubsub()
            await pubsub.subscribe(CHANNEL)
            async for msg in pubsub.listen():
                if msg.get("type") != "message":
                    continue
                data = str(msg.get("data", ""))
                if ":" in data:
                    aid_s, sid = data.split(":", 1)
                    try:
                        ev = self._events.get((int(aid_s), sid))
                        if ev is not None:
                            ev.set()
                    except ValueError:
                        pass
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.warning("Cancellation pubsub listener stopped: %s", e)

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

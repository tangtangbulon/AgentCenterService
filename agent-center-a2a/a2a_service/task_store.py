import asyncio
import time
from collections import OrderedDict

from a2a.server.context import ServerCallContext
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import Task


class BoundedTaskStore(InMemoryTaskStore):
    """In-memory TaskStore with max-capacity LRU eviction and TTL expiration."""

    def __init__(self, max_tasks: int = 2000, ttl_seconds: float = 3600.0):
        super().__init__(use_copying=True)
        self.max_tasks = max_tasks
        self.ttl_seconds = ttl_seconds
        self._order: OrderedDict[str, tuple[float, ServerCallContext]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def save(self, task: Task, context: ServerCallContext) -> None:
        now = time.monotonic()
        async with self._lock:
            self._evict_expired_locked(now, context)
            if task.id in self._order:
                self._order.move_to_end(task.id)
            self._order[task.id] = (now, context)
            await super().save(task, context)
            while len(self._order) > self.max_tasks:
                old_id, (_, old_ctx) = self._order.popitem(last=False)
                await super().delete(old_id, old_ctx)

    async def get(self, task_id: str, context: ServerCallContext) -> Task | None:
        now = time.monotonic()
        async with self._lock:
            entry = self._order.get(task_id)
            if entry is not None and (now - entry[0]) > self.ttl_seconds:
                self._order.pop(task_id, None)
                await super().delete(task_id, entry[1])
                return None
        return await super().get(task_id, context)

    def _evict_expired_locked(self, now: float, fallback_ctx: ServerCallContext) -> None:
        expired = [tid for tid, (ts, _) in self._order.items() if (now - ts) > self.ttl_seconds]
        for tid in expired:
            _, ctx = self._order.pop(tid)
            # schedule deletion synchronously via store dict
            try:
                self._impl._tasks.pop(tid, None)  # best-effort fast drop
            except Exception:
                pass

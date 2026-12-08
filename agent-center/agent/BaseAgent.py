import asyncio
from abc import ABC, abstractmethod
from typing import Any, AsyncIterable

import orjson

STOP_EVENT = {"eventType": 1002}


def format_sse_data(data: dict) -> str:
    return f"data: {orjson.dumps(data).decode('utf-8')}\n\n"


def make_sse_event(event_type: int, data: Any) -> str:
    return format_sse_data({"eventType": event_type, "eventData": data})


async def with_sse_heartbeat(stream: AsyncIterable[str], interval: float = 15.0) -> AsyncIterable[str]:
    """Wrap an SSE async iterable and emit `: ping\n\n` if upstream is silent > interval seconds."""
    it = stream.__aiter__()
    pending: asyncio.Task | None = None
    try:
        while True:
            if pending is None:
                pending = asyncio.create_task(it.__anext__())
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield ": ping\n\n"
                continue
            try:
                item = pending.result()
            except StopAsyncIteration:
                break
            finally:
                pending = None
            yield item
    finally:
        if pending is not None and not pending.done():
            pending.cancel()


class BaseAgent(ABC):
    async def init(self) -> None:
        return None

    async def destroy(self) -> None:
        return None

    @abstractmethod
    async def execute(self, question: str, session_id: str, user_id: int, user_token: str) -> AsyncIterable[str]:
        pass

    @abstractmethod
    def id(self) -> int:
        pass

    async def session_detail(self, user_id: int, session_id: str) -> list:
        return []

    async def delete_session(self, user_id: int, session_id: str) -> None:
        return None

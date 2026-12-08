import os
import uuid
from typing import Any, AsyncIterator

import httpx
from a2a.client import ClientFactory
from a2a.client.card_resolver import A2ACardResolver
from a2a.types import (
    AgentCard,
    Message,
    Part,
    Role,
    SendMessageRequest,
    TaskArtifactUpdateEvent,
    TaskStatusUpdateEvent,
)
from google.protobuf.json_format import MessageToDict, ParseDict
from google.protobuf.struct_pb2 import Struct

from ac_core.context import get_request_id, get_user_id, get_user_token
from config import config_manager, logger


class TJA2AClient:
    """Pooled A2A client (a2a-sdk 1.4.0) with lazy card discovery and header propagation."""

    def __init__(self, http_client: httpx.AsyncClient | None = None):
        self._http = http_client
        self._owns_http = http_client is None
        self.agent_cards: dict[str, AgentCard] = {}

    def _get_http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                timeout=httpx.Timeout(60.0, connect=5.0),
                limits=httpx.Limits(max_connections=100, max_keepalive_connections=30),
            )
        return self._http

    def _server_urls(self) -> list[str]:
        base = str(config_manager.get("a2a.base-url", "http://127.0.0.1:3600")).rstrip("/")
        slugs = config_manager.get("a2a.slugs") or ["recommend", "buy", "consult", "knowledge", "unknown"]
        return [f"{base}/{s}/" for s in slugs]

    async def discover_cards(self) -> dict[str, AgentCard]:
        client = self._get_http()
        for url in self._server_urls():
            try:
                resolver = A2ACardResolver(httpx_client=client, base_url=url.rstrip("/"))
                card = await resolver.get_agent_card()
                self.agent_cards[card.name] = card
            except Exception as e:
                logger.warning("A2A card discovery skipped for %s: %s", url, e)
        return self.agent_cards

    async def send_message(
        self,
        agent_name: str,
        question: str,
        history: list[dict] | None = None,
        user_token: str = "",
        request_id: str = "",
    ) -> AsyncIterator[dict[str, Any]]:
        if not self.agent_cards:
            await self.discover_cards()
        if agent_name not in self.agent_cards:
            agent_name = "UnknownAgent" if "UnknownAgent" in self.agent_cards else next(iter(self.agent_cards), "")
        if not agent_name or agent_name not in self.agent_cards:
            yield {"error": True, "content": "A2A 服务暂不可用"}
            return

        card = self.agent_cards[agent_name]
        headers = {}
        internal_token = config_manager.get("security.internal-token") or os.environ.get("AC_INTERNAL_TOKEN", "")
        if internal_token:
            headers["X-Internal-Token"] = str(internal_token)
        rid = request_id or get_request_id()
        if rid:
            headers["X-Request-Id"] = rid
        uid = get_user_id()
        if uid:
            headers["X-User-Id"] = uid
        ut = user_token or get_user_token()
        if ut:
            headers["X-User-Token"] = ut

        client = self._get_http()
        factory = ClientFactory(card)
        a2a_client = factory.create(card)

        meta = Struct()
        ParseDict(
            {"history": history or [], "user_token": ut, "user_id": uid, "request_id": rid},
            meta,
        )
        msg = Message(
            message_id=uuid.uuid4().hex,
            role=Role.ROLE_USER,
            parts=[Part(text=question)],
            metadata=meta,
        )
        req = SendMessageRequest(message=msg)
        async for ev in a2a_client.send_message(req):
            if hasattr(ev, "artifact_update") and ev.HasField("artifact_update"):
                au: TaskArtifactUpdateEvent = ev.artifact_update
                if au.artifact and au.artifact.parts:
                    txt = getattr(au.artifact.parts[0], "text", "")
                    if txt:
                        yield {"type": "text", "content": txt}
            elif hasattr(ev, "status_update") and ev.HasField("status_update"):
                su: TaskStatusUpdateEvent = ev.status_update
                if su.metadata and len(su.metadata.fields) > 0:
                    md = MessageToDict(su.metadata)
                    if md.get("tool_result"):
                        yield {"type": "tool_result", "content": md["tool_result"]}

    async def aclose(self) -> None:
        if self._owns_http and self._http is not None:
            await self._http.aclose()
            self._http = None

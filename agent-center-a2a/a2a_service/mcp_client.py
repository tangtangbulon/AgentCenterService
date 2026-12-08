import os
from typing import Any

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.interceptors import MCPToolCallRequest

from ac_core.context import get_request_id, get_user_id, get_user_token


async def header_forwarding_interceptor(request: MCPToolCallRequest, handler: Any):
    """Propagate X-Internal-Token, X-User-Token, X-User-Id, and X-Request-Id via HTTP headers."""
    headers = dict(getattr(request, "headers", None) or {})
    internal_token = os.environ.get("AC_INTERNAL_TOKEN", "")
    if internal_token:
        headers["X-Internal-Token"] = internal_token
    rid = get_request_id()
    if rid:
        headers["X-Request-Id"] = rid
    uid = get_user_id()
    if uid:
        headers["X-User-Id"] = uid
    ut = get_user_token()
    if ut:
        headers["X-User-Token"] = ut
    if hasattr(request, "override"):
        request = request.override(headers=headers)
    return await handler(request)


class MCPToolRegistry:
    """Lazy, resilient MCP tool loader (never runs asyncio.run at import time)."""

    def __init__(self, mcp_url: str, internal_token: str = ""):
        self.mcp_url = mcp_url
        self.internal_token = internal_token
        self._tools: dict[str, Any] = {}

    async def get_tools(self, names: list[str]) -> list[Any]:
        if not names:
            return []
        missing = [n for n in names if n not in self._tools]
        if missing:
            headers = {}
            tok = self.internal_token or os.environ.get("AC_INTERNAL_TOKEN", "")
            if tok:
                headers["X-Internal-Token"] = tok
            client = MultiServerMCPClient(
                connections={
                    "agent_center_mcp": {
                        "transport": "streamable_http",
                        "url": self.mcp_url,
                        "headers": headers,
                    }
                },
                tool_interceptors=[header_forwarding_interceptor],
            )
            loaded = await client.get_tools()
            for t in loaded:
                self._tools[t.name] = t
        return [self._tools[n] for n in names if n in self._tools]

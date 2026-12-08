import os
from typing import Any, Iterable

import orjson
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.interceptors import MCPToolCallRequest

from ac_core.context import get_request_id, get_user_id, get_user_token
from config import config_manager, logger


async def header_forwarding_interceptor(request: MCPToolCallRequest, handler: Any):
    """Forward auth & trace context via HTTP headers (never via tool arguments)."""
    headers = dict(getattr(request, "headers", None) or {})
    internal_token = config_manager.get("security.internal-token") or os.environ.get("AC_INTERNAL_TOKEN", "")
    if internal_token:
        headers["X-Internal-Token"] = str(internal_token)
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


class MCPService:
    """Lazy, resilient MCP tool loader and tool-result parser."""

    def __init__(self):
        self._tools: dict[str, Any] = {}

    async def get_tools(self, names: list[str]) -> list[Any]:
        if not names:
            return []
        missing = [n for n in names if n not in self._tools]
        if missing:
            servers = config_manager.get("mcp-servers") or []
            url = (
                str(servers[0].get("url"))
                if servers
                else os.environ.get("MCP_SERVER_URL", "http://127.0.0.1:18099/mcp")
            )
            headers = {}
            internal_token = config_manager.get("security.internal-token") or os.environ.get("AC_INTERNAL_TOKEN", "")
            if internal_token:
                headers["X-Internal-Token"] = str(internal_token)
            client = MultiServerMCPClient(
                connections={
                    "agent_center_mcp": {
                        "transport": "streamable_http",
                        "url": url,
                        "headers": headers,
                    }
                },
                tool_interceptors=[header_forwarding_interceptor],
            )
            loaded = await client.get_tools()
            for t in loaded:
                self._tools[t.name] = t
        return [self._tools[n] for n in names if n in self._tools]

    def parse_tool_result(self, name: str, content: Any) -> dict:
        if not content:
            return {}
        try:
            parsed = orjson.loads(content) if isinstance(content, (str, bytes)) else content
        except Exception:
            return {}
        if not isinstance(parsed, dict) or parsed.get("error"):
            return {}
        if name == "query_course_by_id":
            return {"courseInfo": parsed}
        if name == "pre_place_order":
            return {"prePlaceOrder": parsed}
        return {}

    def merge_tool_results(self, tool_messages: Iterable[Any]) -> dict:
        """Accumulate ALL ToolMessages in a turn without overwriting earlier calls."""
        merged: dict[str, Any] = {}
        courses: list[dict] = []
        for tm in tool_messages:
            if getattr(tm, "status", "success") != "success":
                continue
            part = self.parse_tool_result(getattr(tm, "name", "") or "", getattr(tm, "content", ""))
            if "courseInfo" in part:
                merged["courseInfo"] = part["courseInfo"]
                courses.append(part["courseInfo"])
            if "prePlaceOrder" in part:
                merged["prePlaceOrder"] = part["prePlaceOrder"]
        if courses:
            merged["courses"] = courses
        return merged


mcp_service = MCPService()

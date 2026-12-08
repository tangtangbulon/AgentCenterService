import json
import httpx
import pytest

from ac_core.context import request_id_ctx, user_token_ctx
from ac_core.http_client import AsyncHttpClient
from ac_core.nacos_manager import NacosManager
from mcp_service.app import build_mcp_server, create_mcp_app, _default_deps


async def test_mcp_tool_schemas_have_no_params():
    deps = _default_deps()
    deps.nacos = NacosManager(enabled=False)
    mcp = build_mcp_server(deps)
    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    assert names == {"query_course_by_id", "pre_place_order", "query_recommend_data"}
    for t in tools:
        props = t.inputSchema.get("properties", {})
        assert "params" not in props, f"tool {t.name} leaked params in schema: {props}"


async def test_mcp_tools_propagate_headers_validate_inputs_and_shape_errors():
    seen_headers = []

    def handler(req: httpx.Request):
        seen_headers.append((str(req.url), dict(req.headers)))
        if "/cs/courses/baseInfo/101" in str(req.url):
            return httpx.Response(200, json={"code": 200, "data": {"id": 101, "name": "Java", "price": 19900}})
        if "/cs/courses/baseInfo/401" in str(req.url):
            return httpx.Response(401, json={"msg": "unauth"})
        if "/ts/orders/prePlaceOrder" in str(req.url):
            return httpx.Response(503)
        if "/query" in str(req.url):
            return httpx.Response(200, json={"data": [{"content": "course doc"}]})
        return httpx.Response(404)

    cli = AsyncHttpClient(internal_token="itok", retries=0, transport=httpx.MockTransport(handler))
    deps = _default_deps()
    deps.http_client = cli
    deps.nacos = NacosManager(enabled=False)
    mcp = build_mcp_server(deps)

    t_rid = request_id_ctx.set("rid-mcp-1")
    t_ut = user_token_ctx.set("Bearer user-jwt")
    try:
        # Valid course query
        _, res = await mcp.call_tool("query_course_by_id", {"course_id": 101})
        raw = res["result"] if isinstance(res, dict) and "result" in res else res
        if isinstance(raw, list):
            raw = raw[0].text
        data = json.loads(raw)
        assert data["id"] == 101 and data["price"] == 199.0

        # Invalid / path-traversal course_id rejected
        for bad in (-1, 0):
            _, r_bad = await mcp.call_tool("query_course_by_id", {"course_id": bad})
            bad_txt = r_bad["result"] if isinstance(r_bad, dict) and "result" in r_bad else r_bad
            assert json.loads(bad_txt)["code"] == 400

        # 401 structured error
        _, r_401 = await mcp.call_tool("query_course_by_id", {"course_id": 401})
        t401 = r_401["result"] if isinstance(r_401, dict) and "result" in r_401 else r_401
        assert json.loads(t401) == {"error": True, "code": 401, "message": "unauthorized"}

        # 503 structured error
        _, r_503 = await mcp.call_tool("pre_place_order", {"course_ids": [101]})
        t503 = r_503["result"] if isinstance(r_503, dict) and "result" in r_503 else r_503
        assert json.loads(t503)["code"] == 503

        # RAG query
        _, r_rag = await mcp.call_tool("query_recommend_data", {"query_text": "java", "subject": "ai"})
        trag = r_rag["result"] if isinstance(r_rag, dict) and "result" in r_rag else r_rag
        assert json.loads(trag) == [{"content": "course doc"}]
    finally:
        request_id_ctx.reset(t_rid)
        user_token_ctx.reset(t_ut)
        await cli.aclose()

    assert len(seen_headers) >= 4
    for _, hdrs in seen_headers:
        assert hdrs["x-request-id"] == "rid-mcp-1"
        assert hdrs["x-user-token"] == "Bearer user-jwt"
        assert hdrs["x-internal-token"] == "itok"


async def test_mcp_asgi_auth_and_health():
    app = create_mcp_app(nacos=NacosManager(enabled=False), internal_token="mcp-sec")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mcp") as c:
        assert (await c.get("/healthz")).status_code == 200
        assert (await c.get("/readyz")).status_code == 200
        assert (await c.post("/mcp")).status_code == 401
        assert (await c.post("/mcp", headers={"X-Internal-Token": "wrong"})).status_code == 401

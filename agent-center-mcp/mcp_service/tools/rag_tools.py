import orjson
from mcp.server.fastmcp import FastMCP

from ..app import MCPDeps, err_json, resolve_base_url


def register(mcp: FastMCP, deps: MCPDeps) -> None:
    @mcp.tool()
    async def query_recommend_data(query_text: str, subject: str = "tj") -> str:
        """根据用户需求从知识库检索相关课程推荐数据。

        Args:
            query_text: 用户查询描述
            subject: 学科过滤标识，默认 tj
        """
        if not isinstance(query_text, str) or not query_text.strip():
            return err_json(400, "query_text must not be empty")

        fallback = str(deps.config.get("downstream.edu-rag-url", "http://127.0.0.1:18077"))
        base_url = await resolve_base_url(deps, "edu-rag-server", fallback)
        url = f"{base_url}/query"
        body = {
            "query_text": query_text.strip(),
            "m": int(deps.config.get("rag.m", 2)),
            "k": int(deps.config.get("rag.k", 5)),
            "source_filter": subject or "tj",
        }

        try:
            resp = await deps.http_client.post(url, json=body)
        except Exception as e:
            deps.logger.warning("query_recommend_data upstream error url=%s err=%s", url, e)
            return err_json(503, "edu-rag service unavailable")

        if resp.status_code == 401:
            return err_json(401, "unauthorized")
        if resp.status_code >= 400:
            return err_json(resp.status_code, f"rag service error {resp.status_code}")

        payload = resp.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        if data is None:
            return err_json(404, "no recommendation data")
        return orjson.dumps(data).decode("utf-8")

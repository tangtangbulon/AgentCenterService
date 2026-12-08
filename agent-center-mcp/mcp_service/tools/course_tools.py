import orjson
from mcp.server.fastmcp import FastMCP

from ..app import MCPDeps, err_json, resolve_base_url
from ..models.CourseInfo import CourseInfo


def register(mcp: FastMCP, deps: MCPDeps) -> None:
    @mcp.tool()
    async def query_course_by_id(course_id: int) -> str:
        """根据课程 ID 查询课程数据。

        Args:
            course_id: 正整数课程 ID
        """
        if isinstance(course_id, bool) or not isinstance(course_id, int) or course_id <= 0:
            return err_json(400, "course_id must be a positive integer")

        fallback = str(deps.config.get("downstream.tj-gateway-url", "http://127.0.0.1:10010"))
        base_url = await resolve_base_url(deps, "gateway-service", fallback)
        url = f"{base_url}/cs/courses/baseInfo/{course_id}"

        try:
            resp = await deps.http_client.get(url)
        except Exception as e:
            deps.logger.warning("query_course_by_id upstream error url=%s err=%s", url, e)
            return err_json(503, "gateway service unavailable")

        if resp.status_code == 401:
            return err_json(401, "unauthorized")
        if resp.status_code == 404:
            return err_json(404, "course not found")
        if resp.status_code >= 400:
            return err_json(resp.status_code, f"upstream error {resp.status_code}")

        payload = resp.json()
        if not isinstance(payload, dict) or ("code" in payload and payload.get("code") != 200):
            return err_json(502, "invalid business response")
        data = payload.get("data")
        if not isinstance(data, dict) or data.get("id") is None:
            return err_json(404, "course not found")

        course_info = CourseInfo.of(data)
        return orjson.dumps(course_info).decode("utf-8")

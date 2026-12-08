import orjson
from mcp.server.fastmcp import FastMCP

from ..app import MCPDeps, err_json, resolve_base_url
from ..models.PrePlaceOrder import PrePlaceOrder


def register(mcp: FastMCP, deps: MCPDeps) -> None:
    @mcp.tool()
    async def pre_place_order(course_ids: list[int]) -> str:
        """课程购买预下单工具函数。

        Args:
            course_ids: 非空正整数课程 ID 列表
        """
        if not isinstance(course_ids, list) or not course_ids:
            return err_json(400, "course_ids must be a non-empty list of positive integers")
        for cid in course_ids:
            if isinstance(cid, bool) or not isinstance(cid, int) or cid <= 0:
                return err_json(400, "each course_id must be a positive integer")

        fallback = str(deps.config.get("downstream.tj-gateway-url", "http://127.0.0.1:10010"))
        base_url = await resolve_base_url(deps, "gateway-service", fallback)
        url = f"{base_url}/ts/orders/prePlaceOrder"

        try:
            resp = await deps.http_client.get(url, params={"courseIds": ",".join(str(c) for c in course_ids)})
        except Exception as e:
            deps.logger.warning("pre_place_order upstream error url=%s err=%s", url, e)
            return err_json(503, "gateway service unavailable")

        if resp.status_code == 401:
            return err_json(401, "unauthorized: please login first")
        if resp.status_code >= 400:
            return err_json(resp.status_code, f"upstream error {resp.status_code}")

        payload = resp.json()
        if not isinstance(payload, dict) or ("code" in payload and payload.get("code") != 200):
            return err_json(400, str(payload.get("msg", "pre-place order failed")) if isinstance(payload, dict) else "invalid response")
        data = payload.get("data")
        if not isinstance(data, dict) or not data.get("orderId"):
            return err_json(404, "order preview data missing")

        order = PrePlaceOrder.of(data)
        return orjson.dumps(order).decode("utf-8")

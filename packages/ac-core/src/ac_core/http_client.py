import asyncio
import os

import httpx

from .context import get_request_id, get_user_id, get_user_token

_RETRY_STATUS = {502, 503, 504}


class AsyncHttpClient:
    """Lifecycle-managed pooled httpx client with header propagation and retry."""

    def __init__(self, timeout: float = 20.0, retries: int = 2,
                 internal_token: str | None = None,
                 transport: httpx.AsyncBaseTransport | None = None):
        self._timeout = timeout
        self._retries = retries
        self._internal_token = internal_token or os.environ.get("AC_INTERNAL_TOKEN", "")
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout, connect=5.0),
                limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
                transport=self._transport,
            )
        return self._client

    def propagation_headers(self, extra: dict | None = None) -> dict[str, str]:
        h = {"X-Request-Id": get_request_id()}
        if self._internal_token:
            h["X-Internal-Token"] = self._internal_token
        if get_user_id():
            h["X-User-Id"] = get_user_id()
        if get_user_token():
            h["X-User-Token"] = get_user_token()
            h["Authorization"] = get_user_token()
        h.update(extra or {})
        return h

    async def request(self, method: str, url: str, *, headers: dict | None = None, **kw) -> httpx.Response:
        hdrs = self.propagation_headers(headers)
        last: Exception | None = None
        for attempt in range(self._retries + 1):
            try:
                resp = await self.client.request(method, url, headers=hdrs, **kw)
                if resp.status_code in _RETRY_STATUS and attempt < self._retries:
                    await asyncio.sleep(0.2 * (2 ** attempt))
                    continue
                return resp
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                last = e
                if attempt < self._retries:
                    await asyncio.sleep(0.2 * (2 ** attempt))
        assert last is not None
        raise last

    async def get(self, url: str, **kw):
        return await self.request("GET", url, **kw)

    async def post(self, url: str, **kw):
        return await self.request("POST", url, **kw)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

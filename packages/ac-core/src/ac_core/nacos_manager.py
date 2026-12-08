import asyncio
import logging
import os
import random
import time
from typing import Any

log = logging.getLogger("ac_core.nacos")


def pick_healthy(hosts: list[dict]) -> dict | None:
    """Filter unhealthy/disabled instances and choose one by weight."""
    ok = [h for h in hosts if h.get("healthy", True) and h.get("enabled", True)]
    if not ok:
        return None
    weights = [max(float(h.get("weight", 1.0) or 0.0), 0.0) for h in ok]
    if sum(weights) <= 0:
        return random.choice(ok)
    return random.choices(ok, weights=weights, k=1)[0]


class NacosManager:
    """Async-safe wrapper around nacos-sdk-python. Disabled when NACOS_ENABLED=false."""

    def __init__(self, server_addr: str | None = None, namespace: str = "public",
                 username: str | None = None, password: str | None = None,
                 group: str = "DEFAULT_GROUP", enabled: bool | None = None,
                 cache_ttl: float = 5.0, client: Any = None):
        if enabled is None:
            enabled = os.environ.get("NACOS_ENABLED", "true").lower() != "false"
        self.enabled = enabled
        self.group = group
        self._ttl = cache_ttl
        self._cache: dict[tuple, tuple[float, list]] = {}
        self._client = client
        if self.enabled and client is None and server_addr:
            try:
                from nacos import NacosClient  # lazy optional import
                addr = server_addr if "://" in server_addr else "http://" + server_addr
                self._client = NacosClient(addr, namespace=namespace, username=username,
                                           password=password, no_snapshot=False)
            except ImportError:
                log.warning("nacos-sdk-python not installed; disabling Nacos")
                self.enabled = False
        if self._client is None:
            self.enabled = False

    async def register(self, service_name: str, ip: str, port: int, **kw) -> None:
        if not self.enabled:
            return
        await asyncio.to_thread(self._client.add_naming_instance, service_name, ip, port,
                                group_name=self.group, **kw)

    async def deregister(self, service_name: str, ip: str, port: int) -> None:
        if not self.enabled:
            return
        try:
            await asyncio.to_thread(self._client.remove_naming_instance, service_name, ip, port,
                                    group_name=self.group)
        except Exception:
            log.exception("nacos deregister failed")

    async def select_healthy_instance(self, service_name: str) -> dict | None:
        if not self.enabled:
            return None
        key = (service_name, self.group)
        now = time.monotonic()
        hit = self._cache.get(key)
        if hit and now - hit[0] < self._ttl:
            hosts = hit[1]
        else:
            try:
                resp = await asyncio.to_thread(self._client.list_naming_instance, service_name,
                                               group_name=self.group, healthy_only=True)
                hosts = resp.get("hosts", []) if isinstance(resp, dict) else []
                self._cache[key] = (now, hosts)
            except Exception:
                log.exception("nacos discovery failed")
                hosts = hit[1] if hit else []
        return pick_healthy(hosts)

    async def get_config(self, data_id: str) -> str | None:
        if not self.enabled:
            return None
        return await asyncio.to_thread(self._client.get_config, data_id, self.group, 5)


class PromptWatcher:
    """Polls Nacos for prompts; never overwrites a cached prompt with empty/None."""

    def __init__(self, manager: NacosManager, data_ids: list[str], interval: float = 60.0):
        self._m = manager
        self._ids = data_ids
        self._interval = interval
        self._prompts: dict[str, str] = {}
        self._task: asyncio.Task | None = None

    def get(self, data_id: str, default: str = "") -> str:
        return self._prompts.get(data_id, default)

    async def refresh(self) -> None:
        for did in self._ids:
            try:
                val = await self._m.get_config(did)
            except Exception:
                log.exception("prompt fetch failed: %s", did)
                continue
            if val:
                self._prompts[did] = val

    async def start(self) -> None:
        await self.refresh()
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            await self.refresh()

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

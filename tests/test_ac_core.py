import asyncio
import json
import time

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from ac_core.config import ConfigManager, interpolate
from ac_core.context import get_request_id, get_user_token
from ac_core.health import create_health_router
from ac_core.http_client import AsyncHttpClient
from ac_core.nacos_manager import NacosManager, PromptWatcher, pick_healthy
from ac_core.security import InternalAuthMiddleware, JWTService, TraceMiddleware
from ac_core.snowflake import Snowflake


def _keys():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return (k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()),
            k.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo))


def test_interpolate(monkeypatch):
    monkeypatch.setenv("FOO", "bar")
    monkeypatch.delenv("NOPE", raising=False)
    assert interpolate("mysql://u:${FOO}@${NOPE:-h}:1") == "mysql://u:bar@h:1"
    cfg = ConfigManager({"a": {"b": interpolate("${FOO}")}})
    assert cfg.get("a.b") == "bar" and cfg.get("a.x", 5) == 5
    with pytest.raises(RuntimeError):
        cfg.require_keys("a.b", "z")


def test_jwt_roundtrip_and_expiry():
    priv, pub = _keys()
    svc = JWTService(priv, pub)
    tok = svc.issue({"app_id": 1}, 60)
    assert svc.verify(tok)["app_id"] == 1
    assert svc.verify("Bearer " + tok)["app_id"] == 1
    assert svc.verify(svc.issue({"a": 1}, -10)) is None
    assert svc.verify("garbage") is None
    other = JWTService(*[None, _keys()[1]])
    assert other.verify(tok) is None


def _app():
    app = FastAPI()
    app.include_router(create_health_router("t"))

    @app.get("/who")
    async def who():
        return {"rid": get_request_id(), "tok": get_user_token()}

    @app.get("/sse")
    async def sse():
        async def gen():
            yield "data: x\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream")

    return TraceMiddleware(InternalAuthMiddleware(app, "secret"))


async def test_middlewares():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_app()), base_url="http://t") as c:
        assert (await c.get("/healthz")).status_code == 200
        assert (await c.get("/who")).status_code == 401
        assert (await c.get("/who", headers={"X-Internal-Token": "bad"})).status_code == 401
        r = await c.get("/who", headers={"X-Internal-Token": "secret", "X-Request-Id": "r1",
                                         "X-User-Token": "ut"})
        assert r.json() == {"rid": "r1", "tok": "ut"} and r.headers["x-request-id"] == "r1"
        r = await c.get("/sse", headers={"X-Internal-Token": "secret"})
        assert r.headers["x-accel-buffering"] == "no"


async def test_http_client_propagates_and_retries():
    calls = []

    def handler(req: httpx.Request):
        calls.append(req)
        return httpx.Response(503 if len(calls) == 1 else 200, json={"ok": True})

    cli = AsyncHttpClient(internal_token="it", retries=2, transport=httpx.MockTransport(handler))
    from ac_core.context import request_id_ctx, user_token_ctx
    request_id_ctx.set("rid9")
    user_token_ctx.set("tk")
    r = await cli.get("http://x/y")
    assert r.status_code == 200 and len(calls) == 2
    h = calls[-1].headers
    assert h["x-request-id"] == "rid9" and h["x-internal-token"] == "it" and h["x-user-token"] == "tk"
    await cli.aclose()


def test_snowflake_unique():
    s = Snowflake(1)
    ids = {s.next_id() for _ in range(5000)}
    assert len(ids) == 5000


def test_pick_healthy():
    hosts = [{"ip": "a", "healthy": False}, {"ip": "b", "enabled": False}, {"ip": "c", "weight": 1}]
    assert pick_healthy(hosts)["ip"] == "c"
    assert pick_healthy([{"ip": "a", "healthy": False}]) is None


class FakeNacos:
    def __init__(self):
        self.cfg = {"p": "v1"}
        self.removed = None
        self.listed = 0

    def get_config(self, data_id, group, timeout):
        return self.cfg.get(data_id)

    def remove_naming_instance(self, name, ip, port, group_name=None):
        self.removed = (name, ip, port, group_name)

    def list_naming_instance(self, name, group_name=None, healthy_only=False):
        self.listed += 1
        return {"hosts": [{"ip": "h", "port": 1, "healthy": True}]}


async def test_nacos_manager_and_prompt_guard():
    fake = FakeNacos()
    m = NacosManager(client=fake, group="G", enabled=True)
    w = PromptWatcher(m, ["p"], interval=999)
    await w.refresh()
    assert w.get("p") == "v1"
    fake.cfg["p"] = None
    await w.refresh()
    assert w.get("p") == "v1"  # never overwritten by empty
    await m.deregister("svc", "1.1.1.1", 80)
    assert fake.removed == ("svc", "1.1.1.1", 80, "G")
    await m.select_healthy_instance("svc")
    await m.select_healthy_instance("svc")
    assert fake.listed == 1  # cached

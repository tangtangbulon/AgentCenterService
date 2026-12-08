import json
from typing import Any, Iterator

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

from ac_core.nacos_manager import NacosManager
from ac_core.security import JWTService
from agent.cancellation import CancellationManager
from agent.memory_utils import heal_dangling_tool_calls
from agent.tianji.TextAgent import TextAgent
from config.runtime import Base, RuntimeContainer, create_db_engine
from dao.AppDAO import hash_secret
from dao.ChatSessionDAO import ChatSessionDAO
from dao.pojo.Appinfo import AppInfo
from web.WebApp import create_app


class FakeRedis:
    def __init__(self):
        self.exists_calls = 0
        self.published = []

    async def exists(self, *_):
        self.exists_calls += 1
        return 0

    async def publish(self, ch, msg):
        self.published.append((ch, msg))

    async def aclose(self):
        pass


class FakeStreamModel(BaseChatModel):
    reply: str = "Hello async world"

    @property
    def _llm_type(self) -> str:
        return "fake-stream"

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.reply))])

    async def _agenerate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.reply))])

    async def _astream(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs):
        for tok in self.reply.split(" "):
            yield ChatGenerationChunk(message=AIMessageChunk(content=tok + " "))


def _rsa_pair():
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    pub = k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return priv, pub


async def _setup_app():
    priv, pub = _rsa_pair()
    engine = create_db_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    fake_redis = FakeRedis()
    rt = RuntimeContainer(
        db_engine=engine,
        redis_client=fake_redis,
        jwt_service=JWTService(priv, pub),
        nacos=NacosManager(enabled=False),
        checkpointer=InMemorySaver(),
    )
    async with rt.session_maker() as s:
        s.add(AppInfo(id=1, app_key="k1", app_secret=hash_secret("sec1"), name="test"))
        await s.commit()

    sdao = ChatSessionDAO(rt.session_maker)
    cancel = CancellationManager(fake_redis)
    text_agent = TextAgent(sdao, cancel, model=FakeStreamModel(reply="chunk1 chunk2"))
    app = create_app(
        runtime=rt,
        agents={1002: text_agent},
        gateway_secret="gw-secret",
        enable_docs=False,
        app_env="prod",
    )
    return app, rt, fake_redis


async def test_auth_idor_and_text_agent_streaming():
    app, rt, fake_redis = await _setup_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://ac") as c:
            assert (await c.get("/healthz")).status_code == 200
            assert (await c.get("/docs")).status_code in (401, 404)
            assert (await c.post("/session?n=1&agent_id=1002&user_id=1")).status_code == 401

            # Obtain RSA-2048 App JWT
            r_tok = await c.post("/auth/token", json={"app_key": "k1", "app_secret": "sec1"})
            assert r_tok.status_code == 200
            jwt_tok = r_tok.json()["token"]

            # Missing X-Gateway-Secret -> 401
            assert (await c.post("/session?n=1&agent_id=1002&user_id=1", headers={"token": jwt_tok})).status_code == 401

            h_user1 = {"X-Gateway-Secret": "gw-secret", "token": jwt_tok, "X-User-Id": "1", "X-User-Token": "u1-jwt"}
            h_user2 = {"X-Gateway-Secret": "gw-secret", "token": jwt_tok, "X-User-Id": "2", "X-User-Token": "u2-jwt"}

            # Mismatched query user_id -> 403
            assert (await c.post("/session?n=1&agent_id=1002&user_id=2", headers=h_user1)).status_code == 403

            # Create session as User 1
            r_sess = await c.post("/session?n=1&agent_id=1002&user_id=1", headers=h_user1)
            assert r_sess.status_code == 200
            sid = r_sess.json()["sessionId"]

            # User 2 cannot chat, stop, read, rename, or delete User 1's session
            assert (await c.post("/chat", json={"question": "hi", "sessionId": sid, "agentId": 1002}, headers=h_user2)).status_code == 403
            assert (await c.post(f"/chat/stop?session_id={sid}&agent_id=1002", headers=h_user2)).status_code == 403
            assert (await c.get(f"/session/1002/1/{sid}", headers=h_user2)).status_code == 403
            assert (await c.put(f"/session/history?session_id={sid}&agent_id=1002&user_id=1&title=x", headers=h_user2)).status_code == 403
            assert (await c.delete(f"/session/history?session_id={sid}&agent_id=1002&user_id=1", headers=h_user2)).status_code == 403

            # User 1 streams TextAgent (1002)
            r_chat = await c.post("/chat", json={"question": "什么是微服务", "sessionId": sid, "agentId": 1002}, headers=h_user1)
            assert r_chat.status_code == 200
            assert "chunk1" in r_chat.text and "1002" in r_chat.text
            assert fake_redis.exists_calls == 0  # O(1) in-memory stop, zero per-token redis calls

            # TextAgent (1002) persisted title so it appears in history!
            r_hist = await c.get("/session/history?agent_id=1002&user_id=1", headers=h_user1)
            assert r_hist.status_code == 200
            assert r_hist.json()["当天"][0]["sessionId"] == sid
    finally:
        await rt.close()


async def test_dangling_tool_calls_self_healing_and_cancellation():
    saver = InMemorySaver()
    builder = StateGraph(MessagesState)

    async def node(state: MessagesState):
        return {"messages": [AIMessage(content="ok")]}

    builder.add_node("n", node)
    builder.add_edge(START, "n")
    builder.add_edge("n", END)
    graph = builder.compile(checkpointer=saver)

    cfg = {"configurable": {"thread_id": "1001:1:s-broken"}}
    # Simulate crashed mid-tool checkpoint: AIMessage(tool_calls) with NO ToolMessage
    await graph.aupdate_state(
        cfg,
        {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "tc_1", "name": "query_course_by_id", "args": {"course_id": 10}}],
                )
            ]
        },
    )
    healed = await heal_dangling_tool_calls(graph, cfg)
    assert healed == 1
    snap = await graph.aget_state(cfg)
    assert isinstance(snap.values["messages"][-1], ToolMessage)
    assert snap.values["messages"][-1].tool_call_id == "tc_1"

    # CancellationManager O(1) stop test
    cm = CancellationManager(FakeRedis())
    cm.register(1001, "s1")
    assert cm.is_stopped(1001, "s1") is False
    await cm.stop(1001, "s1")
    assert cm.is_stopped(1001, "s1") is True
    cm.clear(1001, "s1")
    assert cm.is_stopped(1001, "s1") is False

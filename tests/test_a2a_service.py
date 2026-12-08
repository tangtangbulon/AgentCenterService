import json
import httpx
import pytest
from a2a.server.agent_execution import RequestContext
from a2a.server.context import ServerCallContext
from a2a.server.events import EventQueue
from a2a.types import (
    Message,
    Part,
    Role,
    Task,
    TaskArtifactUpdateEvent,
    TaskState,
    TaskStatus,
    TaskStatusUpdateEvent,
)
from google.protobuf.json_format import MessageToDict

from a2a_service.app import ALL_SLUGS, create_a2a_app
from a2a_service.executor import MyExecutor
from a2a_service.task_store import BoundedTaskStore
from ac_core.nacos_manager import NacosManager


class FakeAgent:
    def __init__(self, events):
        self._events = events

    async def execute(self, question: str, metadata: dict | None = None):
        for ev in self._events:
            yield ev


def _ctx(task_id: str = "t1", ctx_id: str = "c1") -> RequestContext:
    from a2a.types import SendMessageRequest

    msg = Message(
        message_id="m1",
        role=Role.ROLE_USER,
        parts=[Part(text="hello")],
        context_id=ctx_id,
        task_id=task_id,
    )
    return RequestContext(
        request=SendMessageRequest(message=msg),
        task_id=task_id,
        context_id=ctx_id,
        call_context=ServerCallContext(),
    )


class RecordingQueue:
    def __init__(self):
        self.events = []

    async def enqueue_event(self, ev):
        self.events.append(ev)


async def test_a2a_5_mounts_cards_and_auth():
    fakes = {s: FakeAgent([{"content": "ok", "done": True}]) for s in ALL_SLUGS}
    app = create_a2a_app(
        agents=fakes,
        nacos=NacosManager(enabled=False),
        internal_token="a2a-sec",
        public_base_url="http://a2a.prod:3600",
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://a2a") as c:
        assert (await c.get("/healthz")).status_code == 200
        for slug in ALL_SLUGS:
            r = await c.get(f"/{slug}/.well-known/agent-card.json")
            assert r.status_code == 200
            card = r.json()
            ifaces = card.get("supportedInterfaces") or card.get("supported_interfaces")
            assert ifaces[0]["url"] == f"http://a2a.prod:3600/{slug}/"
            assert (await c.post(f"/{slug}/", json={"jsonrpc": "2.0", "id": 1, "method": "tasks/get"})).status_code == 401


async def test_executor_success_tools_single_artifact_and_resilience():
    events = [
        {"content": "Part1 ", "tool": False, "done": False},
        {"content": "Part2", "tool": False, "done": False},
        {"content": json.dumps({"id": 10, "name": "Java", "price": 99.0}), "tool": True, "name": "query_course_by_id"},
        {"content": "null", "tool": True, "name": "query_course_by_id"},
        {"content": json.dumps({"error": True, "code": 503, "message": "down"}), "tool": True, "name": "pre_place_order"},
        {"content": json.dumps({"orderId": "ORD-1", "count": 1, "totalAmount": 99.0, "payAmount": 99.0}), "tool": True, "name": "pre_place_order"},
        {"content": "", "done": True},
    ]
    ex = MyExecutor(FakeAgent(events))
    q = RecordingQueue()
    await ex.execute(_ctx(), q)
    emitted = q.events

    artifacts = [e for e in emitted if isinstance(e, TaskArtifactUpdateEvent)]
    statuses = [e for e in emitted if isinstance(e, TaskStatusUpdateEvent)]

    assert len(artifacts) == 3  # 2 text chunks + final last_chunk marker
    aids = {a.artifact.artifact_id for a in artifacts}
    assert len(aids) == 1
    assert artifacts[0].append is False
    assert artifacts[1].append is True
    assert artifacts[2].last_chunk is True

    assert statuses[0].status.state == TaskState.TASK_STATE_WORKING
    assert statuses[-1].status.state == TaskState.TASK_STATE_COMPLETED
    meta = MessageToDict(statuses[-1].metadata)
    assert meta["tool_result"]["courseInfo"]["id"] == 10
    assert meta["tool_result"]["prePlaceOrder"]["orderId"] == "ORD-1"


async def test_executor_error_emits_failed_not_completed():
    ex = MyExecutor(FakeAgent([{"content": "处理请求时出错", "error": True, "done": True}]))
    q = RecordingQueue()
    await ex.execute(_ctx(), q)
    emitted = q.events
    statuses = [e for e in emitted if isinstance(e, TaskStatusUpdateEvent)]
    assert statuses[-1].status.state == TaskState.TASK_STATE_FAILED
    artifacts = [e for e in emitted if isinstance(e, TaskArtifactUpdateEvent)]
    assert any("处理请求时出错" in p.text for a in artifacts for p in a.artifact.parts)


async def test_executor_cancel_and_bounded_task_store():
    ex = MyExecutor(FakeAgent([]))
    q = RecordingQueue()
    await ex.cancel(_ctx("tc1", "cc1"), q)
    emitted = q.events
    assert emitted[-1].status.state == TaskState.TASK_STATE_CANCELED

    store = BoundedTaskStore(max_tasks=2, ttl_seconds=60.0)
    sc = ServerCallContext()
    for tid in ("t1", "t2", "t3"):
        await store.save(Task(id=tid, context_id="c", status=TaskStatus(state=TaskState.TASK_STATE_COMPLETED)), sc)
    assert await store.get("t1", sc) is None
    assert await store.get("t2", sc) is not None
    assert await store.get("t3", sc) is not None

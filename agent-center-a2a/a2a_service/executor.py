import asyncio
import dataclasses
import logging
import uuid
from typing import Any

import orjson
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.types import (
    Artifact,
    Part,
    TaskArtifactUpdateEvent,
    TaskState,
    TaskStatus,
    TaskStatusUpdateEvent,
)
from google.protobuf.json_format import MessageToDict, ParseDict
from google.protobuf.struct_pb2 import Struct

from .course_info import CourseInfo
from .pre_place_order import PrePlaceOrder

log = logging.getLogger("a2a_service.executor")


def _extract_metadata(message: Any) -> dict[str, Any]:
    if message is None or not hasattr(message, "metadata"):
        return {}
    meta = message.metadata
    if isinstance(meta, dict):
        return meta
    try:
        if meta is not None and len(meta.fields) > 0:
            return MessageToDict(meta)
    except Exception:
        pass
    return {}


def _extract_question(message: Any) -> str:
    if message is None or not getattr(message, "parts", None):
        return ""
    texts = []
    for p in message.parts:
        txt = getattr(p, "text", None)
        if txt:
            texts.append(txt)
        elif hasattr(p, "root") and getattr(p.root, "text", None):
            texts.append(p.root.text)
    return "\n".join(texts)


def _to_struct(data: dict[str, Any]) -> Struct:
    s = Struct()
    if data:
        ParseDict(data, s)
    return s


class MyExecutor(AgentExecutor):
    """Production A2A executor with single-artifact streaming, error state handling, and cancel support."""

    def __init__(self, agent: Any):
        self.agent = agent
        self._cancel_events: dict[str, asyncio.Event] = {}

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        if not context.message:
            raise ValueError("No messages in context")

        task_id = context.task_id or uuid.uuid4().hex
        context_id = context.context_id or uuid.uuid4().hex
        cancel_ev = asyncio.Event()
        self._cancel_events[task_id] = cancel_ev

        meta_in = _extract_metadata(context.message)
        question = _extract_question(context.message)
        request_id = str(meta_in.get("request_id", ""))

        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                task_id=task_id,
                context_id=context_id,
                status=TaskStatus(state=TaskState.TASK_STATE_WORKING),
            )
        )

        artifact_id = f"art-{uuid.uuid4().hex}"
        has_emitted_chunk = False
        had_error = False
        tool_result: dict[str, Any] = {}

        try:
            async for event in self.agent.execute(question, meta_in):
                if cancel_ev.is_set():
                    await event_queue.enqueue_event(
                        TaskStatusUpdateEvent(
                            task_id=task_id,
                            context_id=context_id,
                            status=TaskStatus(state=TaskState.TASK_STATE_CANCELED),
                            metadata=_to_struct({"request_id": request_id}),
                        )
                    )
                    return

                content = event.get("content", "")
                if event.get("error"):
                    had_error = True
                    if content:
                        await event_queue.enqueue_event(
                            TaskArtifactUpdateEvent(
                                task_id=task_id,
                                context_id=context_id,
                                artifact=Artifact(
                                    artifact_id=artifact_id,
                                    name="current_result",
                                    parts=[Part(text=str(content))],
                                ),
                                append=has_emitted_chunk,
                                last_chunk=True,
                            )
                        )
                        has_emitted_chunk = True
                    break

                if not event.get("tool", False):
                    if content:
                        await event_queue.enqueue_event(
                            TaskArtifactUpdateEvent(
                                task_id=task_id,
                                context_id=context_id,
                                artifact=Artifact(
                                    artifact_id=artifact_id,
                                    name="current_result",
                                    parts=[Part(text=str(content))],
                                ),
                                append=has_emitted_chunk,
                                last_chunk=False,
                            )
                        )
                        has_emitted_chunk = True
                else:
                    self._capture_tool_result(event, tool_result)

                if event.get("done", False):
                    break

            if has_emitted_chunk and not had_error:
                await event_queue.enqueue_event(
                    TaskArtifactUpdateEvent(
                        task_id=task_id,
                        context_id=context_id,
                        artifact=Artifact(artifact_id=artifact_id, name="current_result", parts=[]),
                        append=True,
                        last_chunk=True,
                    )
                )

            out_meta: dict[str, Any] = {"request_id": request_id}
            if tool_result:
                out_meta["tool_result"] = tool_result

            final_state = TaskState.TASK_STATE_FAILED if had_error else TaskState.TASK_STATE_COMPLETED
            await event_queue.enqueue_event(
                TaskStatusUpdateEvent(
                    task_id=task_id,
                    context_id=context_id,
                    status=TaskStatus(state=final_state),
                    metadata=_to_struct(out_meta),
                )
            )
        except Exception as e:
            log.exception("Executor failed for task_id=%s", task_id)
            await event_queue.enqueue_event(
                TaskArtifactUpdateEvent(
                    task_id=task_id,
                    context_id=context_id,
                    artifact=Artifact(
                        artifact_id=artifact_id,
                        name="current_result",
                        parts=[Part(text=f"执行异常：{type(e).__name__}")],
                    ),
                    append=has_emitted_chunk,
                    last_chunk=True,
                )
            )
            await event_queue.enqueue_event(
                TaskStatusUpdateEvent(
                    task_id=task_id,
                    context_id=context_id,
                    status=TaskStatus(state=TaskState.TASK_STATE_FAILED),
                    metadata=_to_struct({"request_id": request_id}),
                )
            )
        finally:
            self._cancel_events.pop(task_id, None)

    def _capture_tool_result(self, event: dict[str, Any], tool_result: dict[str, Any]) -> None:
        raw = event.get("content", "")
        if not raw or event.get("status") == "error":
            return
        try:
            parsed = orjson.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            return
        if not isinstance(parsed, dict) or parsed.get("error"):
            return

        name = event.get("name", "")
        try:
            if name == "query_course_by_id":
                info = CourseInfo(**parsed)
                info_dict = dataclasses.asdict(info)
                tool_result["courseInfo"] = info_dict
                tool_result.setdefault("courses", []).append(info_dict)
            elif name == "pre_place_order":
                order = PrePlaceOrder(**parsed)
                tool_result["prePlaceOrder"] = dataclasses.asdict(order)
        except Exception as e:
            log.warning("Failed to deserialize tool result for %s: %s", name, e)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        task_id = context.task_id or ""
        context_id = context.context_id or ""
        ev = self._cancel_events.get(task_id)
        if ev is not None:
            ev.set()
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                task_id=task_id,
                context_id=context_id,
                status=TaskStatus(state=TaskState.TASK_STATE_CANCELED),
            )
        )

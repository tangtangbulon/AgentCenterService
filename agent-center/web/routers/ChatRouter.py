from typing import AsyncIterable

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ac_core.context import get_user_id, get_user_token
from agent.BaseAgent import make_sse_event, with_sse_heartbeat
from config import logger

chat_router = APIRouter()


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    sessionId: str = Field(..., min_length=1, max_length=64)
    userToken: str = ""  # kept optional for backward compat; header X-User-Token is preferred
    agentId: int = 1001


async def error_stream(message: str) -> AsyncIterable[str]:
    yield make_sse_event(404, message)


def stream_sse(data: AsyncIterable[str]) -> StreamingResponse:
    return StreamingResponse(
        with_sse_heartbeat(data, interval=15.0),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _require_user_id() -> int:
    raw = get_user_id()
    if not raw:
        raise HTTPException(status_code=403, detail="Missing trusted user identity")
    try:
        return int(raw)
    except ValueError:
        raise HTTPException(status_code=403, detail="Invalid user identity")


@chat_router.post("")
async def chat(req: ChatRequest, request: Request):
    uid = _require_user_id()
    if not await request.app.state.session_dao.exists_session(req.sessionId, req.agentId, uid):
        raise HTTPException(status_code=403, detail="会话不存在或无权访问")

    logger.info("Chat request sessionId=%s agentId=%s userId=%s", req.sessionId, req.agentId, uid)
    agent = request.app.state.agents.get(req.agentId)
    if agent is None:
        return stream_sse(error_stream(f"Agent not found (agentId={req.agentId})"))

    user_token = get_user_token() or req.userToken
    return stream_sse(agent.execute(req.question, req.sessionId, uid, user_token))


@chat_router.post("/stop")
async def stop(session_id: str, agent_id: int, request: Request):
    uid = _require_user_id()
    if not await request.app.state.session_dao.exists_session(session_id, agent_id, uid):
        raise HTTPException(status_code=403, detail="会话不存在或无权操作")

    agent = request.app.state.agents.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail=f"Agent not found (agentId={agent_id})")

    await request.app.state.cancellation.stop(agent_id, session_id)
    return {"status": "ok"}

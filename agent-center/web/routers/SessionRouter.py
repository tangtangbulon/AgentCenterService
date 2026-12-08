from fastapi import APIRouter, HTTPException, Query, Request

from ac_core.context import get_user_id

session_router = APIRouter()


def _verified_user_id(expected_user_id: int | None = None) -> int:
    raw = get_user_id()
    if not raw:
        raise HTTPException(status_code=403, detail="Missing trusted user identity")
    try:
        uid = int(raw)
    except ValueError:
        raise HTTPException(status_code=403, detail="Invalid user identity")
    if expected_user_id is not None and uid != expected_user_id:
        raise HTTPException(status_code=403, detail="User identity mismatch")
    return uid


@session_router.post("")
async def create_session(
    request: Request,
    n: int = Query(..., ge=0, le=100),
    agent_id: int = Query(...),
    user_id: int = Query(...),
):
    uid = _verified_user_id(user_id)
    return await request.app.state.session_dao.create_session(n, agent_id, uid)


@session_router.get("/hot")
async def hot_examples(
    request: Request,
    n: int = Query(..., ge=0, le=100),
    agent_id: int = Query(...),
):
    return request.app.state.session_dao.hot_examples(n, agent_id)


@session_router.get("/{agent_id}/{user_id}/{session_id}")
async def session_detail(request: Request, agent_id: int, user_id: int, session_id: str):
    uid = _verified_user_id(user_id)
    agent = request.app.state.agents.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail=f"Agent not found (agentId={agent_id})")
    if not await request.app.state.session_dao.exists_session(session_id, agent_id, uid):
        raise HTTPException(status_code=403, detail="会话不存在或无权访问")
    return await agent.session_detail(uid, session_id)


@session_router.get("/history")
async def history_sessions(request: Request, agent_id: int, user_id: int):
    uid = _verified_user_id(user_id)
    return await request.app.state.session_dao.query_history_session(agent_id, uid)


@session_router.delete("/history")
async def delete_history_session(request: Request, session_id: str, agent_id: int, user_id: int):
    uid = _verified_user_id(user_id)
    agent = request.app.state.agents.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail=f"Agent not found (agentId={agent_id})")
    res = await request.app.state.session_dao.delete_history_session(session_id, agent_id, uid)
    await agent.delete_session(uid, session_id)
    return res


@session_router.put("/history")
async def update_history_session(request: Request, session_id: str, agent_id: int, user_id: int, title: str):
    uid = _verified_user_id(user_id)
    return await request.app.state.session_dao.update_history_session(session_id, agent_id, uid, title)

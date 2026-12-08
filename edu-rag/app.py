import asyncio
import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.websockets import WebSocketDisconnect

from ac_core.health import create_health_router
from base import config, logger
from base.model_registry import model_registry

GREETING_PATTERNS = [
    {"pattern": r"^(你好|您好|hi|hello)", "response": "你好！我是黑马程序员，专注于为学生答疑解惑，很高兴为你服务！"},
    {"pattern": r"^(你是谁|您是谁|你叫什么|你的名字|who are you)", "response": "我是黑马程序员，你的智能学习助手，致力于提供 IT 教育相关的解答！"},
    {"pattern": r"^(在吗|在不在|有人吗)", "response": "我在！我是黑马程序员，随时为你解答问题！"},
    {"pattern": r"^(干嘛呢|你在干嘛|做什么)", "response": "我正在待命，随时为你解答 IT 学习相关的问题！有什么我可以帮你的？"},
]


class QueryRequest(BaseModel):
    query: str
    source_filter: Optional[str] = None
    session_id: Optional[str] = None


def check_greeting(query: str) -> Optional[str]:
    for item in GREETING_PATTERNS:
        if re.match(item["pattern"], (query or "").strip(), re.IGNORECASE):
            return item["response"]
    return None


def create_web_app(qa_system=None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.qa_system is None:
            from new_main import IntegratedQASystem
            app.state.qa_system = IntegratedQASystem()
        try:
            yield
        finally:
            model_registry.shutdown()

    app = FastAPI(title="EduRAG Web API", lifespan=lifespan)
    app.state.qa_system = qa_system

    origins = [
        o.strip()
        for o in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:8000").split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(create_health_router("edu-rag-web"))

    @app.get("/api/sources")
    async def get_sources():
        return {"sources": config.VALID_SOURCES}

    @app.get("/api/history/{session_id}")
    async def get_history(session_id: str):
        return {"history": await asyncio.to_thread(app.state.qa_system.get_session_history, session_id)}

    @app.delete("/api/history/{session_id}")
    async def clear_history(session_id: str):
        ok = await asyncio.to_thread(app.state.qa_system.clear_session_history, session_id)
        if not ok:
            raise HTTPException(status_code=500, detail="清除历史失败")
        return {"status": "cleared"}

    @app.post("/api/query")
    async def query(request: QueryRequest):
        start_time = time.time()
        session_id = request.session_id or str(uuid.uuid4())
        greeting = check_greeting(request.query)
        if greeting:
            return {"answer": greeting, "is_streaming": False, "session_id": session_id, "processing_time": time.time() - start_time}

        answer, need_rag = await model_registry.run_inference(app.state.qa_system.bm25_search.search, request.query, 0.85)
        if need_rag:
            return {"answer": "请使用WebSocket接口获取流式响应", "is_streaming": True, "session_id": session_id, "processing_time": time.time() - start_time}
        return {"answer": answer, "is_streaming": False, "session_id": session_id, "processing_time": time.time() - start_time}

    @app.websocket("/api/stream")
    async def websocket_endpoint(websocket: WebSocket):
        await websocket.accept()
        try:
            while True:
                data = await websocket.receive_text()
                req = json.loads(data)
                q = req.get("query", "")
                source_filter = req.get("source_filter")
                session_id = req.get("session_id") or str(uuid.uuid4())
                start_time = time.time()

                await websocket.send_json({"type": "start", "session_id": session_id})
                greeting = check_greeting(q)
                if greeting:
                    await websocket.send_json({"type": "token", "token": greeting, "session_id": session_id})
                    await websocket.send_json({"type": "end", "session_id": session_id, "is_complete": True, "processing_time": time.time() - start_time})
                    continue

                def _collect():
                    return list(app.state.qa_system.query(q, source_filter=source_filter, session_id=session_id, skip_bm25=True))

                tokens = await model_registry.run_inference(_collect)
                for token, is_complete in tokens:
                    if token:
                        await websocket.send_json({"type": "token", "token": token, "session_id": session_id})
                    if is_complete:
                        await websocket.send_json({"type": "end", "session_id": session_id, "is_complete": True, "processing_time": time.time() - start_time})
                        break
        except WebSocketDisconnect:
            logger.info("WebSocket disconnected")
        except Exception:
            logger.exception("WebSocket error")

    return app


if __name__ == "__main__":
    uvicorn.run(create_web_app(), host="0.0.0.0", port=8000, log_level="info")

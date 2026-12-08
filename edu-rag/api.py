import asyncio
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ac_core.health import create_health_router
from base.model_registry import model_registry


class QueryRequest(BaseModel):
    query: str
    source_filter: str | None = None
    session_id: str | None = None


def create_sse_app(qa_system=None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.qa_system is None:
            from new_main import IntegratedQASystem
            app.state.qa_system = IntegratedQASystem()
        try:
            yield
        finally:
            model_registry.shutdown()

    app = FastAPI(title="EduRAG SSE API", lifespan=lifespan)
    app.state.qa_system = qa_system
    app.include_router(create_health_router("edu-rag-sse"))

    @app.post("/query")
    async def query_endpoint(request: QueryRequest):
        def _collect():
            return list(
                app.state.qa_system.query(
                    query=request.query,
                    source_filter=request.source_filter,
                    session_id=request.session_id,
                )
            )

        async def generate():
            chunks = await model_registry.run_inference(_collect)
            for token, is_complete in chunks:
                if token:
                    yield f"data: {token}\n\n"
                if is_complete:
                    yield "data: [DONE]\n\n"
                    break

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


if __name__ == "__main__":
    uvicorn.run(create_sse_app(), host="0.0.0.0", port=8000)

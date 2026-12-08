import os
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ac_core.health import create_health_router
from ac_core.nacos_manager import NacosManager
from ac_core.security import InternalAuthMiddleware, TraceMiddleware
from base import config, logger
from base.model_registry import model_registry


class QueryRequest(BaseModel):
    query_text: str = Field(..., min_length=1, max_length=2000)
    k: int = Field(default=5, ge=1, le=100)
    m: int = Field(default=2, ge=1, le=50)
    source_filter: str | None = Field(default="tj")
    enable_bm25: bool = Field(default=True)


def create_ac_app(
    vector_store: Any = None,
    bm25_search: Any = None,
    nacos: NacosManager | None = None,
    internal_token: str | None = None,
):
    if nacos is None:
        nacos = NacosManager(
            server_addr=config.NACOS_SERVER_ADDR,
            namespace=config.NACOS_DISCOVERY_NAMESPACE,
            username=config.NACOS_USERNAME,
            password=config.NACOS_PASSWORD,
            group=config.NACOS_DISCOVERY_GROUP,
            enabled=config.NACOS_ENABLED,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.vector_store is None:
            from rag_qa.core.vector_store import VectorStore
            app.state.vector_store = VectorStore()
        try:
            await nacos.register(config.NACOS_DISCOVERY_NAME, config.NACOS_DISCOVERY_IP or "127.0.0.1", config.AC_PORT)
        except Exception:
            logger.exception("edu-rag Nacos registration failed")
        try:
            yield
        finally:
            await nacos.deregister(config.NACOS_DISCOVERY_NAME, config.NACOS_DISCOVERY_IP or "127.0.0.1", config.AC_PORT)
            model_registry.shutdown()

    app = FastAPI(title="EduRAG Retrieval API", lifespan=lifespan)
    app.state.vector_store = vector_store
    app.state.bm25_search = bm25_search

    @app.exception_handler(Exception)
    async def global_exception_handler(_request: Request, exc: Exception):
        if isinstance(exc, HTTPException):
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        logger.exception("Unhandled error in edu-rag ac_app")
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    app.include_router(
        create_health_router("edu-rag", readiness_checks={"vector_store": lambda: app.state.vector_store is not None})
    )

    @app.post("/query")
    async def query(req: QueryRequest):
        from rag_qa.core.vector_store import validate_source_filter

        try:
            validate_source_filter(req.source_filter)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        def _run_sync():
            items: list[dict[str, str]] = []
            if req.enable_bm25 and app.state.bm25_search is not None:
                ans, need_rag = app.state.bm25_search.search(req.query_text, threshold=0.85)
                if not need_rag and ans:
                    items.append({"content": str(ans)})
            if app.state.vector_store is not None:
                src = None if req.source_filter in (None, "", "all") else req.source_filter
                docs = app.state.vector_store.hybrid_search_with_rerank(
                    req.query_text, k=req.k, m=req.m, source_filter=src
                )
                items.extend({"content": d.page_content} for d in docs)
            return items

        data = await model_registry.run_inference(_run_sync)
        return {"data": data}

    tok = internal_token if internal_token is not None else os.environ.get("AC_INTERNAL_TOKEN", "")
    return TraceMiddleware(InternalAuthMiddleware(app, token=tok))


if __name__ == "__main__":
    uvicorn.run(create_ac_app(), host=config.AC_HOST, port=config.AC_PORT, log_level="info")

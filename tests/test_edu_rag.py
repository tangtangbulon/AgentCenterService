import json

import httpx
import pytest
from langchain_core.documents import Document

from ac_app import create_ac_app
from ac_core.nacos_manager import NacosManager
from mysql_qa.cache.redis_client import RedisClient
from mysql_qa.retrieval.bm25_search import BM25Search
from rag_qa.core.new_rag_system import RAGSystem
from rag_qa.core.strategy_selector import normalize_strategy
from rag_qa.core.vector_store import rank_docs_by_scores, validate_source_filter


class FakeRedisBackend:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None):
        self.store[key] = value

    def ping(self):
        return True


class FakeMySQL:
    def __init__(self, rows):
        self._rows = rows

    def fetch_questions(self):
        return self._rows

    def fetch_answer(self, q):
        assert isinstance(q, str), f"expected str question, got {type(q)}"
        return f"ans:{q}\nline2"


class FakeVectorStore:
    def hybrid_search_with_rerank(self, query, k=5, m=2, source_filter=None):
        validate_source_filter(source_filter)
        return [Document(page_content=f"doc:{query}:{source_filter}", metadata={"source": source_filter or "all"})][:m]


def test_bm25_cold_start_tuple_unpack_empty_and_redis_roundtrip():
    r_client = RedisClient(client=FakeRedisBackend())
    # Cold start with PyMySQL-style 1-tuples
    bm25 = BM25Search(r_client, FakeMySQL([("什么是Java",), ("什么是MySQL",)]))
    ans, need_rag = bm25.search("什么是Java")
    assert need_rag is False and ans == "ans:什么是Java\nline2"
    # Second call hits Redis cache and decodes JSON cleanly (no extra quotes or escaped \n)
    ans2, need_rag2 = bm25.search("什么是Java")
    assert need_rag2 is False and ans2 == "ans:什么是Java\nline2"

    # Empty corpus never crashes
    empty_bm25 = BM25Search(RedisClient(client=FakeRedisBackend()), FakeMySQL([]))
    ans_e, need_rag_e = empty_bm25.search("anything")
    assert ans_e is None and need_rag_e is True


def test_reranker_tie_break_and_source_filter_whitelist():
    d1 = Document(page_content="first")
    d2 = Document(page_content="second")
    ranked = rank_docs_by_scores([0.9, 0.9], [d1, d2])
    assert len(ranked) == 2

    assert validate_source_filter("tj") == "source == 'tj'"
    assert validate_source_filter("all") == ""
    assert validate_source_filter(None) == ""
    with pytest.raises(ValueError):
        validate_source_filter("tj' OR 1==1 --")


def test_rag_strategies_use_sync_llm_without_generator_strip_error():
    def fake_stream(prompt: str):
        yield "流式答案"

    def fake_complete(prompt: str) -> str:
        return "子查询1\n子查询2"

    class FakeClassifier:
        def predict_category(self, q):
            return "专业咨询"

    class FakeSelector:
        def select_strategy(self, q):
            return '"假设问题检索 (HyDE)"'

    assert normalize_strategy('"假设问题检索 (HyDE)"') == "假设问题检索"

    rag = RAGSystem(
        vector_store=FakeVectorStore(),
        llm_stream=fake_stream,
        llm_complete=fake_complete,
        query_classifier=FakeClassifier(),
        strategy_selector=FakeSelector(),
    )
    for strat in ("假设问题检索", "子查询检索", "回溯问题检索"):
        docs = rag.retrieve_and_merge("如何学习微服务", source_filter="tj", strategy=strat)
        assert len(docs) >= 1
    out = "".join(rag.generate_answer("如何学习微服务", source_filter="tj"))
    assert out == "流式答案"


async def test_ac_app_hybrid_query_and_auth():
    bm25 = BM25Search(RedisClient(client=FakeRedisBackend()), FakeMySQL([("Java课程价格",)]))
    app = create_ac_app(
        vector_store=FakeVectorStore(),
        bm25_search=bm25,
        nacos=NacosManager(enabled=False),
        internal_token="rag-sec",
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://rag") as c:
        assert (await c.get("/healthz")).status_code == 200
        assert (await c.post("/query", json={"query_text": "hi"})).status_code == 401

        r_bad = await c.post(
            "/query",
            json={"query_text": "hi", "source_filter": "tj' OR '1'='1"},
            headers={"X-Internal-Token": "rag-sec"},
        )
        assert r_bad.status_code == 400

        r_ok = await c.post(
            "/query",
            json={"query_text": "Java课程价格", "source_filter": "ai", "enable_bm25": True},
            headers={"X-Internal-Token": "rag-sec"},
        )
        assert r_ok.status_code == 200
        contents = [item["content"] for item in r_ok.json()["data"]]
        assert any("ans:Java课程价格" in x for x in contents)
        assert any("doc:Java课程价格:ai" in x for x in contents)

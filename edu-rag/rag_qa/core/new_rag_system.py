import os
import time
from typing import Any, Callable

from base import config, logger
from rag_qa.core.prompts import RAGPrompts
from rag_qa.core.strategy_selector import StrategySelector, normalize_strategy

rag_qa_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class RAGSystem:
    def __init__(
        self,
        vector_store,
        llm_stream: Callable[[str], Any],
        llm_complete: Callable[[str], str] | None = None,
        query_classifier: Any = None,
        strategy_selector: Any = None,
    ):
        self.vector_store = vector_store
        self.llm = llm_stream
        self.llm_complete = llm_complete or self._default_complete
        self.rag_prompt = RAGPrompts.rag_prompt()
        if query_classifier is not None:
            self.query_classifier = query_classifier
        else:
            from rag_qa.core.query_classifier import QueryClassifier
            classifier_path = os.path.join(rag_qa_path, "core", "bert_query_classifier")
            self.query_classifier = QueryClassifier(model_path=classifier_path)
        self.strategy_selector = strategy_selector or StrategySelector()

    def _default_complete(self, prompt: str) -> str:
        res = self.llm(prompt)
        if isinstance(res, str):
            return res
        return "".join(str(chunk) for chunk in res)

    def _retrieve_with_backtracking(self, query: str, source_filter: str | None):
        backtrack_prompt = RAGPrompts.backtracking_prompt()
        try:
            simplified = self.llm_complete(backtrack_prompt.format(query=query)).strip()
            return self.vector_store.hybrid_search_with_rerank(
                simplified, k=config.RETRIEVAL_K, source_filter=source_filter
            )
        except Exception as e:
            logger.error(f"回溯问题策略执行失败: {e}")
            return []

    def _retrieve_with_subqueries(self, query: str, source_filter: str | None):
        subquery_prompt = RAGPrompts.subquery_prompt()
        try:
            subqueries_text = self.llm_complete(subquery_prompt.format(query=query)).strip()
            subqueries = [q.strip() for q in subqueries_text.split("\n") if q.strip()]
            if not subqueries:
                return []
            all_docs = []
            for sub_q in subqueries:
                docs = self.vector_store.hybrid_search_with_rerank(
                    sub_q, k=config.RETRIEVAL_K, source_filter=source_filter
                )
                all_docs.extend(docs)
            unique_docs = list({doc.page_content: doc for doc in all_docs}.values())
            return unique_docs
        except Exception as e:
            logger.error(f"子查询存在错误：{e}")
            return []

    def _retrieve_with_hyde(self, query: str, source_filter: str | None):
        hyde_prompt = RAGPrompts.hyde_prompt()
        try:
            hypo_answer = self.llm_complete(hyde_prompt.format(query=query)).strip()
            return self.vector_store.hybrid_search_with_rerank(
                hypo_answer, k=config.RETRIEVAL_K, source_filter=source_filter
            )
        except Exception as e:
            logger.error(f"HyDE 策略执行失败: {e}")
            return []

    def retrieve_and_merge(self, query: str, source_filter=None, strategy=None):
        if not strategy:
            strategy = self.strategy_selector.select_strategy(query)
        strategy = normalize_strategy(strategy)

        if strategy == "回溯问题检索":
            ranked_chunks = self._retrieve_with_backtracking(query, source_filter)
        elif strategy == "子查询检索":
            ranked_chunks = self._retrieve_with_subqueries(query, source_filter)
        elif strategy == "假设问题检索":
            ranked_chunks = self._retrieve_with_hyde(query, source_filter)
        else:
            ranked_chunks = self.vector_store.hybrid_search_with_rerank(
                query, k=config.RETRIEVAL_K, source_filter=source_filter
            )
        return ranked_chunks[: config.CANDIDATE_M]

    def generate_answer(self, query: str, source_filter=None, history=None):
        start_time = time.time()
        history_text = ""
        if history:
            history_text = "\n".join(f"Q:{h['question']}\nA:{h['answer']}" for h in history)

        query_category = self.query_classifier.predict_category(query)
        if query_category == "通用知识":
            prompt_input = self.rag_prompt.format(
                context="", history=history_text, question=query, phone=config.CUSTOMER_SERVICE_PHONE
            )
            yield from self.llm(prompt_input)
            logger.info(f"通用知识查询完成（耗时：{time.time() - start_time:.2f}s）")
            return

        strategy = self.strategy_selector.select_strategy(query)
        context_docs = self.retrieve_and_merge(query, source_filter=source_filter, strategy=strategy)
        context = "\n\n".join(doc.page_content for doc in context_docs) if context_docs else ""
        prompt_input = self.rag_prompt.format(
            context=context, history=history_text, question=query, phone=config.CUSTOMER_SERVICE_PHONE
        )
        yield from self.llm(prompt_input)
        logger.info(f"RAG查询完成（耗时：{time.time() - start_time:.2f}s）")

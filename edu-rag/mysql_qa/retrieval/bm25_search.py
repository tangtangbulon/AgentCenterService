import numpy as np
from rank_bm25 import BM25Okapi

from base import logger
from mysql_qa.utils.preprocess import preprocess_text


def _unwrap_questions(rows) -> list[str]:
    return [r[0] if isinstance(r, (tuple, list)) else str(r) for r in (rows or [])]


class BM25Search:
    def __init__(self, redis_client, mysql_client):
        self.logger = logger
        self.redis_client = redis_client
        self.mysql_client = mysql_client
        self.bm25: BM25Okapi | None = None
        self.questions: list[list[str]] = []
        self.original_questions: list[str] = []
        self._normalized_lookup: dict[str, str] = {}
        self._load_data()

    def _load_data(self):
        original_key = "qa_original_questions"
        tokenized_key = "qa_tokenized_questions"
        orig = _unwrap_questions(self.redis_client.get_data(original_key))
        tokenized = self.redis_client.get_data(tokenized_key)

        if not orig or not tokenized:
            orig = _unwrap_questions(self.mysql_client.fetch_questions())
            if not orig:
                self.logger.warning("BM25 语料库为空，跳过索引构建")
                return
            tokenized = [preprocess_text(q) for q in orig]
            self.redis_client.set_data(original_key, orig, ttl=3600)
            self.redis_client.set_data(tokenized_key, tokenized, ttl=3600)

        self.original_questions = orig
        self.questions = tokenized
        self._normalized_lookup = {q.strip().lower(): q for q in orig}
        self.bm25 = BM25Okapi(self.questions)
        self.logger.info("BM25 模型初始化完成")

    def search(self, query: str, threshold: float = 0.85):
        if not query or not isinstance(query, str):
            self.logger.error("无效查询")
            return None, False

        cached_answer = self.redis_client.get_answer(query)
        if cached_answer:
            return cached_answer, False

        # Exact normalized match fast-path (independent of corpus size)
        exact_q = self._normalized_lookup.get(query.strip().lower())
        if exact_q:
            answer = self.mysql_client.fetch_answer(exact_q)
            if answer:
                self.redis_client.set_data(f"answer:{query}", answer)
                return answer, False

        if self.bm25 is None or not self.original_questions:
            return None, True

        try:
            query_tokens = preprocess_text(query)
            scores = np.asarray(self.bm25.get_scores(query_tokens), dtype=float)
            if scores.size == 0 or float(scores.max()) <= 0.0:
                return None, True

            best_idx = int(scores.argmax())
            # Corpus-size-independent confidence: top-K softmax + absolute score check
            top_k = min(5, scores.size)
            top_scores = np.sort(scores)[-top_k:]
            exp_top = np.exp(top_scores - np.max(top_scores))
            top_prob = float(exp_top[-1] / exp_top.sum())
            # Single-item corpus fallback or strong top-K separation
            if top_prob >= threshold or (scores.size == 1 and float(scores[0]) > 0):
                original_question = self.original_questions[best_idx]
                answer = self.mysql_client.fetch_answer(original_question)
                if answer:
                    self.redis_client.set_data(f"answer:{query}", answer)
                    self.logger.info(f"搜索成功，Top-K 置信度：{top_prob:.3f}")
                    return answer, False

            return None, True
        except Exception as e:
            self.logger.error(f"搜索过程出错: {e}")
            return None, True

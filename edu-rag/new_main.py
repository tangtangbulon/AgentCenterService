import time
import uuid

from openai import OpenAI
from sqlalchemy import text

from base import config, logger
from mysql_qa.cache.redis_client import RedisClient
from mysql_qa.db.mysql_client import MySQLClient
from mysql_qa.retrieval.bm25_search import BM25Search
from rag_qa.core.new_rag_system import RAGSystem
from rag_qa.core.vector_store import VectorStore


class IntegratedQASystem:
    def __init__(self, mysql_client=None, redis_client=None, vector_store=None, llm_client=None):
        self.logger = logger
        self.mysql_client = mysql_client or MySQLClient()
        self.redis_client = redis_client or RedisClient()
        self.bm25_search = BM25Search(self.redis_client, self.mysql_client)
        self.client = llm_client or OpenAI(
            api_key=config.DASHSCOPE_API_KEY,
            base_url=config.DASHSCOPE_BASE_URL,
            timeout=30.0,
        )
        self.vector_store = vector_store or VectorStore()
        self.rag_system = RAGSystem(
            self.vector_store,
            llm_stream=self.call_dashscope,
            llm_complete=self.call_dashscope_sync,
        )
        self._init_conversation_table()

    def _init_conversation_table(self):
        with self.mysql_client._conn() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS conversations (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        session_id VARCHAR(36) NOT NULL,
                        question TEXT NOT NULL,
                        answer TEXT NOT NULL,
                        timestamp DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        INDEX idx_session_id (session_id)
                    )
                    """
                )
            )

    def call_dashscope_sync(self, prompt: str) -> str:
        try:
            completion = self.client.chat.completions.create(
                model=config.LLM_MODEL,
                messages=[
                    {"role": "system", "content": "你是一个有用的助手。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                timeout=30.0,
            )
            return (completion.choices[0].message.content or "") if completion.choices else ""
        except Exception as e:
            self.logger.error(f"DashScope 同步调用失败: {e}")
            return ""

    def call_dashscope(self, prompt: str):
        try:
            stream = self.client.chat.completions.create(
                model=config.LLM_MODEL,
                messages=[
                    {"role": "system", "content": "你是一个有用的助手。"},
                    {"role": "user", "content": prompt},
                ],
                stream=True,
                timeout=60.0,
            )
            for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as e:
            self.logger.error(f"LLM调用失败: {e}")
            yield f"错误：LLM调用失败 - {e}"

    def get_session_history(self, session_id: str) -> list[dict]:
        try:
            with self.mysql_client._conn() as conn:
                rows = conn.execute(
                    text(
                        """
                        SELECT question, answer FROM conversations
                        WHERE session_id = :sid
                        ORDER BY id DESC LIMIT 5
                        """
                    ),
                    {"sid": session_id},
                ).fetchall()
            return [{"question": r[0], "answer": r[1]} for r in reversed(rows)]
        except Exception as e:
            self.logger.error(f"获取对话历史失败: {e}")
            return []

    def update_session_history(self, session_id: str, question: str, answer: str):
        try:
            with self.mysql_client._conn() as conn:
                conn.execute(
                    text("INSERT INTO conversations (session_id, question, answer) VALUES (:sid, :q, :a)"),
                    {"sid": session_id, "q": question, "a": answer},
                )
                # Keep newest 5 turns per session deterministically by id
                conn.execute(
                    text(
                        """
                        DELETE FROM conversations
                        WHERE session_id = :sid AND id NOT IN (
                            SELECT id FROM (
                                SELECT id FROM conversations WHERE session_id = :sid ORDER BY id DESC LIMIT 5
                            ) tmp
                        )
                        """
                    ),
                    {"sid": session_id},
                )
        except Exception as e:
            self.logger.error(f"更新对话历史失败: {e}")

    def clear_session_history(self, session_id: str) -> bool:
        try:
            with self.mysql_client._conn() as conn:
                conn.execute(text("DELETE FROM conversations WHERE session_id = :sid"), {"sid": session_id})
            return True
        except Exception as e:
            self.logger.error(f"清除对话历史失败: {e}")
            return False

    def query(self, query: str, source_filter=None, session_id: str | None = None, skip_bm25: bool = False):
        if not session_id:
            session_id = str(uuid.uuid4())
        start_time = time.time()

        if not skip_bm25:
            answer, need_rag = self.bm25_search.search(query, threshold=0.85)
            if not need_rag and answer:
                self.update_session_history(session_id, query, answer)
                yield answer, True
                return

        history = self.get_session_history(session_id)
        collected = []
        for token in self.rag_system.generate_answer(query, source_filter=source_filter, history=history):
            collected.append(token)
            yield token, False
        full_answer = "".join(collected)
        self.update_session_history(session_id, query, full_answer)
        self.logger.info(f"查询处理耗时 {time.time() - start_time:.2f}秒")
        yield "", True

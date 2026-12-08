from contextlib import contextmanager
from urllib.parse import quote_plus

import pymysql
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from base import config, logger


class MySQLClient:
    """Thread-safe SQLAlchemy Engine-pooled MySQL client."""

    def __init__(self, engine: Engine | None = None):
        self.logger = logger
        if engine is not None:
            self.engine = engine
        else:
            pwd = quote_plus(str(config.MYSQL_PASSWORD or ""))
            url = (
                f"mysql+pymysql://{config.MYSQL_USER}:{pwd}"
                f"@{config.MYSQL_HOST}:{config.MYSQL_PORT}/{config.MYSQL_DATABASE}?charset=utf8mb4"
            )
            self.engine = create_engine(
                url,
                pool_size=10,
                max_overflow=20,
                pool_pre_ping=True,
                pool_recycle=1800,
                connect_args={"connect_timeout": 10, "read_timeout": 15, "write_timeout": 15},
            )

    @contextmanager
    def _conn(self):
        with self.engine.begin() as conn:
            yield conn

    def create_table(self):
        with self._conn() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS jpkb (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        subject_name VARCHAR(20),
                        question VARCHAR(1000),
                        answer VARCHAR(1000),
                        UNIQUE KEY uk_question (question(255))
                    )
                    """
                )
            )

    def insert_data(self, csv_path: str):
        import pandas as pd

        data = pd.read_csv(csv_path)
        rows = [
            {
                "subject_name": row["学科名称"],
                "question": row["问题"],
                "answer": row["答案"],
            }
            for _, row in data.iterrows()
        ]
        if not rows:
            return
        with self._conn() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO jpkb (subject_name, question, answer)
                    VALUES (:subject_name, :question, :answer)
                    ON DUPLICATE KEY UPDATE answer = VALUES(answer)
                    """
                ),
                rows,
            )

    def fetch_questions(self) -> list[str]:
        with self._conn() as conn:
            rows = conn.execute(text("SELECT question FROM jpkb")).fetchall()
            return [r[0] for r in rows]

    def fetch_answer(self, question: str):
        if isinstance(question, (tuple, list)):
            question = question[0]
        with self._conn() as conn:
            row = conn.execute(
                text("SELECT answer FROM jpkb WHERE question = :q LIMIT 1"),
                {"q": question},
            ).fetchone()
            return row[0] if row else None

    def close(self):
        self.engine.dispose()

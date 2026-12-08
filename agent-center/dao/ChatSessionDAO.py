import random
import uuid
from datetime import datetime, timedelta
from typing import Dict, List

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from config import config_manager, snowflake
from vo.SessionVO import Example, SessionVO

from .BaseDAO import BaseDAO
from .pojo.ChatSession import ChatSession


class ChatSessionDAO(BaseDAO):
    def __init__(self, session_maker: async_sessionmaker[AsyncSession]):
        super().__init__(session_maker)

    async def create_session(self, n: int, agent_id: int, user_id: int) -> SessionVO:
        examples = self.hot_examples(n, agent_id)
        session_id = uuid.uuid4().hex
        async with self.session_scope() as session:
            session.add(
                ChatSession(
                    id=snowflake.next_id(),
                    session_id=session_id,
                    user_id=user_id,
                    agent_id=agent_id,
                )
            )
        return SessionVO(
            sessionId=session_id,
            title=config_manager.get(f"ai.{agent_id}.session.title"),
            describe=config_manager.get(f"ai.{agent_id}.session.describe"),
            examples=examples,
        )

    def hot_examples(self, n: int, agent_id: int) -> List[Example]:
        if n <= 0:
            return []
        examples = config_manager.get(f"ai.{agent_id}.session.examples") or []
        if not examples:
            return []
        picked = random.sample(examples, min(n, len(examples)))
        return [Example(**item) for item in picked]

    async def update_title(self, session_id: str, agent_id: int, user_id: int, title: str):
        if not title:
            return None
        title = title.strip()[:100]
        async with self.session_scope() as session:
            stmt = (
                update(ChatSession)
                .where(
                    ChatSession.session_id == session_id,
                    ChatSession.agent_id == agent_id,
                    ChatSession.user_id == user_id,
                    ChatSession.title.is_(None),
                )
                .values(title=title)
            )
            res = await session.execute(stmt)
            return res.rowcount

    async def exists_session(self, session_id: str, agent_id: int, user_id: int) -> bool:
        async with self.session_scope() as session:
            stmt = select(ChatSession.id).where(
                ChatSession.session_id == session_id,
                ChatSession.agent_id == agent_id,
                ChatSession.user_id == user_id,
            )
            return (await session.execute(stmt)).scalar_one_or_none() is not None

    async def query_history_session(self, agent_id: int, user_id: int) -> Dict[str, List[dict]]:
        async with self.session_scope() as session:
            stmt = (
                select(ChatSession)
                .where(
                    ChatSession.agent_id == agent_id,
                    ChatSession.user_id == user_id,
                    ChatSession.title.isnot(None),
                )
                .order_by(ChatSession.update_time.desc(), ChatSession.id.desc())
            )
            rows = (await session.execute(stmt)).scalars().all()

        now = datetime.now()
        today = now.date()
        thirty_days_ago = (now - timedelta(days=30)).date()
        grouped: Dict[str, List[dict]] = {"当天": [], "最近30天": [], "更早": []}
        for item in rows:
            d = item.update_time.date() if item.update_time else today
            entry = {
                "sessionId": item.session_id,
                "title": item.title,
                "updateTime": item.update_time,
            }
            if d == today:
                grouped["当天"].append(entry)
            elif d >= thirty_days_ago:
                grouped["最近30天"].append(entry)
            else:
                grouped["更早"].append(entry)
        return {k: v for k, v in grouped.items() if v}

    async def delete_history_session(self, session_id: str, agent_id: int, user_id: int) -> dict:
        async with self.session_scope() as session:
            stmt = delete(ChatSession).where(
                ChatSession.session_id == session_id,
                ChatSession.agent_id == agent_id,
                ChatSession.user_id == user_id,
            )
            res = await session.execute(stmt)
            if res.rowcount == 0:
                raise HTTPException(status_code=404, detail="会话不存在或无权删除")
        return {"status": "ok", "message": "Deleted"}

    async def update_history_session(self, session_id: str, agent_id: int, user_id: int, title: str) -> dict:
        if not title or not title.strip():
            raise HTTPException(status_code=400, detail="title must not be empty")
        async with self.session_scope() as session:
            stmt = (
                update(ChatSession)
                .where(
                    ChatSession.session_id == session_id,
                    ChatSession.agent_id == agent_id,
                    ChatSession.user_id == user_id,
                )
                .values(title=title.strip()[:100])
            )
            res = await session.execute(stmt)
            if res.rowcount == 0:
                raise HTTPException(status_code=404, detail="会话不存在或无权修改")
        return {"status": "ok", "message": "Updated"}

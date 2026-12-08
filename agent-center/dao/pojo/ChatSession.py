from sqlalchemy import BigInteger, Column, DateTime, Index, String, UniqueConstraint, func

from config import Base


class ChatSession(Base):
    __tablename__ = "chat_session"

    id = Column(BigInteger, primary_key=True, autoincrement=False, comment="数据id")
    session_id = Column(String(64), nullable=False, comment="会话id")
    user_id = Column(BigInteger, nullable=False, default=0, comment="用户id")
    agent_id = Column(BigInteger, nullable=False, comment="智能体id")
    title = Column(String(100), nullable=True, comment="会话标题")
    create_time = Column(DateTime, server_default=func.now(), nullable=False, comment="创建时间")
    update_time = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False, comment="更新时间")

    __table_args__ = (
        UniqueConstraint("session_id", name="uk_session_id"),
        Index("user_id_index", "user_id"),
        Index("agent_id_index", "agent_id"),
    )

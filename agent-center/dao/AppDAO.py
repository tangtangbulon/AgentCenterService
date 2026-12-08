import hashlib
import hmac

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ac_core.security import JWTService
from config import config_manager

from .BaseDAO import BaseDAO
from .pojo.Appinfo import AppInfo


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def verify_secret(plain: str, stored: str) -> bool:
    if not plain or not stored:
        return False
    # Support SHA-256 hex digest; also tolerate legacy 32-char plaintext rows safely via compare_digest
    if len(stored) == 64:
        return hmac.compare_digest(hash_secret(plain), stored.lower())
    return hmac.compare_digest(plain, stored)


class AppDAO(BaseDAO):
    def __init__(self, session_maker: async_sessionmaker[AsyncSession], jwt_service: JWTService):
        super().__init__(session_maker)
        self.jwt = jwt_service

    async def create_token(self, app_key: str, app_secret: str | None) -> dict:
        if not app_key or not app_secret:
            raise HTTPException(status_code=401, detail="Invalid app_key or app_secret")
        async with self.session_scope() as session:
            stmt = select(AppInfo).where(AppInfo.app_key == app_key)
            app_info = (await session.execute(stmt)).scalar_one_or_none()
        if app_info is None or not verify_secret(app_secret, app_info.app_secret):
            raise HTTPException(status_code=401, detail="Invalid app_key or app_secret")

        expire_hours = int(config_manager.get("jwt.expire_hours", 24))
        token = self.jwt.issue(
            {"app_id": str(app_info.id), "app_key": app_info.app_key},
            expire_seconds=expire_hours * 3600,
        )
        return {"token": token, "expire_hours": expire_hours}

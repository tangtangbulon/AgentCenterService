from fastapi import APIRouter, Request
from pydantic import BaseModel

auth_router = APIRouter()


class AuthChatRequest(BaseModel):
    app_key: str
    app_secret: str | None = None


@auth_router.post("/token")
async def create_token(req: AuthChatRequest, request: Request):
    return await request.app.state.app_dao.create_token(req.app_key, req.app_secret)

from contextvars import ContextVar

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
user_id_ctx: ContextVar[str] = ContextVar("user_id", default="")
user_token_ctx: ContextVar[str] = ContextVar("user_token", default="")
app_id_ctx: ContextVar[str] = ContextVar("app_id", default="")


def get_request_id() -> str:
    return request_id_ctx.get()


def get_user_id() -> str:
    return user_id_ctx.get()


def get_user_token() -> str:
    return user_token_ctx.get()

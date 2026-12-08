import hmac
import json

from ac_core.context import app_id_ctx, request_id_ctx, user_id_ctx, user_token_ctx
from ac_core.security import JWTService


def _headers(scope) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}


async def _json_err(send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class GatewayAuthMiddleware:
    """Pure ASGI middleware verifying X-Gateway-Secret + RS256-2048 App JWT."""

    def __init__(
        self,
        app,
        jwt_service: JWTService,
        gateway_secret: str,
        enable_docs: bool = False,
        app_env: str = "prod",
    ):
        self.app = app
        self.jwt = jwt_service
        self.gateway_secret = gateway_secret
        self.bypass = {"/auth/token", "/healthz", "/readyz"}
        if enable_docs:
            self.bypass.update({"/docs", "/openapi.json", "/redoc"})
        self.allow_insecure_dev = app_env.lower() == "local" and not gateway_secret

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        h = _headers(scope)
        rid = h.get("x-request-id") or h.get("requestid")
        t_rid = request_id_ctx.set(rid) if rid else None
        t_uid = user_id_ctx.set(h.get("x-user-id", ""))
        t_ut = user_token_ctx.set(h.get("x-user-token", ""))
        t_aid = app_id_ctx.set(h.get("x-app-id", ""))

        try:
            if path in self.bypass:
                return await self.app(scope, receive, send)

            if not self.allow_insecure_dev:
                secret = h.get("x-gateway-secret", "")
                if not self.gateway_secret or not hmac.compare_digest(secret, self.gateway_secret):
                    return await _json_err(send, 401, "Invalid gateway secret")

            token = h.get("token") or h.get("authorization") or ""
            claims = self.jwt.verify(token)
            if claims is None:
                return await _json_err(send, 401, "Invalid or expired app token")

            return await self.app(scope, receive, send)
        finally:
            user_id_ctx.reset(t_uid)
            user_token_ctx.reset(t_ut)
            app_id_ctx.reset(t_aid)
            if t_rid is not None:
                request_id_ctx.reset(t_rid)

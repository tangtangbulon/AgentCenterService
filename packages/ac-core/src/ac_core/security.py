import hmac
import json
import time
import uuid

import jwt
from cryptography.hazmat.primitives import serialization

from .context import app_id_ctx, request_id_ctx, user_id_ctx, user_token_ctx


class JWTService:
    """RS256 JWT issuer/verifier. Parsed keys are cached (never re-parsed per call)."""

    def __init__(self, private_key_pem: str | bytes | None = None,
                 public_key_pem: str | bytes | None = None, issuer: str = "agent-center"):
        self.issuer = issuer
        self._private = (
            serialization.load_pem_private_key(_b(private_key_pem), password=None)
            if private_key_pem else None
        )
        if public_key_pem:
            self._public = serialization.load_pem_public_key(_b(public_key_pem))
        elif self._private is not None:
            self._public = self._private.public_key()
        else:
            self._public = None

    def issue(self, claims: dict, expire_seconds: int = 3600) -> str:
        if self._private is None:
            raise RuntimeError("private key not configured")
        now = int(time.time())
        payload = {**claims, "iat": now, "exp": now + expire_seconds,
                   "jti": uuid.uuid4().hex, "iss": self.issuer}
        return jwt.encode(payload, self._private, algorithm="RS256")

    def verify(self, token: str) -> dict | None:
        if not token or self._public is None:
            return None
        if token.lower().startswith("bearer "):
            token = token[7:]
        try:
            return jwt.decode(token, self._public, algorithms=["RS256"], issuer=self.issuer)
        except jwt.PyJWTError:
            return None


def _b(v: str | bytes) -> bytes:
    return v if isinstance(v, bytes) else v.encode()


def _headers(scope) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}


async def _json_response(send, status: int, body: dict) -> None:
    data = json.dumps(body).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(data)).encode())]})
    await send({"type": "http.response.body", "body": data})


class TraceMiddleware:
    """Pure ASGI: X-Request-Id propagation + SSE anti-buffering headers."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        h = _headers(scope)
        rid = h.get("x-request-id") or h.get("requestid") or uuid.uuid4().hex
        tok = request_id_ctx.set(rid)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                names = {k.lower() for k, _ in headers}
                if b"x-request-id" not in names:
                    headers.append((b"x-request-id", rid.encode()))
                ctype = next((v for k, v in headers if k.lower() == b"content-type"), b"")
                if b"text/event-stream" in ctype:
                    if b"x-accel-buffering" not in names:
                        headers.append((b"x-accel-buffering", b"no"))
                    if b"cache-control" not in names:
                        headers.append((b"cache-control", b"no-cache"))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            request_id_ctx.reset(tok)


class InternalAuthMiddleware:
    """Pure ASGI: validates X-Internal-Token, extracts identity headers into contextvars."""

    def __init__(self, app, token: str | None,
                 bypass_paths: tuple[str, ...] = ("/healthz", "/readyz"),
                 bypass_suffixes: tuple[str, ...] = ()):
        self.app = app
        self.token = token
        self.bypass = bypass_paths
        self.bypass_suffixes = bypass_suffixes

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if scope["type"] == "http" and (path in self.bypass or any(path.endswith(s) for s in self.bypass_suffixes)):
            return await self.app(scope, receive, send)
        h = _headers(scope)
        if not self.token or not hmac.compare_digest(h.get("x-internal-token", ""), self.token):
            if scope["type"] == "http":
                return await _json_response(send, 401, {"error": True, "code": 401,
                                                        "message": "unauthorized"})
            return await send({"type": "websocket.close", "code": 1008})
        t1 = user_id_ctx.set(h.get("x-user-id", ""))
        t2 = user_token_ctx.set(h.get("x-user-token", ""))
        rid = h.get("x-request-id")
        t3 = request_id_ctx.set(rid) if rid else None
        try:
            await self.app(scope, receive, send)
        finally:
            user_id_ctx.reset(t1)
            user_token_ctx.reset(t2)
            if t3 is not None:
                request_id_ctx.reset(t3)

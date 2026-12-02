import time
from collections import OrderedDict, deque
from collections.abc import Callable
from math import ceil
from threading import RLock

from starlette.types import ASGIApp, Receive, Scope, Send


class RateLimitMiddleware:
    """Bounded process-local request limiter for HTTP and WebSocket traffic."""

    WINDOW_SECONDS = 60.0
    MAX_CLIENT_BUCKETS = 10000

    def __init__(
        self,
        app: ASGIApp,
        default_limit: int = 120,
        auth_limit: int = 10,
        voice_limit: int = 20,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if min(default_limit, auth_limit, voice_limit) < 1:
            raise ValueError("Rate limits must be positive.")
        self.app = app
        self._limits = {
            "default": default_limit,
            "auth": auth_limit,
            "voice": voice_limit,
        }
        self._clock = clock
        self._requests: OrderedDict[
            tuple[str, str], deque[float]
        ] = OrderedDict()
        self._lock = RLock()

    @staticmethod
    def _bucket(scope: Scope) -> str:
        path = scope.get("path", "")
        method = scope.get("method", "").upper()
        if method == "POST" and path in {
            "/api/v1/auth/login",
            "/api/v1/auth/register",
        }:
            return "auth"
        if path.startswith("/api/v1/voice/"):
            return "voice"
        return "default"

    def _consume(self, client: str, bucket: str, now: float) -> int | None:
        key = (client, bucket)
        with self._lock:
            timestamps = self._requests.get(key)
            if timestamps is None:
                if len(self._requests) >= self.MAX_CLIENT_BUCKETS:
                    self._requests.popitem(last=False)
                timestamps = deque()
                self._requests[key] = timestamps
            else:
                self._requests.move_to_end(key)

            while (
                timestamps
                and now - timestamps[0] >= self.WINDOW_SECONDS
            ):
                timestamps.popleft()

            limit = self._limits[bucket]
            if len(timestamps) >= limit:
                return max(
                    1,
                    ceil(self.WINDOW_SECONDS - (now - timestamps[0])),
                )

            timestamps.append(now)
            return None

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        scope_type = scope.get("type")
        if scope_type not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "").upper()
        if path in {"/health", "/api/v1/health"} or method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        client_info = scope.get("client")
        client = (
            str(client_info[0])
            if client_info and client_info[0]
            else "unknown"
        )
        bucket = self._bucket(scope)
        retry_after = self._consume(client, bucket, self._clock())
        if retry_after is None:
            await self.app(scope, receive, send)
            return

        if scope_type == "websocket":
            await send({
                "type": "websocket.close",
                "code": 4408,
            })
            return

        body = b'{"detail":"Rate limit exceeded; retry shortly."}'
        await send({
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"retry-after", str(retry_after).encode("ascii")),
            ],
        })
        await send({
            "type": "http.response.body",
            "body": body,
            "more_body": False,
        })

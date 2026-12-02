import pytest

from app.middleware.rate_limit import RateLimitMiddleware


def _scope(scope_type="http", path="/api/v1/auth/login", ip="192.0.2.1"):
    return {
        "type": scope_type,
        "path": path,
        "method": "POST",
        "client": (ip, 12345),
    }


async def _receive():
    return {"type": "http.request", "body": b"", "more_body": False}


@pytest.mark.anyio
async def test_auth_rate_limit_returns_429_and_retry_after():
    responses = []
    calls = []

    async def app(scope, receive, send):
        calls.append(scope)
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [],
        })
        await send({
            "type": "http.response.body",
            "body": b"ok",
            "more_body": False,
        })

    async def send(message):
        responses.append(message)

    now = [10.0]
    middleware = RateLimitMiddleware(
        app,
        default_limit=3,
        auth_limit=1,
        voice_limit=2,
        clock=lambda: now[0],
    )

    await middleware(_scope(), _receive, send)
    await middleware(_scope(), _receive, send)

    assert len(calls) == 1
    response_start = next(
        message
        for message in responses
        if message["type"] == "http.response.start"
        and message["status"] == 429
    )
    assert (b"retry-after", b"60") in response_start["headers"]

    now[0] += 60
    await middleware(_scope(), _receive, send)
    assert len(calls) == 2


@pytest.mark.anyio
async def test_websocket_rate_limit_closes_before_app_accepts():
    sent = []
    calls = []

    async def app(scope, receive, send):
        calls.append(scope)

    async def send(message):
        sent.append(message)

    middleware = RateLimitMiddleware(
        app,
        default_limit=1,
        auth_limit=1,
        voice_limit=1,
    )
    scope = _scope(
        scope_type="websocket",
        path="/api/v1/voice/live",
    )

    await middleware(scope, _receive, send)
    await middleware(scope, _receive, send)

    assert len(calls) == 1
    assert sent[-1] == {
        "type": "websocket.close",
        "code": 4408,
    }


@pytest.mark.anyio
async def test_rate_limits_are_isolated_by_client_and_exempt_health_checks():
    calls = []

    async def app(scope, receive, send):
        calls.append(scope)

    async def send(message):
        return None

    middleware = RateLimitMiddleware(
        app,
        default_limit=1,
        auth_limit=1,
        voice_limit=1,
    )
    await middleware(_scope(path="/api/v1/profile"), _receive, send)
    await middleware(
        _scope(path="/api/v1/profile", ip="192.0.2.2"),
        _receive,
        send,
    )
    await middleware(
        _scope(path="/health", ip="192.0.2.1"),
        _receive,
        send,
    )

    assert len(calls) == 3

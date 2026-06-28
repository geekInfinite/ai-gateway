"""
Simple in-memory rate limiting middleware.

限流的目的：
- 防止误操作或恶意请求把模型额度打爆。
- 保护服务在高并发下不被拖垮。
- 给每个调用方一个基本公平的请求额度。

当前实现是“单进程内存限流”，适合学习和本地开发：
- 按 API Key 或客户端 IP 作为调用方身份。
- 每分钟最多允许 N 次请求。

局限：
- 多进程 / 多机器部署时，各进程的内存不共享。
- 服务重启后计数会清空。

生产环境通常会改成 Redis 计数。
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable

from fastapi import Request, status
from fastapi.responses import JSONResponse, Response

from app.core.config import get_settings


class InMemoryRateLimitMiddleware:
    """基于滑动窗口的简单限流中间件。"""

    def __init__(self, app, window_seconds: int = 60) -> None:
        self.app = app
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def __call__(
        self,
        scope,
        receive: Callable[..., Awaitable],
        send: Callable[..., Awaitable],
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        settings = get_settings()

        # Read-only requests do not spend model quota; keep the UI refresh path unthrottled.
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return

        # Allow local development to disable rate limiting with RATE_LIMIT_PER_MINUTE=0.
        if settings.rate_limit_per_minute <= 0:
            await self.app(scope, receive, send)
            return

        # Skip docs, health checks, and frontend assets so local debugging stays smooth.
        if request.url.path in {settings.docs_url, settings.redoc_url, "/openapi.json"}:
            await self.app(scope, receive, send)
            return
        if request.url.path in {"/", "/favicon.ico"} or request.url.path.startswith("/static/"):
            await self.app(scope, receive, send)
            return
        if request.url.path.endswith("/health"):
            await self.app(scope, receive, send)
            return

        caller = request.headers.get("X-API-Key")
        if not caller:
            caller = request.client.host if request.client else "unknown"

        now = time.time()
        bucket = self._hits[caller]

        # 清理窗口外的历史请求。
        while bucket and bucket[0] <= now - self.window_seconds:
            bucket.popleft()

        if len(bucket) >= settings.rate_limit_per_minute:
            response = JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": {
                        "code": "rate_limit_exceeded",
                        "message": f"请求过于频繁，每分钟最多 {settings.rate_limit_per_minute} 次。",
                    }
                },
            )
            await response(scope, receive, send)
            return

        bucket.append(now)
        await self.app(scope, receive, send)

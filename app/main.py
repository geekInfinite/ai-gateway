"""
FastAPI application entrypoint.

启动命令：
    uvicorn app.main:app --reload

设计原则：
- main.py 只负责创建应用、注册路由、注册异常处理。
- 具体业务逻辑放到 services。
- 请求/响应结构放到 schemas。
- 配置和错误处理放到 core。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import AppError, app_error_handler, unhandled_error_handler
from app.core.rate_limit import InMemoryRateLimitMiddleware
from app.db.session import init_db


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例。

    使用工厂函数 create_app 的好处：
    - 测试时可以创建独立 app。
    - 后续添加中间件、生命周期事件更清晰。
    - main.py 顶层逻辑保持简洁。
    """

    settings = get_settings()
    init_db()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url=settings.docs_url,
        redoc_url=settings.redoc_url,
    )

    app.include_router(api_router, prefix=settings.api_prefix)
    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=static_dir), name="static")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(static_dir / "index.html")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        return Response(status_code=204)

    app.add_middleware(InMemoryRateLimitMiddleware)
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)

    return app


app = create_app()

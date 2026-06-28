"""Health check routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas import AppConfigResponse, HealthResponse


router = APIRouter(tags=["health"])


@router.get("/config", response_model=AppConfigResponse)
def app_config() -> AppConfigResponse:
    """返回前端需要的公开运行配置。"""

    settings = get_settings()
    return AppConfigResponse(
        chat_response_mode=settings.chat_response_mode,
        enable_chat_tools=settings.enable_chat_tools,
    )


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """健康检查接口。

    用途：
    - 本地确认服务是否启动。
    - 部署后给负载均衡、监控系统探活。
    - 后续也可以扩展数据库、缓存、模型供应商连通性检查。
    """

    settings = get_settings()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(timezone.utc),
    )

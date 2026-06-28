"""API router aggregation.

所有业务路由都在这里统一 include。
后续新增 tools、日志查询、prompt 管理时，只需要新增 route module 并在这里注册。
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import chat, conversations, extract, health, logs, tools, uploads


api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(conversations.router)
api_router.include_router(chat.router)
api_router.include_router(extract.router)
api_router.include_router(tools.router)
api_router.include_router(uploads.router)
api_router.include_router(logs.router)

"""Request log routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.core.auth import require_api_key
from app.core.request_logger import read_request_logs
from app.schemas import RequestLogResponse


router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("/requests", response_model=RequestLogResponse)
def list_request_logs(
    limit: int = Query(default=50, ge=1, le=200, description="最多返回多少条日志"),
    _: str = Depends(require_api_key),
) -> RequestLogResponse:
    """查看最近的模型调用日志。

    学习阶段直接从 JSONL 文件读取。
    生产环境一般会接数据库或日志检索系统。
    """

    return RequestLogResponse(items=read_request_logs(limit=limit))

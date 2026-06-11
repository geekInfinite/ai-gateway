"""
统一错误模型和异常处理。

专业后端通常不会把 Python 异常原样返回给调用方，而是返回稳定结构：

{
  "error": {
    "code": "extract_failed",
    "message": "结构化抽取失败",
    "details": {...}
  }
}

这样前端、测试脚本、日志系统都能稳定解析错误。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    """返回给调用方的错误详情。"""

    code: str = Field(..., description="机器可读错误码")
    message: str = Field(..., description="人类可读错误信息")
    details: Optional[Dict[str, Any]] = Field(default=None, description="可选调试信息")


class ErrorResponse(BaseModel):
    """统一错误响应格式。"""

    error: ErrorBody


class AppError(Exception):
    """业务异常基类。

    service 层可以抛出 AppError，API 层通过统一 handler 转成 HTTP 响应。
    这样业务代码不用到处 import HTTPException，保持和 Web 框架解耦。
    """

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        super().__init__(message)


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    """把业务异常转换成统一 JSON 响应。"""

    payload = ErrorResponse(
        error=ErrorBody(
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=payload.model_dump(exclude_none=True),
    )


async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    """兜底异常处理。

    生产环境一般不应该把内部异常细节直接暴露给用户。
    当前学习阶段也先保持克制：返回统一错误码，详细堆栈交给服务端日志。
    """

    payload = ErrorResponse(
        error=ErrorBody(
            code="internal_server_error",
            message="服务内部错误，请稍后重试。",
        )
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=payload.model_dump(exclude_none=True),
    )

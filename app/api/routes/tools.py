"""Tool routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.core.auth import require_api_key
from app.schemas import ToolCallRequest, ToolCallResponse, ToolListResponse, WeatherResponse
from app.services.tool_service import execute_tool, list_available_tools, weather_or_mock


router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("", response_model=ToolListResponse)
def list_tools(_: str = Depends(require_api_key)) -> ToolListResponse:
    """列出当前可用工具。

    这里会返回两类工具：
    - internal：当前 Python 项目里直接实现的函数。
    - mcp：从 MCP server 动态发现的工具。

    学习建议：
    1. 先确认 internal 工具出现。
    2. 配置 MCP_SERVERS_JSON 后，再观察 mcp 工具是否出现。
    """

    return list_available_tools()


@router.post("/call", response_model=ToolCallResponse)
def call_tool(
    request: ToolCallRequest,
    caller_id: str = Depends(require_api_key),
) -> ToolCallResponse:
    """直接调用工具。

    这个接口绕过模型，适合调试工具本身。

    例如：
        {
          "name": "weather_or_mock",
          "arguments": {"city": "杭州"}
        }
    """

    return execute_tool(request.name, request.arguments, caller_id=caller_id)


@router.get("/weather_or_mock", response_model=WeatherResponse)
def get_weather_or_mock(
    city: str = Query(..., description="城市名称，例如杭州"),
    _: str = Depends(require_api_key),
) -> WeatherResponse:
    """天气工具接口。

    这个接口既可以单独测试，也会被 /chat/with-tools 的后端流程调用。
    """

    return weather_or_mock(city)

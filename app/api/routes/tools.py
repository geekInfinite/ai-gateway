"""Tool routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.core.auth import require_api_key
from app.schemas import WeatherResponse
from app.services.tool_service import weather_or_mock


router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("/weather_or_mock", response_model=WeatherResponse)
def get_weather_or_mock(
    city: str = Query(..., description="城市名称，例如杭州"),
    _: str = Depends(require_api_key),
) -> WeatherResponse:
    """天气工具接口。

    这个接口既可以单独测试，也会被 /chat/with-tools 的后端流程调用。
    """

    return weather_or_mock(city)

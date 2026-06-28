"""Chat routes."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.core.auth import require_api_key
from app.schemas import ChatRequest, ChatResponse, ChatWithToolsResponse
from app.services.chat_service import chat as run_chat
from app.services.chat_service import stream_chat as run_stream_chat
from app.services.tool_service import chat_with_tools as run_chat_with_tools


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat(request: ChatRequest, caller_id: str = Depends(require_api_key)) -> ChatResponse:
    """普通对话接口。

    返回完整 answer，便于用 Swagger、Postman 或脚本快速测试模型调用。
    """

    return run_chat(request, caller_id=caller_id)


@router.post("/stream")
def chat_stream(request: ChatRequest, caller_id: str = Depends(require_api_key)) -> StreamingResponse:
    """SSE 流式对话接口。

    SSE 格式要求每条消息形如：
        data: {"delta": "你好"}\n\n

    前端或测试脚本可以边接收边展示，用户体验比等待完整响应更好。
    """

    def event_generator():
        for event in run_stream_chat(request, caller_id=caller_id):
            event_name = str(event.get("event", "delta"))
            if event_name == "done":
                payload = json.dumps({key: value for key, value in event.items() if key != "event"}, ensure_ascii=False)
                yield f"event: done\ndata: {payload}\n\n"
                continue

            payload = json.dumps({"delta": event.get("delta", "")}, ensure_ascii=False)
            yield f"data: {payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
    )


@router.post("/with-tools", response_model=ChatWithToolsResponse)
def chat_with_tools(
    request: ChatRequest,
    caller_id: str = Depends(require_api_key),
) -> ChatWithToolsResponse:
    """带工具调用的聊天接口。

    适合测试 function calling：
    - 用户问“杭州天气怎么样”
    - 模型决定调用 weather_or_mock
    - 后端执行 mock 工具
    - 模型基于工具结果组织最终回答
    """

    return run_chat_with_tools(request, caller_id=caller_id)

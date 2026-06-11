"""Chat routes."""

from __future__ import annotations

import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.schemas import ChatRequest, ChatResponse
from app.services.chat_service import chat as run_chat
from app.services.chat_service import stream_chat as run_stream_chat


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    """普通对话接口。

    返回完整 answer，便于用 Swagger、Postman 或脚本快速测试模型调用。
    """

    return run_chat(request)


@router.post("/stream")
def chat_stream(request: ChatRequest) -> StreamingResponse:
    """SSE 流式对话接口。

    SSE 格式要求每条消息形如：
        data: {"delta": "你好"}\n\n

    前端或测试脚本可以边接收边展示，用户体验比等待完整响应更好。
    """

    def event_generator():
        for chunk in run_stream_chat(request):
            # 用 JSON 包一层，避免 chunk 里出现换行等字符时破坏 SSE 格式。
            payload = json.dumps({"delta": chunk}, ensure_ascii=False)
            yield f"data: {payload}\n\n"

        # 显式发送结束事件，方便前端判断生成已完成。
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
    )

"""
Chat service.

service 层负责业务流程：
- 组装 messages。
- 调用 LLMClient。
- 返回稳定响应对象。

路由层只负责 HTTP 请求/响应，模型调用细节放在 service 层。
这样后续你加日志、重试、限流、费用统计时，不需要把路由函数写得很重。
"""

from __future__ import annotations

from collections.abc import Iterator

from app.schemas import ChatRequest, ChatResponse
from llm_client import LLMClient


def chat(request: ChatRequest) -> ChatResponse:
    """普通非流式对话。

    非流式接口会等待模型完整生成后一次性返回。
    适合短问答、结构化任务、后台批处理。
    """

    client = LLMClient(
        provider=request.provider,
        model=request.model,
        timeout=request.timeout,
    )
    messages = LLMClient.build_messages(
        user_prompt=request.message,
        system_prompt=request.system_prompt,
        history=[item.model_dump() for item in request.history],
    )
    answer = client.chat(
        messages=messages,
        temperature=request.temperature,
        max_tokens=request.max_tokens,
    )
    return ChatResponse(
        answer=answer,
        provider=request.provider,
        model=request.model or client.model,
    )


def stream_chat(request: ChatRequest) -> Iterator[str]:
    """流式对话。

    这个函数只负责把 LLMClient 的 token/chunk 继续 yield 出去。
    HTTP 层会把这些 chunk 包装成 SSE 格式。
    """

    client = LLMClient(
        provider=request.provider,
        model=request.model,
        timeout=request.timeout,
    )
    messages = LLMClient.build_messages(
        user_prompt=request.message,
        system_prompt=request.system_prompt,
        history=[item.model_dump() for item in request.history],
    )
    yield from client.stream_chat(
        messages=messages,
        temperature=request.temperature,
        max_tokens=request.max_tokens,
    )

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
import time

from app.core.request_logger import log_model_request
from app.llm.pricing import messages_to_text, usage_from_openai_response
from app.schemas import ChatRequest, ChatResponse
from llm_client import LLMClient


def chat(request: ChatRequest, caller_id: str = "unknown") -> ChatResponse:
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
    started = time.perf_counter()
    call_params = {
        "model": request.model or client.model,
        "messages": messages,
        "temperature": request.temperature,
    }
    if request.max_tokens is not None:
        call_params["max_tokens"] = request.max_tokens

    response = client.client.chat.completions.create(**call_params)
    answer = response.choices[0].message.content or ""
    usage = usage_from_openai_response(
        response,
        fallback_prompt=messages_to_text(messages),
        fallback_completion=answer,
    )
    latency_ms = int((time.perf_counter() - started) * 1000)
    log_record = log_model_request(
        endpoint="/chat",
        provider=request.provider,
        model=request.model or client.model,
        latency_ms=latency_ms,
        usage=usage,
        status="success",
        caller_id=caller_id,
    )
    return ChatResponse(
        answer=answer,
        provider=request.provider,
        model=request.model or client.model,
        usage=log_record,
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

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
from app.db.session import session_scope
from app.llm.pricing import messages_to_text, usage_from_openai_response
from app.schemas import ChatRequest, ChatResponse
from app.services import conversation_service
from app.services.context_service import build_messages_from_history
from llm_client import LLMClient


def chat(request: ChatRequest, caller_id: str = "unknown") -> ChatResponse:
    """普通非流式对话。

    非流式接口会等待模型完整生成后一次性返回。
    适合短问答、结构化任务、后台批处理。
    """

    started = time.perf_counter()

    with session_scope() as db:
        # 1. 获取或创建会话。caller_id 当前来自 API Key，后续可替换为真实 user_id。
        conversation = conversation_service.get_or_create_conversation(
            db,
            conversation_id=request.conversation_id,
            user_id=caller_id,
            first_message=request.message,
        )

        # 2. 先保存用户消息，再从数据库构造上下文。
        # 这样后端成为历史记录的唯一可信来源，前端不需要每次手动传 history。
        conversation_service.append_user_message(
            db,
            conversation_id=conversation.id,
            content=request.message,
        )
        db_messages = conversation_service.list_messages(
            db,
            conversation_id=conversation.id,
            user_id=caller_id,
        )
        messages = build_messages_from_history(
            system_prompt=request.system_prompt,
            db_messages=db_messages,
            request_history=request.history,
        )

        client = LLMClient(
            provider=request.provider,
            model=request.model,
            timeout=request.timeout,
        )
        model = request.model or client.model
        call_params = {
            "model": model,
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

        # 3. 保存助手消息，并把 token 用量落到消息表，方便后续按会话统计成本。
        assistant_message = conversation_service.append_assistant_message(
            db,
            conversation_id=conversation.id,
            content=answer,
            provider=request.provider,
            model=model,
            usage=usage,
        )

        latency_ms = int((time.perf_counter() - started) * 1000)
        log_record = log_model_request(
            endpoint="/chat",
            provider=request.provider,
            model=model,
            latency_ms=latency_ms,
            usage=usage,
            status="success",
            caller_id=caller_id,
            extra={"conversation_id": conversation.id, "message_id": assistant_message.id},
        )
        return ChatResponse(
            conversation_id=conversation.id,
            message_id=assistant_message.id,
            answer=answer,
            provider=request.provider,
            model=model,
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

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
from app.llm.pricing import estimate_usage, messages_to_text, usage_from_openai_response
from app.schemas import ChatRequest, ChatResponse
from app.services import conversation_service, upload_service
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
        upload_service.attach_uploads_to_conversation(
            db,
            file_ids=request.file_ids,
            user_id=caller_id,
            conversation_id=conversation.id,
        )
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
        attachment_context = upload_service.upload_context_for_model(
            db,
            file_ids=request.file_ids,
            user_id=caller_id,
        )
        if attachment_context:
            messages.append({"role": "system", "content": attachment_context})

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


def stream_chat(request: ChatRequest, caller_id: str = "unknown") -> Iterator[dict[str, object]]:
    """流式对话。

    流式接口边生成边 yield delta，同时在结束后保存完整助手消息。
    最后一条 done 事件会带回 conversation_id / message_id，供前端刷新会话状态。
    """

    started = time.perf_counter()

    with session_scope() as db:
        conversation = conversation_service.get_or_create_conversation(
            db,
            conversation_id=request.conversation_id,
            user_id=caller_id,
            first_message=request.message,
        )
        upload_service.attach_uploads_to_conversation(
            db,
            file_ids=request.file_ids,
            user_id=caller_id,
            conversation_id=conversation.id,
        )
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
        attachment_context = upload_service.upload_context_for_model(
            db,
            file_ids=request.file_ids,
            user_id=caller_id,
        )
        if attachment_context:
            messages.append({"role": "system", "content": attachment_context})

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
            "stream": True,
        }
        if request.max_tokens is not None:
            call_params["max_tokens"] = request.max_tokens

        answer_parts: list[str] = []
        stream = client.client.chat.completions.create(**call_params)
        for chunk in stream:
            delta = chunk.choices[0].delta.content
            if not delta:
                continue
            answer_parts.append(delta)
            yield {"event": "delta", "delta": delta}

        answer = "".join(answer_parts)
        usage = estimate_usage(
            prompt_text=messages_to_text(messages),
            completion_text=answer,
        )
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
            endpoint="/chat/stream",
            provider=request.provider,
            model=model,
            latency_ms=latency_ms,
            usage=usage,
            status="success",
            caller_id=caller_id,
            extra={"conversation_id": conversation.id, "message_id": assistant_message.id},
        )
        yield {
            "event": "done",
            "conversation_id": conversation.id,
            "message_id": assistant_message.id,
            "provider": request.provider,
            "model": model,
            "usage": log_record,
        }

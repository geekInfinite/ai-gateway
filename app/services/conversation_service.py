"""Conversation service.

这一层是“有状态会话”的业务入口：
- 路由层不用关心数据库表结构。
- chat/tool service 不直接操作 ORM，只调用这里的业务函数。
"""

from __future__ import annotations

from fastapi import status
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.models import Conversation, Message, ToolCall
from app.llm.pricing import TokenUsage
from app.repositories import conversation_repository, message_repository, tool_call_repository


def make_title_from_message(message: str) -> str:
    """用首轮用户输入生成默认标题。

    先用简单截断，便于学习和调试；后续可以升级为模型自动总结标题。
    """

    compact = " ".join(message.strip().split())
    if not compact:
        return "新会话"
    return compact[:40]


def create_conversation(
    db: Session,
    *,
    user_id: str,
    title: str | None = None,
    metadata_json: dict | None = None,
) -> Conversation:
    """创建新会话。"""

    return conversation_repository.create(
        db,
        user_id=user_id,
        title=title or "新会话",
        metadata_json=metadata_json,
    )


def get_conversation(db: Session, *, conversation_id: str, user_id: str) -> Conversation:
    """获取会话，不存在时抛出稳定业务错误。"""

    conversation = conversation_repository.get(db, conversation_id=conversation_id, user_id=user_id)
    if conversation is None:
        raise AppError(
            code="conversation_not_found",
            message=f"会话不存在或无权访问: {conversation_id}",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return conversation


def get_or_create_conversation(
    db: Session,
    *,
    conversation_id: str | None,
    user_id: str,
    first_message: str,
) -> Conversation:
    """根据 conversation_id 获取会话；不传时自动创建。

    这是企业 Agent 会话的关键入口：
    client 可以只传 message，后端返回一个 conversation_id；
    下一轮再带 conversation_id，后端就能自动拼接历史。
    """

    if conversation_id:
        return get_conversation(db, conversation_id=conversation_id, user_id=user_id)

    return create_conversation(
        db,
        user_id=user_id,
        title=make_title_from_message(first_message),
    )


def list_conversations(db: Session, *, user_id: str, limit: int = 50, offset: int = 0) -> list[Conversation]:
    """查询当前调用方的会话列表。"""

    return conversation_repository.list_by_user(db, user_id=user_id, limit=limit, offset=offset)


def delete_conversation(db: Session, *, conversation_id: str, user_id: str) -> Conversation:
    """软删除会话。"""

    conversation = get_conversation(db, conversation_id=conversation_id, user_id=user_id)
    return conversation_repository.mark_deleted(db, conversation)


def append_user_message(db: Session, *, conversation_id: str, content: str) -> Message:
    """保存用户消息，并刷新会话更新时间。"""

    message = message_repository.create(
        db,
        conversation_id=conversation_id,
        role="user",
        content=content,
    )
    conversation = db.get(Conversation, conversation_id)
    if conversation is not None:
        conversation_repository.touch(db, conversation)
    return message


def append_assistant_message(
    db: Session,
    *,
    conversation_id: str,
    content: str,
    provider: str,
    model: str,
    usage: TokenUsage | None = None,
    metadata_json: dict | None = None,
) -> Message:
    """保存助手最终回复。

    usage 会落到消息表，便于后续做会话级成本统计。
    """

    message = message_repository.create(
        db,
        conversation_id=conversation_id,
        role="assistant",
        content=content,
        provider=provider,
        model=model,
        prompt_tokens=usage.prompt_tokens if usage else 0,
        completion_tokens=usage.completion_tokens if usage else 0,
        total_tokens=usage.total_tokens if usage else 0,
        metadata_json=metadata_json,
    )
    conversation = db.get(Conversation, conversation_id)
    if conversation is not None:
        conversation_repository.touch(db, conversation)
    return message


def append_tool_message(
    db: Session,
    *,
    conversation_id: str,
    content: str,
    metadata_json: dict | None = None,
) -> Message:
    """可选保存工具结果消息。

    第一阶段同时保存 tool_calls 审计和 tool 消息，方便从 /messages 观察完整链路。
    """

    return message_repository.create(
        db,
        conversation_id=conversation_id,
        role="tool",
        content=content,
        metadata_json=metadata_json,
    )


def list_messages(db: Session, *, conversation_id: str, user_id: str) -> list[Message]:
    """查询会话消息。"""

    get_conversation(db, conversation_id=conversation_id, user_id=user_id)
    return message_repository.list_by_conversation(db, conversation_id=conversation_id)


def append_tool_call(
    db: Session,
    *,
    conversation_id: str,
    tool_name: str,
    arguments_json: dict,
    result_json: dict,
    status: str,
    latency_ms: int,
    assistant_message_id: str | None = None,
    error_code: str | None = None,
) -> ToolCall:
    """保存工具调用审计。"""

    return tool_call_repository.create(
        db,
        conversation_id=conversation_id,
        assistant_message_id=assistant_message_id,
        tool_name=tool_name,
        arguments_json=arguments_json,
        result_json=result_json,
        status=status,
        latency_ms=latency_ms,
        error_code=error_code,
    )


def list_tool_calls(db: Session, *, conversation_id: str, user_id: str) -> list[ToolCall]:
    """查询会话工具调用审计。"""

    get_conversation(db, conversation_id=conversation_id, user_id=user_id)
    return tool_call_repository.list_by_conversation(db, conversation_id=conversation_id)

"""Build model context from persisted conversation messages."""

from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.db.models import Message
from app.schemas import ChatMessage


def _message_to_openai_dict(message: Message) -> dict[str, Any]:
    """把数据库 Message 转成 OpenAI-compatible message。

    当前模型调用只需要 role/content。
    工具协议中的 tool_call_id 只用于单次工具调用链路，不从长期历史中恢复。
    """

    role = message.role
    if role == "tool":
        # 许多模型不接受长期历史里的 role=tool，除非前面紧挨着 assistant tool_calls。
        # 因此长期上下文中把工具结果压成普通 assistant 可读内容，避免协议顺序错误。
        return {"role": "assistant", "content": f"工具结果: {message.content}"}
    return {"role": role, "content": message.content}


def build_messages_from_history(
    *,
    system_prompt: str | None,
    db_messages: list[Message],
    request_history: list[ChatMessage] | None = None,
) -> list[dict[str, Any]]:
    """构造发给模型的 messages。

    顺序是：
    1. system prompt
    2. 兼容旧接口传入的 request.history
    3. 数据库中最近 N 条消息

    注意：chat service 会先把当前 user message 落库，所以 db_messages 已经包含本轮输入；
    这里不再额外追加 request.message，避免同一问题重复出现。
    """

    settings = get_settings()
    messages: list[dict[str, Any]] = []

    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})

    for item in request_history or []:
        messages.append(item.model_dump())

    recent_db_messages = db_messages[-settings.max_history_messages :]
    messages.extend(_message_to_openai_dict(message) for message in recent_db_messages)
    return messages

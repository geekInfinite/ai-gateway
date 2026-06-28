"""Tool-call audit repository."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ToolCall


def create(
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
    """写入一条工具调用审计记录。"""

    item = ToolCall(
        conversation_id=conversation_id,
        assistant_message_id=assistant_message_id,
        tool_name=tool_name,
        arguments_json=arguments_json,
        result_json=result_json,
        status=status,
        latency_ms=latency_ms,
        error_code=error_code,
    )
    db.add(item)
    db.flush()
    return item


def list_by_conversation(db: Session, *, conversation_id: str) -> list[ToolCall]:
    """读取某个会话下的工具调用审计记录。"""

    stmt = (
        select(ToolCall)
        .where(ToolCall.conversation_id == conversation_id)
        .order_by(ToolCall.created_at.asc(), ToolCall.id.asc())
    )
    return list(db.execute(stmt).scalars().all())

"""Conversation repository."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conversation, utc_now


def create(db: Session, *, user_id: str, title: str, metadata_json: dict | None = None) -> Conversation:
    """创建一条会话记录。"""

    conversation = Conversation(
        user_id=user_id,
        title=title,
        status="active",
        metadata_json=metadata_json or {},
    )
    db.add(conversation)
    db.flush()
    return conversation


def get(db: Session, *, conversation_id: str, user_id: str) -> Conversation | None:
    """按 ID 和用户查询会话。

    user_id 条件是权限隔离的雏形：调用方只能访问自己的会话。
    """

    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == user_id,
        Conversation.status != "deleted",
    )
    return db.execute(stmt).scalar_one_or_none()


def list_by_user(db: Session, *, user_id: str, limit: int = 50, offset: int = 0) -> list[Conversation]:
    """查询某个用户的会话列表，按最近更新时间倒序。"""

    stmt = (
        select(Conversation)
        .where(Conversation.user_id == user_id, Conversation.status != "deleted")
        .order_by(Conversation.updated_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


def touch(db: Session, conversation: Conversation) -> Conversation:
    """更新会话的 updated_at，用于列表排序。"""

    conversation.updated_at = utc_now()
    db.add(conversation)
    db.flush()
    return conversation


def mark_deleted(db: Session, conversation: Conversation) -> Conversation:
    """软删除会话。

    学习项目先保留数据，避免误删后无法观察历史；生产环境可按合规要求做硬删除。
    """

    conversation.status = "deleted"
    conversation.updated_at = utc_now()
    db.add(conversation)
    db.flush()
    return conversation

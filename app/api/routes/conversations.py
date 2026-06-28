"""Conversation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.auth import require_api_key
from app.db.session import get_db
from app.schemas import (
    ConversationCreateRequest,
    ConversationListResponse,
    ConversationResponse,
    MessageListResponse,
    ToolCallAuditListResponse,
)
from app.services import conversation_service


router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    request: ConversationCreateRequest,
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """创建一个空会话。

    大多数聊天场景可以不先调用它，直接 POST /chat 让后端自动创建。
    这个接口适合前端先创建会话列表项，再逐步追加消息。
    """

    conversation = conversation_service.create_conversation(
        db,
        user_id=caller_id,
        title=request.title,
        metadata_json=request.metadata_json,
    )
    db.commit()
    return ConversationResponse.model_validate(conversation)


@router.get("", response_model=ConversationListResponse)
def list_conversations(
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ConversationListResponse:
    """查询当前调用方的会话列表。"""

    items = conversation_service.list_conversations(db, user_id=caller_id, limit=limit, offset=offset)
    return ConversationListResponse(items=[ConversationResponse.model_validate(item) for item in items])


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: str,
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """查询单个会话元数据。"""

    conversation = conversation_service.get_conversation(db, conversation_id=conversation_id, user_id=caller_id)
    return ConversationResponse.model_validate(conversation)


@router.get("/{conversation_id}/messages", response_model=MessageListResponse)
def list_messages(
    conversation_id: str,
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
) -> MessageListResponse:
    """查询某个会话的完整消息历史。"""

    items = conversation_service.list_messages(db, conversation_id=conversation_id, user_id=caller_id)
    return MessageListResponse(items=items)


@router.get("/{conversation_id}/tool-calls", response_model=ToolCallAuditListResponse)
def list_tool_calls(
    conversation_id: str,
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
) -> ToolCallAuditListResponse:
    """查询某个会话的工具调用审计记录。"""

    items = conversation_service.list_tool_calls(db, conversation_id=conversation_id, user_id=caller_id)
    return ToolCallAuditListResponse(items=items)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: str,
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
) -> Response:
    """软删除会话。"""

    conversation_service.delete_conversation(db, conversation_id=conversation_id, user_id=caller_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

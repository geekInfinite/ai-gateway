"""Upload routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.auth import require_api_key
from app.db.session import get_db
from app.schemas import UploadedFileListResponse, UploadedFileResponse
from app.services import upload_service


router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post("", response_model=UploadedFileResponse, status_code=status.HTTP_201_CREATED)
def upload_file(
    file: UploadFile = File(..., description="用户主动选择上传的文件"),
    conversation_id: str | None = Form(default=None, description="可选：把文件关联到指定会话"),
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
) -> UploadedFileResponse:
    """上传文件到服务端受控目录。

    前端/浏览器不会把用户本机真实路径传给后端；后端只接收文件内容。
    保存成功后返回 file_id，后续聊天请求通过 file_ids 引用文件。
    """

    record = upload_service.save_upload(
        db,
        user_id=caller_id,
        conversation_id=conversation_id,
        file_obj=file.file,
        filename=file.filename or "upload.bin",
        content_type=file.content_type,
    )
    db.commit()
    return UploadedFileResponse.model_validate(record)


@router.get("", response_model=UploadedFileListResponse)
def list_uploads(
    conversation_id: str | None = Query(default=None, description="可选：只看某个会话关联的上传"),
    limit: int = Query(default=50, ge=1, le=200),
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
) -> UploadedFileListResponse:
    """列出当前调用方上传过的文件元数据。"""

    items = upload_service.list_uploads(
        db,
        user_id=caller_id,
        conversation_id=conversation_id,
        limit=limit,
    )
    return UploadedFileListResponse(items=[UploadedFileResponse.model_validate(item) for item in items])


@router.get("/{file_id}", response_model=UploadedFileResponse)
def get_upload(
    file_id: str,
    caller_id: str = Depends(require_api_key),
    db: Session = Depends(get_db),
) -> UploadedFileResponse:
    """读取单个上传文件的元数据，不返回文件内容。"""

    record = upload_service.get_upload(db, file_id=file_id, user_id=caller_id)
    return UploadedFileResponse.model_validate(record)
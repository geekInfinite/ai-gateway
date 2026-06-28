"""Upload service.

这个模块把“浏览器上传的文件”收进服务端受控目录，并记录数据库元数据。

设计边界：
- 浏览器只能上传用户主动选择的文件，不能把用户电脑任意路径交给后端读取。
- 后端只保存到 UPLOAD_ROOT 下，工具后续也只通过 file_id 读取这些受控文件。
- 数据库保存相对路径，不把服务端绝对路径暴露给前端或模型。
"""

from __future__ import annotations

import csv
import mimetypes
import re
from io import StringIO
from pathlib import Path
from typing import BinaryIO

from fastapi import status
from docx import Document
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import UploadedFile, new_id
from app.services import conversation_service

# 每次从上传流读取 1MB。这样即使上传文件比较大，也不需要一次性读入内存。
CHUNK_SIZE = 1024 * 1024
PDF_MIME_TYPE = "application/pdf"
DOCX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def upload_root() -> Path:
    """返回上传文件保存根目录，并确保目录存在。

    如果配置的是相对路径，例如 data/uploads，就以当前项目运行目录为基准。
    这里返回 resolve() 后的绝对路径，方便后续做路径边界校验。
    """

    root = Path(get_settings().upload_root)
    if not root.is_absolute():
        root = Path.cwd() / root
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def safe_filename(filename: str) -> str:
    """把用户上传的文件名清洗成适合保存的普通文件名。

    用户文件名只能用于展示和生成后端文件名的一部分，不能直接当路径使用。
    例如浏览器或恶意客户端传入 ../../secret.txt，也会被压成 harmless 名称。
    """

    name = Path(filename or "upload.bin").name.strip() or "upload.bin"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:120]


def normalize_content_type(filename: str, content_type: str | None) -> str:
    """规范化上传文件类型。

    浏览器、操作系统或测试脚本有时会把 PDF/DOCX/CSV 传成 application/octet-stream。
    这里优先尊重客户端传来的明确 MIME；如果它为空或过于笼统，就按文件扩展名兜底推断。
    """

    candidate = (content_type or "").split(";", 1)[0].strip().lower()
    if candidate and candidate != "application/octet-stream":
        return candidate

    guessed_type, _ = mimetypes.guess_type(filename or "")
    return guessed_type or candidate or "application/octet-stream"


def ensure_file_inside_upload_root(path: Path) -> Path:
    """确认最终文件路径仍在 UPLOAD_ROOT 内。

    这是上传/读取链路的关键安全检查：即使数据库相对路径被污染，读取前也会再次校验。
    """

    root = upload_root()
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise AppError(
            code="upload_path_outside_root",
            message="上传文件路径超出允许目录。",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    return resolved


def save_upload(
    db: Session,
    *,
    user_id: str,
    file_obj: BinaryIO,
    filename: str,
    content_type: str | None,
    conversation_id: str | None = None,
) -> UploadedFile:
    """保存一次上传，并返回数据库记录。

    参数里的 file_obj 来自 FastAPI UploadFile.file，是一个类文件对象。
    保存时会边读边累计大小，一旦超过 MAX_UPLOAD_BYTES 就中断并删除半成品。
    """

    settings = get_settings()
    normalized_type = normalize_content_type(filename, content_type)
    if settings.allowed_upload_mime_types and normalized_type not in settings.allowed_upload_mime_types:
        raise AppError(
            code="upload_type_not_allowed",
            message=f"不允许上传的文件类型: {normalized_type}",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if conversation_id:
        conversation_service.get_conversation(db, conversation_id=conversation_id, user_id=user_id)

    file_id = new_id("file")
    cleaned_name = safe_filename(filename)
    stored_filename = f"{file_id}_{cleaned_name}"

    # 按 user_id 分目录，便于以后做清理、配额统计，也避免所有文件堆在一个目录。
    user_dir = upload_root() / safe_filename(user_id)
    user_dir.mkdir(parents=True, exist_ok=True)
    target = ensure_file_inside_upload_root(user_dir / stored_filename)

    size = 0
    try:
        with target.open("wb") as out:
            while True:
                chunk = file_obj.read(CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise AppError(
                        code="upload_too_large",
                        message=f"文件超过大小限制: {settings.max_upload_bytes} bytes",
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    )
                out.write(chunk)
    except Exception:
        # 出错时清理半成品，避免留下无法通过数据库管理的孤儿文件。
        if target.exists():
            target.unlink()
        raise

    record = UploadedFile(
        id=file_id,
        user_id=user_id,
        conversation_id=conversation_id,
        original_filename=filename or cleaned_name,
        stored_filename=stored_filename,
        relative_path=str(target.relative_to(upload_root())),
        content_type=normalized_type,
        size_bytes=size,
    )
    db.add(record)
    db.flush()
    return record


def get_upload(db: Session, *, file_id: str, user_id: str) -> UploadedFile:
    """按 file_id 获取当前用户的上传文件，不存在则抛业务错误。"""

    stmt = select(UploadedFile).where(UploadedFile.id == file_id, UploadedFile.user_id == user_id)
    record = db.execute(stmt).scalar_one_or_none()
    if record is None:
        raise AppError(
            code="uploaded_file_not_found",
            message=f"上传文件不存在或无权访问: {file_id}",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return record


def list_uploads(
    db: Session,
    *,
    user_id: str,
    conversation_id: str | None = None,
    limit: int = 50,
) -> list[UploadedFile]:
    """列出当前用户上传文件，可选按会话过滤。"""

    stmt = select(UploadedFile).where(UploadedFile.user_id == user_id)
    if conversation_id:
        stmt = stmt.where(UploadedFile.conversation_id == conversation_id)
    stmt = stmt.order_by(UploadedFile.created_at.desc()).limit(limit)
    return list(db.execute(stmt).scalars().all())


def attach_uploads_to_conversation(
    db: Session,
    *,
    file_ids: list[str],
    user_id: str,
    conversation_id: str,
) -> None:
    """把本轮上传文件关联到最终会话。

    用户通常会先上传附件，再发送第一条消息；此时会话可能还不存在。
    chat service 创建出 conversation_id 后调用这个函数，把附件和会话补齐关联。
    """

    for file_id in file_ids:
        record = get_upload(db, file_id=file_id, user_id=user_id)
        if record.conversation_id is None:
            record.conversation_id = conversation_id
        elif record.conversation_id != conversation_id:
            raise AppError(
                code="uploaded_file_conversation_mismatch",
                message=f"上传文件不属于当前会话: {file_id}",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

def uploaded_file_path(record: UploadedFile) -> Path:
    """把数据库中的相对路径恢复成绝对路径，并再次做边界校验。"""

    return ensure_file_inside_upload_root(upload_root() / record.relative_path)


def read_uploaded_text(db: Session, *, file_id: str, user_id: str, max_chars: int = 20_000) -> dict:
    """读取上传文本文件，供工具调用使用。

    图片、PDF、二进制文件不在这里强行解析。图片可以走 image_info 类工具；PDF/Office
    后续可以接专门解析器。这样每个能力边界比较清楚，也更容易做安全限制。
    """

    record = get_upload(db, file_id=file_id, user_id=user_id)
    if (
        not record.content_type.startswith("text/")
        and record.content_type != "application/json"
        and not record.original_filename.lower().endswith(".csv")
    ):
        raise AppError(
            code="uploaded_file_not_text",
            message=f"文件不是可直接读取的文本类型: {record.content_type}",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    path = uploaded_file_path(record)
    text = path.read_text(encoding="utf-8", errors="replace")
    truncated = len(text) > max_chars
    return {
        "file_id": record.id,
        "filename": record.original_filename,
        "content_type": record.content_type,
        "size_bytes": record.size_bytes,
        "content": text[:max_chars],
        "truncated": truncated,
    }



def truncate_text(text: str, max_chars: int) -> tuple[str, bool]:
    """按字符数截断工具返回内容，避免一次工具结果撑爆模型上下文。"""

    truncated = len(text) > max_chars
    return text[:max_chars], truncated


def ensure_uploaded_type(record: UploadedFile, *, mime_type: str, extension: str) -> None:
    """确认上传文件属于期望格式。

    同时检查 MIME 和扩展名，是为了兼容客户端 MIME 识别不准的情况；
    但仍然只允许当前格式进入对应解析器，避免误把任意二进制当文档解析。
    """

    if record.content_type == mime_type or record.original_filename.lower().endswith(extension):
        return
    raise AppError(
        code="uploaded_file_type_mismatch",
        message=f"文件类型不匹配，期望 {mime_type} 或 {extension}: {record.content_type}",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def extract_uploaded_pdf_text(
    db: Session,
    *,
    file_id: str,
    user_id: str,
    max_chars: int = 30_000,
) -> dict:
    """抽取 PDF 中的可复制文本。

    pypdf 适合读取“文本型 PDF”。如果 PDF 是扫描件图片，它通常抽不到正文；
    这种情况后续需要接 OCR 或 vision 模型，而不是在这里假装能识别图片文字。
    """

    record = get_upload(db, file_id=file_id, user_id=user_id)
    ensure_uploaded_type(record, mime_type=PDF_MIME_TYPE, extension=".pdf")

    path = uploaded_file_path(record)
    reader = PdfReader(str(path))
    page_texts = []
    for index, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        if page_text.strip():
            page_texts.append(f"[page {index}]\n{page_text.strip()}")

    content, truncated = truncate_text("\n\n".join(page_texts), max_chars)
    return {
        "file_id": record.id,
        "filename": record.original_filename,
        "content_type": record.content_type,
        "size_bytes": record.size_bytes,
        "page_count": len(reader.pages),
        "content": content,
        "truncated": truncated,
        "note": "扫描版 PDF 可能无法抽取文字，需要 OCR 或视觉模型。",
    }


def extract_uploaded_docx_text(
    db: Session,
    *,
    file_id: str,
    user_id: str,
    max_chars: int = 30_000,
) -> dict:
    """抽取 DOCX 的段落和表格文本。

    这里只支持现代 .docx。老式 .doc 是复合二进制格式，需要额外转换链路，
    不建议在当前 Web 上传流程里直接解析。
    """

    record = get_upload(db, file_id=file_id, user_id=user_id)
    ensure_uploaded_type(record, mime_type=DOCX_MIME_TYPE, extension=".docx")

    document = Document(str(uploaded_file_path(record)))
    parts = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    for table_index, table in enumerate(document.tables, start=1):
        parts.append(f"[table {table_index}]")
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            parts.append(" | ".join(cells))

    content, truncated = truncate_text("\n".join(parts), max_chars)
    return {
        "file_id": record.id,
        "filename": record.original_filename,
        "content_type": record.content_type,
        "size_bytes": record.size_bytes,
        "paragraph_count": len(document.paragraphs),
        "table_count": len(document.tables),
        "content": content,
        "truncated": truncated,
    }


def preview_uploaded_csv(
    db: Session,
    *,
    file_id: str,
    user_id: str,
    max_rows: int = 30,
    max_chars: int = 30_000,
) -> dict:
    """读取 CSV 的表头和前几行，便于模型先理解表结构。

    CSV 本质仍是文本，所以也可以用 read_uploaded_file 读取全文预览；
    这个工具额外把前 N 行解析成二维数组，更适合让模型做字段解释或数据概览。
    """

    record = get_upload(db, file_id=file_id, user_id=user_id)
    if record.content_type != "text/csv" and not record.original_filename.lower().endswith(".csv"):
        raise AppError(
            code="uploaded_file_not_csv",
            message=f"文件不是 CSV: {record.content_type}",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    raw_text = uploaded_file_path(record).read_text(encoding="utf-8-sig", errors="replace")
    reader = csv.reader(StringIO(raw_text))
    rows = []
    for row_index, row in enumerate(reader):
        if row_index >= max_rows + 1:
            break
        rows.append(row)

    header = rows[0] if rows else []
    preview_rows = rows[1:]
    content, truncated = truncate_text(raw_text, max_chars)
    return {
        "file_id": record.id,
        "filename": record.original_filename,
        "content_type": record.content_type,
        "size_bytes": record.size_bytes,
        "header": header,
        "rows": preview_rows,
        "preview_row_count": len(preview_rows),
        "content": content,
        "truncated": truncated,
    }

def upload_context_for_model(db: Session, *, file_ids: list[str], user_id: str) -> str:
    """生成给模型看的附件说明。

    这段说明不会直接塞入文件全文，只告诉模型“本轮有哪些 file_id 可用”。
    如果需要内容，模型应通过 read_uploaded_file 工具按需读取，避免无差别把大文件塞进上下文。
    """

    if not file_ids:
        return ""

    lines = [
        "本轮用户附带了以下上传文件。需要查看元数据或图片尺寸时调用 uploaded_file_info；"
        "读取 TXT/Markdown/JSON/CSV 文本时调用 read_uploaded_file；"
        "预览 CSV 表格结构时调用 preview_uploaded_csv；"
        "抽取 PDF 文本时调用 extract_pdf_text；"
        "抽取 DOCX 文本时调用 extract_docx_text。所有工具都只需要传 file_id："
    ]
    for file_id in file_ids:
        record = get_upload(db, file_id=file_id, user_id=user_id)
        lines.append(
            f"- file_id={record.id}, filename={record.original_filename}, "
            f"content_type={record.content_type}, size={record.size_bytes} bytes"
        )
    return "\n".join(lines)

def detect_image_size(data: bytes) -> tuple[int | None, int | None]:
    """从常见图片文件头中读取宽高。

    这里只解析 PNG/JPEG 的基础尺寸信息，不依赖 Pillow，避免为了元数据读取引入重依赖。
    如果后续要做图片内容理解，应接入支持 vision 的模型，而不是在这里解析像素语义。
    """

    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return width, height

    if data.startswith(b"\xff\xd8"):
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            block_length = int.from_bytes(data[index + 2 : index + 4], "big")
            if marker in {0xC0, 0xC2}:
                height = int.from_bytes(data[index + 5 : index + 7], "big")
                width = int.from_bytes(data[index + 7 : index + 9], "big")
                return width, height
            index += 2 + block_length
    return None, None


def uploaded_file_info(db: Session, *, file_id: str, user_id: str) -> dict:
    """返回上传文件元数据；如果是图片，额外返回宽高。"""

    record = get_upload(db, file_id=file_id, user_id=user_id)
    result = {
        "file_id": record.id,
        "filename": record.original_filename,
        "content_type": record.content_type,
        "size_bytes": record.size_bytes,
    }
    if record.content_type.startswith("image/"):
        data = uploaded_file_path(record).read_bytes()[:2_000_000]
        width, height = detect_image_size(data)
        result.update({"width": width, "height": height})
    return result

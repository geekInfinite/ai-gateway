"""Structured extraction routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.core.auth import require_api_key
from app.core.errors import AppError
from app.schemas import ExtractRequest, ExtractResponse
from app.services.extract_service import ExtractServiceError, extract_structured_data


router = APIRouter(prefix="/extract", tags=["extract"])


@router.post("", response_model=ExtractResponse)
def extract(
    request: ExtractRequest,
    caller_id: str = Depends(require_api_key),
) -> ExtractResponse:
    """结构化抽取接口。

    当前内置 schema_name=lead，用于销售线索抽取。
    后续新增简历、订单、合同等抽取结构时，只需要扩展 schemas 和 service 注册表。
    """

    try:
        return extract_structured_data(request, caller_id=caller_id)
    except ExtractServiceError as exc:
        raise AppError(
            code="extract_failed",
            message=str(exc),
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

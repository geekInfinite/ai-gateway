"""
JSONL request logging.

为什么用 JSONL：
- 一行一条 JSON，写入简单。
- 追加写很方便。
- 后续可以导入数据库、ClickHouse、ELK 或其他日志系统。

当前日志记录的是模型调用的“元数据”，不记录完整用户输入，避免隐私泄露。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from app.core.config import get_settings
from app.llm.pricing import TokenUsage, estimate_cost_usd


def log_model_request(
    *,
    endpoint: str,
    provider: str,
    model: str,
    latency_ms: int,
    usage: TokenUsage,
    status: str,
    caller_id: str = "unknown",
    error_code: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """写入一次模型请求日志。

    不记录原始 prompt 的原因：
    - prompt 可能包含隐私、手机号、合同内容等敏感信息。
    - 学习阶段先养成“日志最小化”的习惯。
    """

    settings = get_settings()
    path = Path(settings.request_log_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    record: Dict[str, Any] = {
        "request_id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "endpoint": endpoint,
        "caller_id": caller_id,
        "provider": provider,
        "model": model,
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
        "tokens_estimated": usage.estimated,
        "estimated_cost_usd": estimate_cost_usd(provider, model, usage),
        "latency_ms": latency_ms,
        "status": status,
    }
    if error_code:
        record["error_code"] = error_code
    if extra:
        record["extra"] = extra

    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")

    return record


def read_request_logs(limit: int = 50) -> List[Dict[str, Any]]:
    """读取最近 N 条请求日志。"""

    settings = get_settings()
    path = Path(settings.request_log_path)
    if not path.exists():
        return []

    lines = path.read_text(encoding="utf-8").splitlines()
    records: list[Dict[str, Any]] = []
    for line in lines[-limit:]:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            # 日志文件如果出现半行损坏，不影响整体读取。
            continue
    return records

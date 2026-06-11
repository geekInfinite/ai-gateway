"""
API Key authentication.

鉴权的目的：
- 不让任何人都能调用你的模型接口，避免 API Key 被间接滥用。
- 给后续“用户级限流、用户级日志、计费统计”留下调用方身份。

当前实现是学习阶段常见的 API Key 鉴权：
- 调用方在请求头中传 `X-API-Key: your-key`。
- 服务端把它和环境变量 `AI_GATEWAY_API_KEYS` 中配置的 key 对比。
- 如果 `AI_GATEWAY_API_KEYS` 为空，则认为是本地开发模式，暂时不启用鉴权。

生产环境通常会升级为：
- JWT / OAuth2
- 用户系统
- 密钥轮换
- 权限分级
"""

from __future__ import annotations

from fastapi import Header, status

from app.core.config import get_settings
from app.core.errors import AppError


def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    """校验调用方 API Key。

    FastAPI dependency 的特点：
    - 路由可以通过 Depends(require_api_key) 引用它。
    - 如果这里抛异常，路由函数不会继续执行。

    返回值 caller_id 用于日志和限流。
    学习阶段先直接使用 key 本身；生产环境不要把原始 key 写入日志。
    """

    settings = get_settings()

    # 开发模式：没有配置 AI_GATEWAY_API_KEYS 时，不强制鉴权。
    # 这样你可以直接用 Swagger 测试接口。
    if not settings.api_keys:
        return "dev-anonymous"

    if not x_api_key:
        raise AppError(
            code="missing_api_key",
            message="缺少请求头 X-API-Key。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    if x_api_key not in settings.api_keys:
        raise AppError(
            code="invalid_api_key",
            message="X-API-Key 无效。",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    # 不返回完整 key，避免后续日志泄露。
    return f"api-key:{x_api_key[:6]}..."

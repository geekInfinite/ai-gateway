"""
Token and cost estimation helpers.

真实模型响应里通常会带 usage：
- prompt_tokens
- completion_tokens
- total_tokens

但并不是所有供应商、所有流式场景都稳定返回 usage。
所以这里提供两层能力：
1. 有真实 usage 时，优先使用真实 usage。
2. 没有 usage 时，用字符数做一个粗略估算，方便学习和观察成本趋势。

注意：费用只是估算，真实账单以模型供应商后台为准。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class TokenUsage:
    """一次模型调用的 token 使用量。"""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated: bool = False


# 示例价格表：单位是“每 1000 token 的美元价格”。
# 学习阶段重点是理解成本统计流程，不追求价格绝对准确。
# 后续你可以按供应商官网更新这些配置。
MODEL_PRICING_USD_PER_1K: dict[tuple[str, str], tuple[float, float]] = {
    ("qwen", "qwen-plus"): (0.0004, 0.0012),
    ("deepseek", "deepseek-chat"): (0.00014, 0.00028),
    ("openai", "gpt-4.1-mini"): (0.0004, 0.0016),
}


def estimate_tokens_from_text(text: str) -> int:
    """用字符数粗略估算 token。

    这不是精确 tokenizer，只是学习阶段的近似值：
    - 英文中 1 token 大约 4 个字符。
    - 中文中 1 个汉字经常接近 1 token。

    为了保守一点，这里取 len(text) // 2。
    """

    return max(1, len(text) // 2)


def estimate_usage(prompt_text: str, completion_text: str) -> TokenUsage:
    """根据输入输出文本粗略估算 token。"""

    prompt_tokens = estimate_tokens_from_text(prompt_text)
    completion_tokens = estimate_tokens_from_text(completion_text)
    return TokenUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        estimated=True,
    )


def usage_from_openai_response(response: Any, fallback_prompt: str, fallback_completion: str) -> TokenUsage:
    """从 OpenAI-compatible 响应里读取 usage。

    如果响应没有 usage，就回退到字符估算。
    """

    usage = getattr(response, "usage", None)
    if usage is None:
        return estimate_usage(fallback_prompt, fallback_completion)

    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", 0) or (prompt_tokens + completion_tokens))

    return TokenUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        estimated=False,
    )


def estimate_cost_usd(provider: str, model: str, usage: TokenUsage) -> float:
    """估算本次调用费用。"""

    input_price, output_price = MODEL_PRICING_USD_PER_1K.get((provider, model), (0.0, 0.0))
    return round(
        usage.prompt_tokens / 1000 * input_price
        + usage.completion_tokens / 1000 * output_price,
        8,
    )


def messages_to_text(messages: list[Mapping[str, Any]]) -> str:
    """把 messages 拼成文本，用于估算 prompt token。"""

    parts: list[str] = []
    for message in messages:
        content = message.get("content")
        if content:
            parts.append(str(content))
    return "\n".join(parts)

"""
结构化抽取服务。

这个文件专门演示一个很重要的 AI 后端模式：

    原始文本
      -> 用 JSON Schema 告诉模型“请按这个格式输出”
      -> 得到模型返回的 JSON 字符串
      -> 用 Pydantic 再校验一次
      -> 返回程序可以信任的数据结构

核心思想：
- JSON Schema 是“给模型看的格式说明”。
- Pydantic 是“程序侧的兜底验证”。

为什么两层都需要？
- 只靠 prompt：模型可能忘记格式、夹杂解释文字、字段类型不对。
- 只靠 Pydantic：模型不知道你想要什么结构，输出会更不稳定。
- 两者一起用：先提高模型按格式输出的概率，再在程序侧挡住不合法结果。
"""

from __future__ import annotations

import json
import time
from typing import Dict, Type

from pydantic import BaseModel, ValidationError

from app.core.request_logger import log_model_request
from app.llm.pricing import messages_to_text, usage_from_openai_response
from app.schemas import ExtractRequest, ExtractResponse, LeadExtraction
from llm_client import LLMClient


# 这里是“抽取结构注册表”。
# key 是接口里传入的 schema_name，value 是对应的 Pydantic 模型。
#
# 后续你要支持简历抽取、订单抽取、合同条款抽取时，不需要重写流程，
# 只需要新增一个 Pydantic 模型，然后注册到这里。
EXTRACTION_SCHEMAS: Dict[str, Type[BaseModel]] = {
    "lead": LeadExtraction,
}


class ExtractServiceError(Exception):
    """结构化抽取服务的业务异常。

    这里先定义一个简单异常，方便上层 FastAPI 路由捕获后转换成 HTTP 400/500。
    学习阶段不要急着设计复杂异常体系，先让错误边界清晰即可。
    """


def get_extraction_model(schema_name: str) -> Type[BaseModel]:
    """根据 schema_name 获取对应的 Pydantic 模型。"""

    model = EXTRACTION_SCHEMAS.get(schema_name)
    if model is None:
        supported = ", ".join(sorted(EXTRACTION_SCHEMAS))
        raise ExtractServiceError(
            f"不支持的 schema_name: {schema_name}。当前支持: {supported}"
        )
    return model


def build_extract_messages(text: str, schema_model: Type[BaseModel]) -> list[dict[str, str]]:
    """构造结构化抽取 prompt。

    即使使用 response_format / JSON Schema，也建议保留清晰的 system prompt。
    原因：
    - response_format 更偏“格式约束”。
    - prompt 更偏“任务语义说明”。

    你可以把它们理解为：
    - prompt：告诉模型“你现在要做什么”。
    - JSON Schema：告诉模型“结果必须长什么样”。
    """

    schema_json = json.dumps(
        schema_model.model_json_schema(),
        ensure_ascii=False,
        indent=2,
    )

    system_prompt = (
        "你是一个严谨的信息抽取助手。"
        "你的任务是从用户提供的原始文本中抽取结构化信息。"
        "只抽取文本中明确出现或可以直接判断的信息，不要编造。"
        "如果某个字段缺失，请返回 null。"
        "最终必须返回 JSON，不要输出 Markdown，不要输出解释。"
    )

    user_prompt = (
        "请从下面的文本中抽取信息，并严格符合给定 JSON Schema。\n\n"
        f"JSON Schema:\n{schema_json}\n\n"
        f"原始文本:\n{text}"
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def build_response_format(schema_name: str, schema_model: Type[BaseModel]) -> dict:
    """构造 OpenAI Chat Completions 的 response_format 参数。

    response_format 和普通 prompt 约束的区别：

    1. 普通 prompt 约束：
       你在自然语言里写“请返回 JSON，不要解释”。
       这是一种软约束，模型大概率遵守，但不能保证。

    2. response_format:
       你通过 API 参数告诉模型服务端“我需要 JSON / JSON Schema 输出”。
       对支持该能力的模型来说，这是更强的格式约束。

    注意：
    - 不同 OpenAI-compatible 供应商对 json_schema 的支持程度可能不同。
    - 如果某个供应商不支持，可以降级为 prompt + {"type": "json_object"}，
      或只使用 prompt 约束，然后继续用 Pydantic 校验。
    """

    return {
        "type": "json_schema",
        "json_schema": {
            "name": f"{schema_name}_extraction",
            "strict": True,
            "schema": schema_model.model_json_schema(),
        },
    }


def validate_model_json(raw_json: str, schema_model: Type[BaseModel]) -> BaseModel:
    """用 Pydantic 校验模型返回的 JSON 字符串。

    为什么模型返回 JSON 后还要校验？

    因为“看起来像 JSON”不等于“业务可用”：
    - JSON 语法可能不合法，例如多了注释、少了引号。
    - 字段可能缺失。
    - 字段类型可能错误，例如 age 返回成 "二十八"。
    - 字段值可能越界，例如 age 返回 999。
    - 模型可能额外返回了你不想要的解释文本。

    Pydantic 的作用是把这些问题挡在程序边界外。
    """

    try:
        return schema_model.model_validate_json(raw_json)
    except ValidationError as exc:
        raise ExtractServiceError(
            "模型返回了 JSON，但没有通过 Pydantic 校验。"
            f"校验错误: {exc}"
        ) from exc
    except ValueError as exc:
        raise ExtractServiceError(
            "模型返回内容不是合法 JSON，无法解析。"
            f"原始内容: {raw_json}"
        ) from exc


def extract_structured_data(request: ExtractRequest, caller_id: str = "unknown") -> ExtractResponse:
    """执行一次结构化抽取。

    完整流程：
    1. 根据 schema_name 找到 Pydantic 模型。
    2. 从 Pydantic 模型生成 JSON Schema。
    3. 把 prompt + response_format 发给模型。
    4. 拿到模型返回的 JSON 字符串。
    5. 用 Pydantic 再校验一次。
    6. 返回校验后的结构化数据。

    为什么抽取任务默认 temperature=0？
    - 抽取不是创作，不需要发散。
    - 我们希望同样输入尽量得到同样输出。
    - 高 temperature 会增加字段名变化、格式漂移、编造信息的概率。
    """

    schema_model = get_extraction_model(request.schema_name)
    messages = build_extract_messages(request.text, schema_model)

    client = LLMClient(
        provider=request.provider,
        model=request.model,
    )

    started = time.perf_counter()
    response = client.client.chat.completions.create(
        model=request.model or client.model,
        messages=messages,
        temperature=request.temperature,
        # response_format 是更强的格式约束；
        # prompt 中也写了 JSON 要求，是为了兼容不同模型并增强任务语义。
        response_format=build_response_format(request.schema_name, schema_model),
    )
    raw_json = response.choices[0].message.content or ""

    validated = validate_model_json(raw_json, schema_model)
    usage = usage_from_openai_response(
        response,
        fallback_prompt=messages_to_text(messages),
        fallback_completion=raw_json,
    )
    latency_ms = int((time.perf_counter() - started) * 1000)
    log_model_request(
        endpoint="/extract",
        provider=request.provider,
        model=request.model or client.model,
        latency_ms=latency_ms,
        usage=usage,
        status="success",
        caller_id=caller_id,
        extra={"schema_name": request.schema_name},
    )

    return ExtractResponse(
        schema_name=request.schema_name,
        data=validated.model_dump(),
        raw_json=raw_json,
    )

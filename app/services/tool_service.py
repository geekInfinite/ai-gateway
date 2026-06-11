"""
Tool calling service.

工具调用的关键思想：
- 模型不直接执行工具。
- 模型只会“提出要调用哪个工具、参数是什么”。
- 后端负责真正执行 Python 函数 / 外部 API。
- 后端再把工具结果发回模型，让模型组织最终回答。

这个过程通常至少两次模型调用：
1. 第一次：让模型判断是否需要工具。
2. 第二次：把工具结果给模型，让模型生成最终答案。
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List

from fastapi import status

from app.core.errors import AppError
from app.core.request_logger import log_model_request
from app.llm.pricing import TokenUsage, messages_to_text, usage_from_openai_response
from app.schemas import ChatRequest, ChatWithToolsResponse, ToolCallStep, WeatherResponse
from llm_client import LLMClient


def weather_or_mock(city: str) -> WeatherResponse:
    """天气 mock 工具。

    学习 function calling 时先不要接真实三方 API。
    先用 mock 工具理解“模型 -> 后端工具 -> 模型”的闭环。
    """

    normalized = city.strip() or "未知城市"

    # 简单写几个固定城市，方便你观察工具参数是否正确传入。
    mock_data = {
        "杭州": ("多云", 26),
        "北京": ("晴", 31),
        "上海": ("小雨", 24),
        "深圳": ("雷阵雨", 29),
    }
    weather, temperature = mock_data.get(normalized, ("晴转多云", 25))
    return WeatherResponse(
        city=normalized,
        weather=weather,
        temperature_c=temperature,
        source="mock",
    )


def get_tool_definitions() -> list[dict[str, Any]]:
    """返回提供给模型的 tools 定义。

    这里的 JSON Schema 是“告诉模型怎么调用工具”：
    - name：工具名，模型会在 tool_call 里引用。
    - description：让模型知道什么时候该用这个工具。
    - parameters：工具参数结构。
    """

    return [
        {
            "type": "function",
            "function": {
                "name": "weather_or_mock",
                "description": "查询指定城市的天气。当前返回 mock 数据，用于演示工具调用。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "city": {
                            "type": "string",
                            "description": "城市名称，例如杭州、北京、上海",
                        }
                    },
                    "required": ["city"],
                    "additionalProperties": False,
                },
            },
        }
    ]


def execute_tool(tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """根据模型请求执行真实后端工具。"""

    if tool_name == "weather_or_mock":
        city = str(arguments.get("city", ""))
        return weather_or_mock(city).model_dump()

    raise AppError(
        code="unknown_tool",
        message=f"未知工具: {tool_name}",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def chat_with_tools(request: ChatRequest, caller_id: str = "unknown") -> ChatWithToolsResponse:
    """执行一次带工具调用的聊天。

    为了便于学习，这里把关键步骤写得比较展开：
    1. 构造 messages 和 tools。
    2. 第一次请求模型，让模型决定是否调用工具。
    3. 如果模型返回 tool_calls，则后端执行对应工具。
    4. 把工具结果作为 role=tool 的消息追加回上下文。
    5. 第二次请求模型，让模型生成最终回答。
    """

    started = time.perf_counter()
    client = LLMClient(
        provider=request.provider,
        model=request.model,
        timeout=request.timeout,
    )
    model = request.model or client.model

    messages: list[dict[str, Any]] = LLMClient.build_messages(
        user_prompt=request.message,
        system_prompt=request.system_prompt or "你是一个能在需要时调用工具的 AI 助手。",
        history=[item.model_dump() for item in request.history],
    )
    tools = get_tool_definitions()

    first_params = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": request.temperature,
    }
    if request.max_tokens is not None:
        first_params["max_tokens"] = request.max_tokens

    first_response = client.client.chat.completions.create(**first_params)
    first_message = first_response.choices[0].message
    tool_calls = first_message.tool_calls or []

    steps: List[ToolCallStep] = []

    if not tool_calls:
        answer = first_message.content or ""
        usage = usage_from_openai_response(
            first_response,
            fallback_prompt=messages_to_text(messages),
            fallback_completion=answer,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        log_record = log_model_request(
            endpoint="/chat/with-tools",
            provider=request.provider,
            model=model,
            latency_ms=latency_ms,
            usage=usage,
            status="success",
            caller_id=caller_id,
            extra={"tool_call_count": 0},
        )
        return ChatWithToolsResponse(
            answer=answer,
            provider=request.provider,
            model=model,
            usage=log_record,
            tool_calls=[],
        )

    # 把 assistant 的 tool_calls 也放回 messages。
    # 这是 OpenAI tools 协议要求的上下文顺序：
    # assistant(tool_calls) -> tool(result) -> assistant(final answer)
    messages.append(
        {
            "role": "assistant",
            "content": first_message.content,
            "tool_calls": [
                {
                    "id": call.id,
                    "type": call.type,
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in tool_calls
            ],
        }
    )

    for call in tool_calls:
        tool_name = call.function.name
        try:
            arguments = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError as exc:
            raise AppError(
                code="invalid_tool_arguments",
                message=f"模型生成的工具参数不是合法 JSON: {call.function.arguments}",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc

        result = execute_tool(tool_name, arguments)
        steps.append(
            ToolCallStep(
                tool_name=tool_name,
                arguments=arguments,
                result=result,
            )
        )

        messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(result, ensure_ascii=False),
            }
        )

    second_params = {
        "model": model,
        "messages": messages,
        "temperature": request.temperature,
    }
    if request.max_tokens is not None:
        second_params["max_tokens"] = request.max_tokens

    second_response = client.client.chat.completions.create(**second_params)
    answer = second_response.choices[0].message.content or ""

    # 两次模型调用都消耗 token，这里做合并统计。
    first_usage = usage_from_openai_response(
        first_response,
        fallback_prompt=messages_to_text(messages),
        fallback_completion=json.dumps([step.model_dump() for step in steps], ensure_ascii=False),
    )
    second_usage = usage_from_openai_response(
        second_response,
        fallback_prompt=messages_to_text(messages),
        fallback_completion=answer,
    )
    total_usage = TokenUsage(
        prompt_tokens=first_usage.prompt_tokens + second_usage.prompt_tokens,
        completion_tokens=first_usage.completion_tokens + second_usage.completion_tokens,
        total_tokens=first_usage.total_tokens + second_usage.total_tokens,
        estimated=first_usage.estimated or second_usage.estimated,
    )

    latency_ms = int((time.perf_counter() - started) * 1000)
    log_record = log_model_request(
        endpoint="/chat/with-tools",
        provider=request.provider,
        model=model,
        latency_ms=latency_ms,
        usage=total_usage,
        status="success",
        caller_id=caller_id,
        extra={"tool_call_count": len(steps)},
    )

    return ChatWithToolsResponse(
        answer=answer,
        provider=request.provider,
        model=model,
        usage=log_record,
        tool_calls=steps,
    )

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
from dataclasses import dataclass
from typing import Any, Callable, Dict, List

from fastapi import status

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.request_logger import log_model_request
from app.db.session import session_scope
from app.llm.pricing import TokenUsage, messages_to_text, usage_from_openai_response
from app.schemas import (
    ChatRequest,
    ChatWithToolsResponse,
    ToolCallResponse,
    ToolCallStep,
    ToolDefinitionResponse,
    ToolListResponse,
    WeatherResponse,
)
from app.services import conversation_service, upload_service
from app.services.context_service import build_messages_from_history
from app.tools.local_agent_tools import LOCAL_AGENT_TOOL_SPECS
from app.tools.mcp_stdio import MCPServerConfig, MCPStdioClient
from llm_client import LLMClient


@dataclass(frozen=True)
class InternalTool:
    """内部 Python 工具定义。

    内部工具是你自己写在后端里的函数，执行路径最短，也最好控制权限。
    """

    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[[Dict[str, Any], str], Dict[str, Any]]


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


def _weather_tool_handler(arguments: Dict[str, Any], caller_id: str = "unknown") -> Dict[str, Any]:
    """weather_or_mock 的工具执行适配器。"""

    city = str(arguments.get("city", ""))
    return weather_or_mock(city).model_dump()


def _uploaded_file_info_handler(arguments: Dict[str, Any], caller_id: str = "unknown") -> Dict[str, Any]:
    """读取当前调用方上传文件的安全元数据。"""

    file_id = str(arguments.get("file_id", ""))
    with session_scope() as db:
        return upload_service.uploaded_file_info(db, file_id=file_id, user_id=caller_id)


def _read_uploaded_file_handler(arguments: Dict[str, Any], caller_id: str = "unknown") -> Dict[str, Any]:
    """读取当前调用方上传过的文本文件。

    这里不相信模型传入的路径，只接受 file_id。真正的路径由数据库记录和 upload_service
    恢复，并且会再次确认文件位于 UPLOAD_ROOT 内。
    """

    file_id = str(arguments.get("file_id", ""))
    with session_scope() as db:
        return upload_service.read_uploaded_text(db, file_id=file_id, user_id=caller_id)




def _extract_pdf_text_handler(arguments: Dict[str, Any], caller_id: str = "unknown") -> Dict[str, Any]:
    """抽取当前调用方上传 PDF 的文本内容。"""

    file_id = str(arguments.get("file_id", ""))
    with session_scope() as db:
        return upload_service.extract_uploaded_pdf_text(db, file_id=file_id, user_id=caller_id)


def _extract_docx_text_handler(arguments: Dict[str, Any], caller_id: str = "unknown") -> Dict[str, Any]:
    """抽取当前调用方上传 DOCX 的段落和表格文本。"""

    file_id = str(arguments.get("file_id", ""))
    with session_scope() as db:
        return upload_service.extract_uploaded_docx_text(db, file_id=file_id, user_id=caller_id)


def _preview_uploaded_csv_handler(arguments: Dict[str, Any], caller_id: str = "unknown") -> Dict[str, Any]:
    """预览当前调用方上传 CSV 的表头和前几行。"""

    file_id = str(arguments.get("file_id", ""))
    max_rows = int(arguments.get("max_rows", 30) or 30)
    with session_scope() as db:
        return upload_service.preview_uploaded_csv(db, file_id=file_id, user_id=caller_id, max_rows=max_rows)

INTERNAL_TOOLS: dict[str, InternalTool] = {
    "weather_or_mock": InternalTool(
        name="weather_or_mock",
        description="查询指定城市的天气。当前返回 mock 数据，用于演示内部 function calling。",
        parameters={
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
        handler=_weather_tool_handler,
    ),
    "uploaded_file_info": InternalTool(
        name="uploaded_file_info",
        description="按 file_id 查看用户主动上传文件的元数据；图片会返回宽高。只能查看当前调用方自己的上传文件。",
        parameters={
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "上传接口返回的文件 ID，例如 file_xxx",
                }
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
        handler=_uploaded_file_info_handler,
    ),
    "read_uploaded_file": InternalTool(
        name="read_uploaded_file",
        description="按 file_id 读取用户主动上传的 TXT、Markdown、JSON、CSV 等文本文件。只能读取当前调用方自己的上传文件。",
        parameters={
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "上传接口返回的文件 ID，例如 file_xxx",
                }
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
        handler=_read_uploaded_file_handler,
    ),
    "preview_uploaded_csv": InternalTool(
        name="preview_uploaded_csv",
        description="按 file_id 预览用户上传 CSV 的表头和前几行。适合先了解表结构和字段含义。",
        parameters={
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "上传接口返回的 CSV 文件 ID，例如 file_xxx",
                },
                "max_rows": {
                    "type": "integer",
                    "description": "最多返回多少行数据预览，默认 30",
                    "minimum": 1,
                    "maximum": 100,
                },
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
        handler=_preview_uploaded_csv_handler,
    ),
    "extract_pdf_text": InternalTool(
        name="extract_pdf_text",
        description="按 file_id 抽取用户上传 PDF 的可复制文本。扫描版 PDF 可能需要 OCR，不保证能读出图片文字。",
        parameters={
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "上传接口返回的 PDF 文件 ID，例如 file_xxx",
                }
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
        handler=_extract_pdf_text_handler,
    ),
    "extract_docx_text": InternalTool(
        name="extract_docx_text",
        description="按 file_id 抽取用户上传 DOCX 的段落和表格文本。仅支持 .docx，不支持老式 .doc。",
        parameters={
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "上传接口返回的 DOCX 文件 ID，例如 file_xxx",
                }
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
        handler=_extract_docx_text_handler,
    ),
}

for tool_name, spec in LOCAL_AGENT_TOOL_SPECS.items():
    INTERNAL_TOOLS[tool_name] = InternalTool(
        name=tool_name,
        description=str(spec["description"]),
        parameters=dict(spec["parameters"]),
        handler=lambda arguments, caller_id, handler=spec["handler"]: handler(arguments),
    )


def get_mcp_server_configs() -> dict[str, MCPServerConfig]:
    """读取 MCP server 配置。

    当前支持 stdio MCP server，配置来自 .env 中的 MCP_SERVERS_JSON。

    示例：
        MCP_SERVERS_JSON={
          "demo": {
            "command": "python",
            "args": ["examples/mcp_weather_server.py"],
            "env": {}
          }
        }
    """

    configs: dict[str, MCPServerConfig] = {}
    for name, raw_config in get_settings().mcp_servers.items():
        command = str(raw_config.get("command", "")).strip()
        if not command:
            continue
        args = [str(item) for item in raw_config.get("args", [])]
        env = {str(k): str(v) for k, v in raw_config.get("env", {}).items()}
        configs[name] = MCPServerConfig(
            name=name,
            command=command,
            args=args,
            env=env,
        )
    return configs


def make_mcp_tool_name(server_name: str, tool_name: str) -> str:
    """把 MCP 工具名映射成模型侧唯一名称。

    这样可以避免不同 MCP server 里都叫 search/read_file 时发生冲突。
    """

    safe_server = server_name.replace(" ", "_")
    safe_tool = tool_name.replace(" ", "_")
    return f"mcp__{safe_server}__{safe_tool}"


def parse_mcp_tool_name(model_tool_name: str) -> tuple[str, str]:
    """从模型侧工具名解析出 MCP server 和原始 tool 名。"""

    parts = model_tool_name.split("__", 2)
    if len(parts) != 3 or parts[0] != "mcp":
        raise AppError(
            code="invalid_mcp_tool_name",
            message=f"非法 MCP 工具名: {model_tool_name}",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return parts[1], parts[2]


def list_internal_tools() -> list[ToolDefinitionResponse]:
    """列出内部 Python 工具。"""

    return [
        ToolDefinitionResponse(
            name=tool.name,
            description=tool.description,
            source="internal",
            parameters=tool.parameters,
        )
        for tool in INTERNAL_TOOLS.values()
    ]


def list_mcp_tools() -> list[ToolDefinitionResponse]:
    """列出所有已配置 MCP server 暴露的工具。"""

    items: list[ToolDefinitionResponse] = []
    for server_name, config in get_mcp_server_configs().items():
        with MCPStdioClient(config) as client:
            for tool in client.list_tools():
                original_name = str(tool.get("name", ""))
                if not original_name:
                    continue
                items.append(
                    ToolDefinitionResponse(
                        name=make_mcp_tool_name(server_name, original_name),
                        description=str(tool.get("description", "")),
                        source="mcp",
                        parameters=dict(tool.get("inputSchema") or {"type": "object"}),
                    )
                )
    return items


def list_available_tools() -> ToolListResponse:
    """列出当前可用工具，包括内部工具和 MCP 工具。"""

    return ToolListResponse(items=[*list_internal_tools(), *list_mcp_tools()])


def get_tool_definitions() -> list[dict[str, Any]]:
    """返回提供给模型的 tools 定义。

    这里的 JSON Schema 是“告诉模型怎么调用工具”：
    - name：工具名，模型会在 tool_call 里引用。
    - description：让模型知道什么时候该用这个工具。
    - parameters：工具参数结构。
    """

    definitions: list[dict[str, Any]] = []
    for item in list_available_tools().items:
        definitions.append(
            {
            "type": "function",
            "function": {
                    "name": item.name,
                    "description": item.description,
                    "parameters": item.parameters,
                },
            },
        )
    return definitions


def execute_tool(tool_name: str, arguments: Dict[str, Any], caller_id: str = "unknown") -> ToolCallResponse:
    """根据模型请求执行真实后端工具。"""

    internal_tool = INTERNAL_TOOLS.get(tool_name)
    if internal_tool is not None:
        return ToolCallResponse(
            name=tool_name,
            source="internal",
            result=internal_tool.handler(arguments, caller_id),
        )

    if tool_name.startswith("mcp__"):
        server_name, mcp_tool_name = parse_mcp_tool_name(tool_name)
        config = get_mcp_server_configs().get(server_name)
        if config is None:
            raise AppError(
                code="mcp_server_not_configured",
                message=f"MCP server 未配置: {server_name}",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        with MCPStdioClient(config) as client:
            return ToolCallResponse(
                name=tool_name,
                source="mcp",
                result=client.call_tool(mcp_tool_name, arguments),
            )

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

    with session_scope() as db:
        conversation = conversation_service.get_or_create_conversation(
            db,
            conversation_id=request.conversation_id,
            user_id=caller_id,
            first_message=request.message,
        )
        upload_service.attach_uploads_to_conversation(
            db,
            file_ids=request.file_ids,
            user_id=caller_id,
            conversation_id=conversation.id,
        )
        conversation_service.append_user_message(
            db,
            conversation_id=conversation.id,
            content=request.message,
        )
        db_messages = conversation_service.list_messages(
            db,
            conversation_id=conversation.id,
            user_id=caller_id,
        )

        client = LLMClient(
            provider=request.provider,
            model=request.model,
            timeout=request.timeout,
        )
        model = request.model or client.model
        messages = build_messages_from_history(
            system_prompt=request.system_prompt or "你是一个能在需要时调用工具的 AI 助手。",
            db_messages=db_messages,
            request_history=request.history,
        )
        attachment_context = upload_service.upload_context_for_model(
            db,
            file_ids=request.file_ids,
            user_id=caller_id,
        )
        if attachment_context:
            messages.append({"role": "system", "content": attachment_context})
        first_prompt_text = messages_to_text(messages)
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
                fallback_prompt=first_prompt_text,
                fallback_completion=answer,
            )
            assistant_message = conversation_service.append_assistant_message(
                db,
                conversation_id=conversation.id,
                content=answer,
                provider=request.provider,
                model=model,
                usage=usage,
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
                extra={
                    "conversation_id": conversation.id,
                    "message_id": assistant_message.id,
                    "tool_call_count": 0,
                },
            )
            return ChatWithToolsResponse(
                conversation_id=conversation.id,
                message_id=assistant_message.id,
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
                conversation_service.append_tool_call(
                    db,
                    conversation_id=conversation.id,
                    tool_name=tool_name,
                    arguments_json={"raw": call.function.arguments},
                    result_json={},
                    status="failed",
                    latency_ms=0,
                    error_code="invalid_tool_arguments",
                )
                # 这里提前 commit，是为了即使本轮请求失败，也能在审计表里看到失败原因。
                db.commit()
                raise AppError(
                    code="invalid_tool_arguments",
                    message=f"模型生成的工具参数不是合法 JSON: {call.function.arguments}",
                    status_code=status.HTTP_400_BAD_REQUEST,
                ) from exc

            tool_started = time.perf_counter()
            try:
                tool_response = execute_tool(tool_name, arguments, caller_id=caller_id)
            except AppError as exc:
                conversation_service.append_tool_call(
                    db,
                    conversation_id=conversation.id,
                    tool_name=tool_name,
                    arguments_json=arguments,
                    result_json={},
                    status="failed",
                    latency_ms=int((time.perf_counter() - tool_started) * 1000),
                    error_code=exc.code,
                )
                db.commit()
                raise
            tool_latency_ms = int((time.perf_counter() - tool_started) * 1000)
            result_text = json.dumps(tool_response.result, ensure_ascii=False)

            steps.append(
                ToolCallStep(
                    tool_name=tool_name,
                    arguments=arguments,
                    result=tool_response.result,
                )
            )
            conversation_service.append_tool_call(
                db,
                conversation_id=conversation.id,
                tool_name=tool_name,
                arguments_json=arguments,
                result_json=tool_response.result,
                status="success",
                latency_ms=tool_latency_ms,
            )
            conversation_service.append_tool_message(
                db,
                conversation_id=conversation.id,
                content=result_text,
                metadata_json={"tool_call_id": call.id, "tool_name": tool_name},
            )

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": result_text,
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
            fallback_prompt=first_prompt_text,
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

        assistant_message = conversation_service.append_assistant_message(
            db,
            conversation_id=conversation.id,
            content=answer,
            provider=request.provider,
            model=model,
            usage=total_usage,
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
            extra={
                "conversation_id": conversation.id,
                "message_id": assistant_message.id,
                "tool_call_count": len(steps),
            },
        )

        return ChatWithToolsResponse(
            conversation_id=conversation.id,
            message_id=assistant_message.id,
            answer=answer,
            provider=request.provider,
            model=model,
            usage=log_record,
            tool_calls=steps,
        )


def _sse_done_event(
    *,
    conversation_id: str,
    message_id: str,
    provider: str,
    model: str,
    usage: dict,
    steps: list[ToolCallStep],
) -> dict[str, Any]:
    """构造流式 tools 的结束事件。

    路由层会把这个 dict 包装成 SSE done 事件，前端拿到后即可更新 conversation_id、
    message_id 和状态栏。tool_calls 也一并返回，方便后续 UI 展示工具调用过程。
    """

    return {
        "event": "done",
        "conversation_id": conversation_id,
        "message_id": message_id,
        "provider": provider,
        "model": model,
        "usage": usage,
        "tool_calls": [step.model_dump() for step in steps],
    }


def stream_chat_with_tools(request: ChatRequest, caller_id: str = "unknown"):
    """执行一次“流式 + tools”的聊天。

    OpenAI-compatible tools 协议通常需要先让模型决定是否调用工具，所以第一段请求仍是
    非流式：我们要拿到完整 tool_calls 才能安全执行后端工具。若模型调用了工具，第二次
    生成最终答案时使用 stream=True，把最终回答逐段 yield 给前端。
    """

    started = time.perf_counter()

    with session_scope() as db:
        conversation = conversation_service.get_or_create_conversation(
            db,
            conversation_id=request.conversation_id,
            user_id=caller_id,
            first_message=request.message,
        )
        upload_service.attach_uploads_to_conversation(
            db,
            file_ids=request.file_ids,
            user_id=caller_id,
            conversation_id=conversation.id,
        )
        conversation_service.append_user_message(
            db,
            conversation_id=conversation.id,
            content=request.message,
        )
        db_messages = conversation_service.list_messages(
            db,
            conversation_id=conversation.id,
            user_id=caller_id,
        )

        client = LLMClient(
            provider=request.provider,
            model=request.model,
            timeout=request.timeout,
        )
        model = request.model or client.model
        messages = build_messages_from_history(
            system_prompt=request.system_prompt or "你是一个能在需要时调用工具的 AI 助手。",
            db_messages=db_messages,
            request_history=request.history,
        )
        attachment_context = upload_service.upload_context_for_model(
            db,
            file_ids=request.file_ids,
            user_id=caller_id,
        )
        if attachment_context:
            messages.append({"role": "system", "content": attachment_context})

        first_prompt_text = messages_to_text(messages)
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
        steps: list[ToolCallStep] = []

        if not tool_calls:
            answer = first_message.content or ""
            if answer:
                yield {"event": "delta", "delta": answer}
            usage = usage_from_openai_response(
                first_response,
                fallback_prompt=first_prompt_text,
                fallback_completion=answer,
            )
            assistant_message = conversation_service.append_assistant_message(
                db,
                conversation_id=conversation.id,
                content=answer,
                provider=request.provider,
                model=model,
                usage=usage,
            )
            latency_ms = int((time.perf_counter() - started) * 1000)
            log_record = log_model_request(
                endpoint="/chat/with-tools/stream",
                provider=request.provider,
                model=model,
                latency_ms=latency_ms,
                usage=usage,
                status="success",
                caller_id=caller_id,
                extra={
                    "conversation_id": conversation.id,
                    "message_id": assistant_message.id,
                    "tool_call_count": 0,
                },
            )
            yield _sse_done_event(
                conversation_id=conversation.id,
                message_id=assistant_message.id,
                provider=request.provider,
                model=model,
                usage=log_record,
                steps=[],
            )
            return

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
                conversation_service.append_tool_call(
                    db,
                    conversation_id=conversation.id,
                    tool_name=tool_name,
                    arguments_json={"raw": call.function.arguments},
                    result_json={},
                    status="failed",
                    latency_ms=0,
                    error_code="invalid_tool_arguments",
                )
                db.commit()
                raise AppError(
                    code="invalid_tool_arguments",
                    message=f"模型生成的工具参数不是合法 JSON: {call.function.arguments}",
                    status_code=status.HTTP_400_BAD_REQUEST,
                ) from exc

            yield {"event": "tool_call", "tool_name": tool_name, "arguments": arguments}
            tool_started = time.perf_counter()
            try:
                tool_response = execute_tool(tool_name, arguments, caller_id=caller_id)
            except AppError as exc:
                conversation_service.append_tool_call(
                    db,
                    conversation_id=conversation.id,
                    tool_name=tool_name,
                    arguments_json=arguments,
                    result_json={},
                    status="failed",
                    latency_ms=int((time.perf_counter() - tool_started) * 1000),
                    error_code=exc.code,
                )
                db.commit()
                raise

            tool_latency_ms = int((time.perf_counter() - tool_started) * 1000)
            result_text = json.dumps(tool_response.result, ensure_ascii=False)
            step = ToolCallStep(
                tool_name=tool_name,
                arguments=arguments,
                result=tool_response.result,
            )
            steps.append(step)
            conversation_service.append_tool_call(
                db,
                conversation_id=conversation.id,
                tool_name=tool_name,
                arguments_json=arguments,
                result_json=tool_response.result,
                status="success",
                latency_ms=tool_latency_ms,
            )
            conversation_service.append_tool_message(
                db,
                conversation_id=conversation.id,
                content=result_text,
                metadata_json={"tool_call_id": call.id, "tool_name": tool_name},
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": result_text,
                }
            )
            yield {"event": "tool_result", "tool_name": tool_name, "result": tool_response.result}

        second_params = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
            "stream": True,
        }
        if request.max_tokens is not None:
            second_params["max_tokens"] = request.max_tokens

        answer_parts: list[str] = []
        stream = client.client.chat.completions.create(**second_params)
        for chunk in stream:
            delta = chunk.choices[0].delta.content
            if not delta:
                continue
            answer_parts.append(delta)
            yield {"event": "delta", "delta": delta}

        answer = "".join(answer_parts)
        first_usage = usage_from_openai_response(
            first_response,
            fallback_prompt=first_prompt_text,
            fallback_completion=json.dumps([step.model_dump() for step in steps], ensure_ascii=False),
        )
        second_usage = usage_from_openai_response(
            None,
            fallback_prompt=messages_to_text(messages),
            fallback_completion=answer,
        )
        total_usage = TokenUsage(
            prompt_tokens=first_usage.prompt_tokens + second_usage.prompt_tokens,
            completion_tokens=first_usage.completion_tokens + second_usage.completion_tokens,
            total_tokens=first_usage.total_tokens + second_usage.total_tokens,
            estimated=True,
        )
        assistant_message = conversation_service.append_assistant_message(
            db,
            conversation_id=conversation.id,
            content=answer,
            provider=request.provider,
            model=model,
            usage=total_usage,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        log_record = log_model_request(
            endpoint="/chat/with-tools/stream",
            provider=request.provider,
            model=model,
            latency_ms=latency_ms,
            usage=total_usage,
            status="success",
            caller_id=caller_id,
            extra={
                "conversation_id": conversation.id,
                "message_id": assistant_message.id,
                "tool_call_count": len(steps),
            },
        )
        yield _sse_done_event(
            conversation_id=conversation.id,
            message_id=assistant_message.id,
            provider=request.provider,
            model=model,
            usage=log_record,
            steps=steps,
        )

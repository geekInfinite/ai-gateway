"""
Application configuration.

这个模块只负责“应用自身配置”，例如服务名称、版本、API 前缀。
模型 API Key 仍然由 `llm_client.py` 按 provider 从环境变量读取。

为什么要单独放 config？
- 后续你会加入日志、限流、数据库、鉴权等配置。
- 配置集中管理后，代码里不会散落大量 os.getenv。
- 测试环境、开发环境、生产环境可以更容易切换。
"""

from __future__ import annotations

import os
import json
from functools import lru_cache
from typing import Any, Dict, List, Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field


class AppSettings(BaseModel):
    """应用级配置。

    这里使用 Pydantic BaseModel，是为了让配置字段有明确类型和默认值。
    暂时不引入 pydantic-settings，避免学习阶段增加额外复杂度。
    """

    app_name: str = Field(default="AI Gateway", description="服务名称")
    app_version: str = Field(default="0.1.0", description="服务版本")
    environment: str = Field(default="dev", description="运行环境，例如 dev/test/prod")
    api_prefix: str = Field(default="/api/v1", description="统一 API 前缀")
    docs_url: str = Field(default="/docs", description="Swagger 文档地址")
    redoc_url: str = Field(default="/redoc", description="ReDoc 文档地址")
    api_keys: List[str] = Field(
        default_factory=list,
        description="允许访问受保护接口的 API Key；为空表示开发阶段关闭鉴权",
    )
    rate_limit_per_minute: int = Field(default=60, description="每个调用方每分钟最多请求次数")
    chat_response_mode: Literal["complete", "stream"] = Field(
        default="complete",
        description="前端聊天默认响应模式：complete 一次性返回，stream 使用 SSE 流式返回",
    )
    enable_chat_tools: bool = Field(
        default=False,
        description="前端聊天是否默认启用 tools 自动调用流程",
    )
    request_log_path: str = Field(default="logs/requests.jsonl", description="模型请求日志文件")
    upload_root: str = Field(default="data/uploads", description="用户上传文件保存目录")
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, description="单个上传文件最大字节数")
    allowed_upload_mime_types: List[str] = Field(
        default_factory=lambda: [
            "text/plain",
            "text/markdown",
            "text/csv",
            "application/json",
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/vnd.ms-excel",
            "image/png",
            "image/jpeg",
            "image/webp",
            "image/gif",
        ],
        description="允许上传的 MIME 类型；为空列表表示不限制",
    )
    database_url: str = Field(
        default="sqlite:///./data/ai_agent.db",
        description="会话数据库连接地址；本地默认使用 SQLite",
    )
    max_history_messages: int = Field(
        default=20,
        description="构造模型上下文时最多携带的最近历史消息条数",
    )
    mcp_servers: Dict[str, Dict[str, Any]] = Field(
        default_factory=dict,
        description="MCP stdio server 配置，来自 MCP_SERVERS_JSON",
    )
    tool_workspace_root: str = Field(default=".", description="本地工具允许访问的工作目录根路径")
    enable_write_tools: bool = Field(default=False, description="是否启用写文件工具")
    enable_command_tools: bool = Field(default=False, description="是否启用命令执行工具")
    enable_dependency_tools: bool = Field(default=False, description="是否启用依赖安装工具")
    enable_browser_tools: bool = Field(default=False, description="是否启用 URL 抓取/浏览器类工具")
    allowed_commands: List[str] = Field(
        default_factory=lambda: ["python", "pip", "uvicorn", "rg"],
        description="run_command/start_service 允许执行的命令名白名单",
    )


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """读取应用配置。

    load_dotenv 会把项目根目录下的 .env 加载到环境变量中。
    这样 FastAPI 启动后，LLMClient 就能通过 os.getenv 读到 API Key。

    lru_cache 的作用：
    - 配置只读取一次，避免每次请求都重复解析环境变量。
    - 后续测试时也可以通过清缓存来切换配置。
    """

    load_dotenv()
    try:
        mcp_servers = json.loads(os.getenv("MCP_SERVERS_JSON", "{}"))
    except json.JSONDecodeError:
        mcp_servers = {}

    return AppSettings(
        app_name=os.getenv("APP_NAME", "AI Gateway"),
        app_version=os.getenv("APP_VERSION", "0.1.0"),
        environment=os.getenv("APP_ENV", "dev"),
        api_prefix=os.getenv("API_PREFIX", "/api/v1"),
        docs_url=os.getenv("DOCS_URL", "/docs"),
        redoc_url=os.getenv("REDOC_URL", "/redoc"),
        api_keys=[
            item.strip()
            for item in os.getenv("AI_GATEWAY_API_KEYS", "").split(",")
            if item.strip()
        ],
        rate_limit_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", "60")),
        chat_response_mode=os.getenv("CHAT_RESPONSE_MODE", "complete").strip().lower(),
        enable_chat_tools=os.getenv("ENABLE_CHAT_TOOLS", "false").lower() == "true",
        request_log_path=os.getenv("REQUEST_LOG_PATH", "logs/requests.jsonl"),
        upload_root=os.getenv("UPLOAD_ROOT", "data/uploads"),
        max_upload_bytes=int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))),
        allowed_upload_mime_types=[
            item.strip()
            for item in os.getenv(
                "ALLOWED_UPLOAD_MIME_TYPES",
                "text/plain,text/markdown,text/csv,application/json,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.ms-excel,image/png,image/jpeg,image/webp,image/gif",
            ).split(",")
            if item.strip()
        ],
        database_url=os.getenv("DATABASE_URL", "sqlite:///./data/ai_agent.db"),
        max_history_messages=int(os.getenv("MAX_HISTORY_MESSAGES", "20")),
        mcp_servers=mcp_servers,
        tool_workspace_root=os.getenv("TOOL_WORKSPACE_ROOT", "."),
        enable_write_tools=os.getenv("ENABLE_WRITE_TOOLS", "false").lower() == "true",
        enable_command_tools=os.getenv("ENABLE_COMMAND_TOOLS", "false").lower() == "true",
        enable_dependency_tools=os.getenv("ENABLE_DEPENDENCY_TOOLS", "false").lower() == "true",
        enable_browser_tools=os.getenv("ENABLE_BROWSER_TOOLS", "false").lower() == "true",
        allowed_commands=[
            item.strip()
            for item in os.getenv("ALLOWED_COMMANDS", "python,pip,uvicorn,rg").split(",")
            if item.strip()
        ],
    )

"""
Minimal MCP stdio client.

MCP 是基于 JSON-RPC 2.0 的协议。stdio transport 的基本形态是：

AI Gateway 作为 MCP client
  -> 启动一个本地 MCP server 进程
  -> 通过 stdin 写 JSON-RPC 请求
  -> 通过 stdout 读 JSON-RPC 响应

这里实现的是学习用的最小客户端，只支持：
- initialize
- notifications/initialized
- tools/list
- tools/call

生产环境建议使用官方 MCP SDK，并补充：
- 长连接复用
- 超时和取消
- stderr 日志采集
- server 白名单
- 权限隔离
- 更完整的协议能力
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from fastapi import status

from app.core.errors import AppError


@dataclass(frozen=True)
class MCPServerConfig:
    """一个 stdio MCP server 的启动配置。"""

    name: str
    command: str
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)


class MCPStdioClient:
    """最小 MCP stdio 客户端。

    当前实现每次操作都会启动一个 MCP server 进程，操作完成后关闭。
    这样代码更容易理解，代价是性能一般。
    后续如果你要做专业 Agent，可以改成长连接和连接池。
    """

    def __init__(self, config: MCPServerConfig, timeout_seconds: float = 15.0) -> None:
        self.config = config
        self.timeout_seconds = timeout_seconds
        self._next_id = 1
        self._process: Optional[subprocess.Popen[str]] = None

    def __enter__(self) -> "MCPStdioClient":
        env = os.environ.copy()
        env.update(self.config.env)
        self._process = subprocess.Popen(
            [self.config.command, *self.config.args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            env=env,
        )
        self._initialize()
        return self

    def __exit__(self, *_: object) -> None:
        if self._process and self._process.poll() is None:
            self._process.terminate()

    def list_tools(self) -> list[dict[str, Any]]:
        """调用 MCP tools/list。"""

        result = self._request("tools/list", {})
        return list(result.get("tools", []))

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """调用 MCP tools/call，并把结果规范化成 dict。"""

        result = self._request(
            "tools/call",
            {
                "name": name,
                "arguments": arguments,
            },
        )
        return normalize_mcp_tool_result(result)

    def _initialize(self) -> None:
        """完成 MCP 初始化握手。"""

        self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "ai-gateway",
                    "version": "0.1.0",
                },
            },
        )
        self._notification("notifications/initialized", {})

    def _request(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """发送 JSON-RPC request 并读取响应。"""

        process = self._require_process()
        request_id = self._next_id
        self._next_id += 1

        payload = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
            "params": params,
        }
        self._write_json(payload)

        while True:
            line = process.stdout.readline() if process.stdout else ""
            if not line:
                raise AppError(
                    code="mcp_server_closed",
                    message=f"MCP server {self.config.name} 已退出或没有返回响应。",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                )

            message = json.loads(line)

            # MCP server 可能先发 notification，客户端需要跳过，直到等到对应 id 的 response。
            if message.get("id") != request_id:
                continue

            if "error" in message:
                raise AppError(
                    code="mcp_tool_error",
                    message=f"MCP 调用失败: {message['error']}",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                )
            return dict(message.get("result") or {})

    def _notification(self, method: str, params: Dict[str, Any]) -> None:
        """发送 JSON-RPC notification。notification 没有 id，也不等待响应。"""

        self._write_json(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": params,
            }
        )

    def _write_json(self, payload: Dict[str, Any]) -> None:
        process = self._require_process()
        if process.stdin is None:
            raise AppError(
                code="mcp_stdin_unavailable",
                message=f"MCP server {self.config.name} stdin 不可用。",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        process.stdin.flush()

    def _require_process(self) -> subprocess.Popen[str]:
        if self._process is None:
            raise AppError(
                code="mcp_not_started",
                message="MCP client 尚未启动。",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return self._process


def normalize_mcp_tool_result(result: Dict[str, Any]) -> Dict[str, Any]:
    """把 MCP tools/call 的结果转成普通 dict。

    MCP 工具结果常见结构是：
        {"content": [{"type": "text", "text": "..."}]}

    为了让上层服务统一处理，这里保留原始 result，同时额外提取 text_content。
    """

    content = result.get("content", [])
    text_parts: list[str] = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                text_parts.append(str(item.get("text", "")))

    return {
        "mcp_result": result,
        "text_content": "\n".join(part for part in text_parts if part),
    }

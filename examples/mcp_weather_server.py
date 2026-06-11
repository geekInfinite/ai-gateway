"""
Minimal MCP stdio server for learning.

这个文件不是生产级 MCP server，只是为了让你在本项目里本地跑通 MCP 流程：

AI Gateway
  -> 启动 examples/mcp_weather_server.py
  -> 调用 tools/list 发现 mcp_weather
  -> 调用 tools/call 执行 mcp_weather

启动方式由 .env 里的 MCP_SERVERS_JSON 控制，例如：
MCP_SERVERS_JSON={"demo":{"command":"python","args":["examples/mcp_weather_server.py"],"env":{}}}

真实项目中建议使用官方 MCP SDK 编写 server。
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict


def write_message(message: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def mcp_weather(city: str) -> Dict[str, Any]:
    data = {
        "杭州": ("多云", 26),
        "北京": ("晴", 31),
        "上海": ("小雨", 24),
    }
    weather, temperature = data.get(city, ("晴转多云", 25))
    return {
        "city": city,
        "weather": weather,
        "temperature_c": temperature,
        "source": "mcp-demo",
    }


def handle_request(message: Dict[str, Any]) -> None:
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params") or {}

    if method == "initialize":
        write_message(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "demo-weather-mcp", "version": "0.1.0"},
                },
            }
        )
        return

    if method == "notifications/initialized":
        return

    if method == "tools/list":
        write_message(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "tools": [
                        {
                            "name": "mcp_weather",
                            "description": "通过 MCP demo server 查询天气 mock 数据。",
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    "city": {
                                        "type": "string",
                                        "description": "城市名称，例如杭州",
                                    }
                                },
                                "required": ["city"],
                                "additionalProperties": False,
                            },
                        }
                    ]
                },
            }
        )
        return

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        if tool_name != "mcp_weather":
            write_message(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
                }
            )
            return

        result = mcp_weather(str(arguments.get("city", "")))
        write_message(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(result, ensure_ascii=False),
                        }
                    ],
                    "structuredContent": result,
                },
            }
        )
        return

    if request_id is not None:
        write_message(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"Unknown method: {method}"},
            }
        )


def main() -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        handle_request(json.loads(line))


if __name__ == "__main__":
    main()

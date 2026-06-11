"""
Local Agent tools.

这些工具更接近 Claude Code / Codex 这类本地 Agent 能力：
- 读文件
- 写文件
- 搜索代码
- 运行命令
- 安装依赖
- 查看图片
- 启动服务
- 调用浏览器/抓取 URL

安全原则：
1. 文件路径必须限制在 workspace 内，避免读写系统任意文件。
2. 写文件、命令执行、安装依赖默认关闭，必须通过 .env 显式启用。
3. 命令执行不使用 shell=True，避免 shell 注入。
4. 命令名必须在 allowlist 中。
5. 工具返回结果要截断，避免把超长输出塞回模型上下文。
"""

from __future__ import annotations

import base64
import mimetypes
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

from fastapi import status

from app.core.config import get_settings
from app.core.errors import AppError


MAX_TEXT_CHARS = 20_000
MAX_COMMAND_OUTPUT_CHARS = 12_000
MAX_IMAGE_BYTES = 2_000_000


def workspace_root() -> Path:
    """返回工具允许访问的工作目录根路径。"""

    root = Path(get_settings().tool_workspace_root)
    if not root.is_absolute():
        root = Path.cwd() / root
    return root.resolve()


def resolve_workspace_path(relative_path: str) -> Path:
    """把用户传入路径解析到 workspace 内。

    这是本地工具最重要的安全边界：
    - 允许 app/main.py
    - 拒绝 ../../Windows/System32/config
    """

    root = workspace_root()
    target = (root / relative_path).resolve()

    try:
        target.relative_to(root)
    except ValueError as exc:
        raise AppError(
            code="path_outside_workspace",
            message=f"路径超出工作目录: {relative_path}",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    return target


def truncate_text(text: str, limit: int = MAX_TEXT_CHARS) -> tuple[str, bool]:
    """截断过长文本，避免工具结果挤爆上下文。"""

    if len(text) <= limit:
        return text, False
    return text[:limit], True


def read_file_tool(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """读取 workspace 内的文本文件。"""

    path = resolve_workspace_path(str(arguments.get("path", "")))
    encoding = str(arguments.get("encoding", "utf-8"))
    if not path.exists() or not path.is_file():
        raise AppError("file_not_found", f"文件不存在: {path}", status.HTTP_404_NOT_FOUND)

    text = path.read_text(encoding=encoding)
    content, truncated = truncate_text(text)
    return {
        "path": str(path.relative_to(workspace_root())),
        "encoding": encoding,
        "content": content,
        "truncated": truncated,
    }


def write_file_tool(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """写入 workspace 内的文本文件。

    默认关闭，需要 ENABLE_WRITE_TOOLS=true。
    这类工具有副作用，生产环境应加人工确认、审计和权限策略。
    """

    if not get_settings().enable_write_tools:
        raise AppError("tool_disabled", "写文件工具未启用。请设置 ENABLE_WRITE_TOOLS=true。", status.HTTP_403_FORBIDDEN)

    path = resolve_workspace_path(str(arguments.get("path", "")))
    content = str(arguments.get("content", ""))
    encoding = str(arguments.get("encoding", "utf-8"))
    create_parents = bool(arguments.get("create_parents", True))

    if create_parents:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding=encoding)
    return {
        "path": str(path.relative_to(workspace_root())),
        "bytes": len(content.encode(encoding)),
        "encoding": encoding,
    }


def search_code_tool(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """使用 ripgrep 搜索代码。

    如果系统没有 rg，会返回明确错误。使用 rg 而不是手写递归搜索，
    因为 rg 会自动尊重很多 ignore 规则，速度也更适合代码库。
    """

    pattern = str(arguments.get("pattern", ""))
    path_arg = str(arguments.get("path", "."))
    max_results = int(arguments.get("max_results", 50))
    if not pattern:
        raise AppError("missing_pattern", "搜索 pattern 不能为空。", status.HTTP_400_BAD_REQUEST)

    search_path = resolve_workspace_path(path_arg)
    command = [
        "rg",
        "--line-number",
        "--column",
        "--no-heading",
        "--color",
        "never",
        pattern,
        str(search_path),
    ]
    result = subprocess.run(
        command,
        cwd=workspace_root(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )

    lines = result.stdout.splitlines()[:max_results]
    return {
        "pattern": pattern,
        "path": str(search_path.relative_to(workspace_root())),
        "matches": lines,
        "truncated": len(result.stdout.splitlines()) > max_results,
        "return_code": result.returncode,
        "stderr": result.stderr[:2000],
    }


def run_command_tool(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """运行白名单命令。

    默认关闭，需要 ENABLE_COMMAND_TOOLS=true。
    注意：这不是任意 shell。参数必须以数组传入，例如：
        {"cmd": ["python", "-m", "compileall", "app"]}
    """

    if not get_settings().enable_command_tools:
        raise AppError("tool_disabled", "命令执行工具未启用。请设置 ENABLE_COMMAND_TOOLS=true。", status.HTTP_403_FORBIDDEN)

    cmd = arguments.get("cmd")
    if not isinstance(cmd, list) or not cmd:
        raise AppError("invalid_command", "cmd 必须是非空字符串数组。", status.HTTP_400_BAD_REQUEST)

    cmd = [str(item) for item in cmd]
    executable = Path(cmd[0]).name
    if executable not in get_settings().allowed_commands:
        raise AppError(
            "command_not_allowed",
            f"命令不在白名单中: {executable}",
            status.HTTP_403_FORBIDDEN,
        )

    cwd = resolve_workspace_path(str(arguments.get("cwd", ".")))
    timeout_seconds = float(arguments.get("timeout_seconds", 20))

    result = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout_seconds,
        check=False,
        shell=False,
    )
    stdout, stdout_truncated = truncate_text(result.stdout, MAX_COMMAND_OUTPUT_CHARS)
    stderr, stderr_truncated = truncate_text(result.stderr, MAX_COMMAND_OUTPUT_CHARS)
    return {
        "cmd": cmd,
        "cwd": str(cwd.relative_to(workspace_root())),
        "return_code": result.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "stdout_truncated": stdout_truncated,
        "stderr_truncated": stderr_truncated,
    }


def install_dependency_tool(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """安装 Python 依赖。

    默认关闭，需要 ENABLE_DEPENDENCY_TOOLS=true。
    学习阶段支持两种方式：
    - {"requirements_path": "requirements.txt"}
    - {"packages": ["fastapi"]}
    """

    if not get_settings().enable_dependency_tools:
        raise AppError("tool_disabled", "依赖安装工具未启用。请设置 ENABLE_DEPENDENCY_TOOLS=true。", status.HTTP_403_FORBIDDEN)

    if arguments.get("requirements_path"):
        requirements = resolve_workspace_path(str(arguments["requirements_path"]))
        cmd = ["python", "-m", "pip", "install", "-r", str(requirements)]
    else:
        packages = arguments.get("packages", [])
        if not isinstance(packages, list) or not packages:
            raise AppError("invalid_packages", "packages 必须是非空数组。", status.HTTP_400_BAD_REQUEST)
        cmd = ["python", "-m", "pip", "install", *[str(item) for item in packages]]

    result = subprocess.run(
        cmd,
        cwd=workspace_root(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=float(arguments.get("timeout_seconds", 120)),
        check=False,
        shell=False,
    )
    stdout, stdout_truncated = truncate_text(result.stdout, MAX_COMMAND_OUTPUT_CHARS)
    stderr, stderr_truncated = truncate_text(result.stderr, MAX_COMMAND_OUTPUT_CHARS)
    return {
        "cmd": cmd,
        "cwd": ".",
        "return_code": result.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "stdout_truncated": stdout_truncated,
        "stderr_truncated": stderr_truncated,
    }


def image_info_tool(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """查看图片基本信息，并可选返回 base64。

    不依赖 Pillow，只读取文件大小、MIME 和 PNG/JPEG 尺寸。
    """

    path = resolve_workspace_path(str(arguments.get("path", "")))
    include_base64 = bool(arguments.get("include_base64", False))
    if not path.exists() or not path.is_file():
        raise AppError("file_not_found", f"图片不存在: {path}", status.HTTP_404_NOT_FOUND)

    data = path.read_bytes()
    if len(data) > MAX_IMAGE_BYTES and include_base64:
        raise AppError("image_too_large", "图片过大，不返回 base64。", status.HTTP_400_BAD_REQUEST)

    mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    width, height = detect_image_size(data)
    result = {
        "path": str(path.relative_to(workspace_root())),
        "bytes": len(data),
        "mime_type": mime_type,
        "width": width,
        "height": height,
    }
    if include_base64:
        result["base64"] = base64.b64encode(data).decode("ascii")
    return result


def detect_image_size(data: bytes) -> tuple[int | None, int | None]:
    """识别 PNG/JPEG 尺寸。"""

    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return width, height

    if data.startswith(b"\xff\xd8"):
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            block_length = int.from_bytes(data[index + 2 : index + 4], "big")
            if marker in {0xC0, 0xC2}:
                height = int.from_bytes(data[index + 5 : index + 7], "big")
                width = int.from_bytes(data[index + 7 : index + 9], "big")
                return width, height
            index += 2 + block_length
    return None, None


def start_service_tool(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """启动一个本地服务进程。

    默认关闭，需要 ENABLE_COMMAND_TOOLS=true。
    这是有副作用的工具，当前只返回进程 pid，不做进程托管。
    """

    if not get_settings().enable_command_tools:
        raise AppError("tool_disabled", "启动服务工具未启用。请设置 ENABLE_COMMAND_TOOLS=true。", status.HTTP_403_FORBIDDEN)

    cmd = arguments.get("cmd")
    if not isinstance(cmd, list) or not cmd:
        raise AppError("invalid_command", "cmd 必须是非空字符串数组。", status.HTTP_400_BAD_REQUEST)

    cmd = [str(item) for item in cmd]
    executable = Path(cmd[0]).name
    if executable not in get_settings().allowed_commands:
        raise AppError("command_not_allowed", f"命令不在白名单中: {executable}", status.HTTP_403_FORBIDDEN)

    cwd = resolve_workspace_path(str(arguments.get("cwd", ".")))
    process = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
    )
    return {
        "cmd": cmd,
        "cwd": str(cwd.relative_to(workspace_root())),
        "pid": process.pid,
        "status": "started",
    }


def browser_fetch_tool(arguments: Dict[str, Any]) -> Dict[str, Any]:
    """抓取 URL 文本内容。

    这不是 Playwright 那种完整浏览器自动化，而是轻量 URL fetch。
    默认关闭，需要 ENABLE_BROWSER_TOOLS=true。
    后续如果要做真实浏览器，可再接 Playwright。
    """

    if not get_settings().enable_browser_tools:
        raise AppError("tool_disabled", "浏览器/URL 工具未启用。请设置 ENABLE_BROWSER_TOOLS=true。", status.HTTP_403_FORBIDDEN)

    url = str(arguments.get("url", ""))
    if not url.startswith(("http://", "https://")):
        raise AppError("invalid_url", "只允许 http/https URL。", status.HTTP_400_BAD_REQUEST)

    timeout_seconds = float(arguments.get("timeout_seconds", 15))
    request = urllib.request.Request(url, headers={"User-Agent": "AI-Gateway/0.1"})
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        raw = response.read(int(arguments.get("max_bytes", 200_000)))
        content_type = response.headers.get("content-type", "")
        encoding = response.headers.get_content_charset() or "utf-8"
    text = raw.decode(encoding, errors="replace")
    text, truncated = truncate_text(text)
    return {
        "url": url,
        "content_type": content_type,
        "encoding": encoding,
        "text": text,
        "truncated": truncated,
    }


LOCAL_AGENT_TOOL_SPECS: Dict[str, Dict[str, Any]] = {
    "read_file": {
        "description": "读取 workspace 内的文本文件。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "相对 workspace 的文件路径"},
                "encoding": {"type": "string", "description": "文本编码，默认 utf-8"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "handler": read_file_tool,
    },
    "write_file": {
        "description": "写入 workspace 内的文本文件。默认关闭，需要 ENABLE_WRITE_TOOLS=true。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
                "encoding": {"type": "string"},
                "create_parents": {"type": "boolean"},
            },
            "required": ["path", "content"],
            "additionalProperties": False,
        },
        "handler": write_file_tool,
    },
    "search_code": {
        "description": "使用 rg 在 workspace 内搜索代码。",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "max_results": {"type": "integer"},
            },
            "required": ["pattern"],
            "additionalProperties": False,
        },
        "handler": search_code_tool,
    },
    "run_command": {
        "description": "运行白名单命令。默认关闭，需要 ENABLE_COMMAND_TOOLS=true。",
        "parameters": {
            "type": "object",
            "properties": {
                "cmd": {"type": "array", "items": {"type": "string"}},
                "cwd": {"type": "string"},
                "timeout_seconds": {"type": "number"},
            },
            "required": ["cmd"],
            "additionalProperties": False,
        },
        "handler": run_command_tool,
    },
    "install_dependency": {
        "description": "安装 Python 依赖。默认关闭，需要 ENABLE_DEPENDENCY_TOOLS=true。",
        "parameters": {
            "type": "object",
            "properties": {
                "requirements_path": {"type": "string"},
                "packages": {"type": "array", "items": {"type": "string"}},
                "timeout_seconds": {"type": "number"},
            },
            "additionalProperties": False,
        },
        "handler": install_dependency_tool,
    },
    "image_info": {
        "description": "查看 workspace 内图片信息，可选返回 base64。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "include_base64": {"type": "boolean"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "handler": image_info_tool,
    },
    "start_service": {
        "description": "启动本地服务进程。默认关闭，需要 ENABLE_COMMAND_TOOLS=true。",
        "parameters": {
            "type": "object",
            "properties": {
                "cmd": {"type": "array", "items": {"type": "string"}},
                "cwd": {"type": "string"},
            },
            "required": ["cmd"],
            "additionalProperties": False,
        },
        "handler": start_service_tool,
    },
    "browser_fetch": {
        "description": "抓取 http/https URL 文本内容。默认关闭，需要 ENABLE_BROWSER_TOOLS=true。",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "timeout_seconds": {"type": "number"},
                "max_bytes": {"type": "integer"},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
        "handler": browser_fetch_tool,
    },
}

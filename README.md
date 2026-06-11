# 大模型 API 基本调用类

这个小项目提供一个适合学习和扩展的 `LLMClient`，用同一套 Python 代码调用 OpenAI、DeepSeek、Qwen 以及其他 OpenAI 兼容接口。

## 1. 安装依赖

```bash
pip install -r requirements.txt
```

## 2. 配置 API Key

复制 `.env.example` 为 `.env`，填入你要使用的平台密钥。

```bash
OPENAI_API_KEY=sk-...
DEEPSEEK_API_KEY=sk-...
DASHSCOPE_API_KEY=sk-...
```

## 3. 最小调用

```python
from dotenv import load_dotenv
from llm_client import LLMClient

load_dotenv()

client = LLMClient(provider="deepseek")
answer = client.ask("请解释什么是大模型 API。")
print(answer)
```

## 4. 常见切换方式

```python
# OpenAI
client = LLMClient(provider="openai", model="gpt-4.1-mini")

# DeepSeek
client = LLMClient(provider="deepseek", model="deepseek-chat")

# Qwen
client = LLMClient(provider="qwen", model="qwen-plus")

# 其他 OpenAI 兼容接口
client = LLMClient(
    provider="custom",
    model="your-model-name",
    custom_base_url="https://your-compatible-endpoint/v1",
)
```

## 5. 后续可以继续扩展的方向

- 给 `LLMClient` 增加 JSON 输出方法。
- 增加工具调用/function calling。
- 增加重试、限速、日志和费用统计。
- 增加 RAG：把本地文档切片、向量化、检索后再发给模型。
- 做成 FastAPI 后端，再接一个 Web 聊天页面。

## 6. FastAPI 服务

当前项目已经加入 FastAPI 底座，启动命令：

```bash
uvicorn app.main:app --reload
```

启动后访问 Swagger 文档：

```text
http://127.0.0.1:8000/docs
```

当前接口：

```text
GET  /api/v1/health
POST /api/v1/chat
POST /api/v1/chat/stream
POST /api/v1/chat/with-tools
POST /api/v1/extract
GET  /api/v1/tools/weather_or_mock
GET  /api/v1/logs/requests
```

普通聊天示例：

```json
{
  "message": "请用一句话解释什么是大模型 API",
  "provider": "qwen",
  "model": "qwen-plus",
  "temperature": 0.3
}
```

工具调用示例：

```json
{
  "message": "杭州今天天气怎么样？",
  "provider": "qwen",
  "model": "qwen-plus",
  "temperature": 0.3
}
```

鉴权说明：

开发阶段 `.env` 中 `AI_GATEWAY_API_KEYS` 为空时，接口不会强制鉴权，方便直接用 Swagger 测试。

如果配置：

```text
AI_GATEWAY_API_KEYS=dev-key-1
```

则调用受保护接口时需要请求头：

```text
X-API-Key: dev-key-1
```

日志和费用估算：

模型调用会写入：

```text
logs/requests.jsonl
```

也可以通过接口查看最近日志：

```text
GET /api/v1/logs/requests?limit=20
```

## 7. 工具调用：内部 function calling 与 MCP

当前工具系统支持两种工具来源：

```text
internal
  项目内部 Python 函数，例如 weather_or_mock。

mcp
  通过 MCP stdio server 动态发现和调用的外部工具。
```

查看当前可用工具：

```text
GET /api/v1/tools
```

直接调用内部工具：

```json
{
  "name": "weather_or_mock",
  "arguments": {
    "city": "杭州"
  }
}
```

启用本项目自带的 MCP demo server：

```text
MCP_SERVERS_JSON={"demo":{"command":"python","args":["examples/mcp_weather_server.py"],"env":{}}}
```

重启服务后，再访问：

```text
GET /api/v1/tools
```

你会看到一个 MCP 工具：

```text
mcp__demo__mcp_weather
```

直接调用 MCP 工具：

```json
{
  "name": "mcp__demo__mcp_weather",
  "arguments": {
    "city": "杭州"
  }
}
```

理解重点：

```text
OpenAI-style tools/function calling
  负责让模型表达“我要调用哪个工具、参数是什么”。

internal function
  是后端自己实现的 Python 函数。

MCP
  是外部工具服务协议，AI Gateway 作为 MCP client 去发现和调用 MCP server 的工具。
```

## 8. 本地 Agent 工具箱

当前还内置了一组更接近 Claude Code / Codex 的本地工具：

```text
read_file          读文件
write_file         写文件，默认关闭
search_code        搜索代码
run_command        运行命令，默认关闭
install_dependency 安装依赖，默认关闭
image_info         查看图片信息
start_service      启动服务，默认关闭
browser_fetch      抓取 URL 文本，默认关闭
```

安全边界：

```text
TOOL_WORKSPACE_ROOT=.
```

表示文件读写只能发生在当前项目目录内。

启用高风险工具：

```text
ENABLE_WRITE_TOOLS=true
ENABLE_COMMAND_TOOLS=true
ENABLE_DEPENDENCY_TOOLS=true
ENABLE_BROWSER_TOOLS=true
ALLOWED_COMMANDS=python,pip,uvicorn,rg
```

建议学习时按需打开，不要一次全开。

直接调用读文件：

```json
{
  "name": "read_file",
  "arguments": {
    "path": "app/main.py"
  }
}
```

搜索代码：

```json
{
  "name": "search_code",
  "arguments": {
    "pattern": "chat_with_tools",
    "path": "app",
    "max_results": 20
  }
}
```

运行命令：

```json
{
  "name": "run_command",
  "arguments": {
    "cmd": ["python", "-m", "compileall", "app"],
    "cwd": ".",
    "timeout_seconds": 20
  }
}
```

查看图片：

```json
{
  "name": "image_info",
  "arguments": {
    "path": "assets/demo.png",
    "include_base64": false
  }
}
```

启动服务：

```json
{
  "name": "start_service",
  "arguments": {
    "cmd": ["python", "-m", "uvicorn", "app.main:app", "--port", "8010"],
    "cwd": "."
  }
}
```

抓取 URL：

```json
{
  "name": "browser_fetch",
  "arguments": {
    "url": "https://example.com",
    "timeout_seconds": 10
  }
}
```

结构化抽取示例：

```json
{
  "text": "张三，28岁，电话13800000000，想咨询AI课程",
  "schema_name": "lead",
  "provider": "qwen",
  "model": "qwen-plus",
  "temperature": 0
}
```

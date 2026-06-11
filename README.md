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

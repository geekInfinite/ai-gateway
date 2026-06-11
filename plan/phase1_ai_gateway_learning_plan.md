# 第 1 阶段学习方案：AI 应用基础与模型 API

## 1. 阶段目标

本阶段目标是基于当前项目逐步实现一个 `ai-gateway` 服务，使你能够独立完成一个支持普通对话、流式输出、结构化输出、工具调用、请求日志和费用估算的 AI 后端。

当前项目已经具备的基础：

- `llm_client.py`：统一封装 OpenAI / DeepSeek / Qwen / custom OpenAI-compatible 接口。
- `example_usage.py`：演示普通对话、流式对话、多轮对话。
- `.env.example`：管理不同模型供应商的 API Key 和 base_url。
- `README.md`：已有最小使用说明。

接下来的学习重点不是一次性写完所有代码，而是围绕当前 `LLMClient` 一层层增加工程能力。每完成一个小功能，都要读懂代码、跑通接口、总结原理。

## 2. 推荐工程结构

建议逐步把当前脚本项目演进成如下结构：

```text
AI_Agent/
  app/
    main.py
    schemas.py
    llm/
      client.py
      pricing.py
      prompts.py
    services/
      chat_service.py
      extract_service.py
      tool_service.py
    logs/
      request_log.py
  docs/
    model_api_comparison.md
    prompt_records.md
  prompts/
    chat_v1.md
    extract_lead_v1.md
    tool_weather_v1.md
  logs/
    requests.jsonl
  llm_client.py
  example_usage.py
  requirements.txt
  README.md
```

说明：

- `app/main.py`：FastAPI 入口，负责注册接口。
- `app/schemas.py`：Pydantic 请求和响应模型。
- `app/services/`：业务逻辑层，把接口和模型调用分开。
- `app/llm/`：模型调用、费用估算、prompt 管理等基础能力。
- `docs/`：模型 API 对比表和 prompt 效果记录。
- `prompts/`：可版本管理的 prompt 模板。
- `logs/`：请求日志和运行记录。

## 3. 学习路线

### 第 1 步：整理当前 LLMClient

目标：确认你已经理解当前模型调用封装。

需要掌握：

- `provider`、`model`、`api_key`、`base_url` 的关系。
- 什么是 OpenAI-compatible API。
- 为什么不同模型供应商可以复用同一个 SDK。
- `messages` 中 `system`、`user`、`assistant` 三种角色的含义。
- 普通响应和流式响应的区别。

建议实践：

- 用 `qwen` 跑通一次普通对话。
- 用 `deepseek` 跑通一次普通对话。
- 用 `stream_ask` 观察流式输出。
- 修改 `temperature`，观察输出稳定性的变化。

阶段总结问题：

```text
1. base_url 的作用是什么？
2. model 名称为什么不能写死？
3. system prompt 和 user prompt 有什么区别？
4. stream=True 后，SDK 返回值和普通请求有什么不同？
```

### 第 2 步：FastAPI 基础服务化

目标：把命令行调用升级成后端服务。

需要实现：

```text
GET  /health
POST /chat
```

建议新增依赖：

```text
fastapi
uvicorn
pydantic
```

建议新增文件：

```text
app/main.py
app/schemas.py
app/services/chat_service.py
```

接口示例：

```http
POST /chat
Content-Type: application/json

{
  "message": "请解释什么是大模型 API",
  "provider": "qwen",
  "model": "qwen-plus",
  "temperature": 0.3
}
```

你要重点学习：

- FastAPI 如何定义路由。
- Pydantic 如何校验请求体。
- 路由层和 service 层为什么要分开。
- `.env` 如何在服务启动时加载。
- 后端服务如何返回稳定 JSON。

阶段总结问题：

```text
1. FastAPI 里的 BaseModel 解决什么问题？
2. 为什么不要把所有逻辑都写在路由函数里？
3. /health 接口在真实项目里有什么用途？
```

### 第 3 步：SSE 流式输出

目标：实现服务端流式返回模型输出。

需要实现：

```text
POST /chat/stream
```

推荐先使用 SSE，不急着使用 WebSocket。SSE 适合模型文本生成，因为模型输出通常是服务端单向持续推送。

核心代码形态：

```python
from fastapi.responses import StreamingResponse

def event_generator():
    for chunk in client.stream_chat(messages):
        yield f"data: {chunk}\n\n"

return StreamingResponse(event_generator(), media_type="text/event-stream")
```

你要重点学习：

- Python 生成器 `yield`。
- FastAPI `StreamingResponse`。
- SSE 的 `data: xxx\n\n` 格式。
- 模型 SDK 的 stream 和 HTTP stream 的关系。
- 流式接口如何处理结束、异常和客户端断开。

阶段总结问题：

```text
1. 普通 HTTP 响应和 StreamingResponse 有什么区别？
2. SSE 为什么适合聊天生成？
3. 模型流式 chunk 和浏览器收到的 SSE event 是同一个东西吗？
4. 流式输出时如何记录完整回答？
```

### 第 4 步：结构化输出与 JSON Schema

目标：让模型输出可被程序稳定使用的 JSON。

需要实现：

```text
POST /extract
```

示例输入：

```json
{
  "text": "张三，28岁，电话13800000000，想咨询AI课程",
  "schema_name": "lead"
}
```

示例输出：

```json
{
  "name": "张三",
  "age": 28,
  "phone": "13800000000",
  "intent": "咨询AI课程"
}
```

建议新增：

```text
app/services/extract_service.py
```

你要重点学习：

- JSON Schema 如何约束模型输出。
- Pydantic 如何在程序侧校验结果。
- 为什么结构化抽取建议使用 `temperature=0`。
- 为什么模型返回 JSON 后仍然需要校验。
- 如何处理模型返回非法 JSON 的情况。

阶段总结问题：

```text
1. JSON Schema 和 Pydantic 分别负责什么？
2. 为什么不能完全相信模型说自己会返回 JSON？
3. 抽取任务和聊天任务的参数设置有什么不同？
4. 如果模型少返回一个字段，后端应该怎么办？
```

### 第 5 步：工具调用 Function Calling

目标：理解模型如何请求调用工具，以及后端如何执行工具。

先实现一个 mock 天气工具：

```text
GET /tools/weather_or_mock?city=杭州
```

示例输出：

```json
{
  "city": "杭州",
  "weather": "多云",
  "temperature": 26,
  "source": "mock"
}
```

然后实现带工具调用的聊天：

```text
POST /chat/with-tools
```

工具调用流程：

```text
用户提问
  -> 模型判断是否需要调用工具
  -> 后端解析 tool call
  -> 后端执行 Python 函数
  -> 把工具结果发回模型
  -> 模型生成最终自然语言回答
```

你要重点学习：

- `tools` 参数如何描述函数。
- tool schema 中 `name`、`description`、`parameters` 的作用。
- 模型不会真的执行工具，真正执行工具的是后端。
- 工具调用通常需要两次模型请求。
- 工具结果为什么还要再发给模型总结。

阶段总结问题：

```text
1. Function Calling 中的 function 是谁执行的？
2. tools 参数和普通 prompt 描述工具有什么区别？
3. 为什么工具调用结果需要再次发给模型？
4. 如果模型传入了错误的工具参数，后端应该怎么办？
```

### 第 6 步：Token、耗时、费用估算和请求日志

目标：从 demo 进入工程化后端。

每次请求建议记录：

```json
{
  "provider": "qwen",
  "model": "qwen-plus",
  "endpoint": "/chat",
  "prompt_tokens": 123,
  "completion_tokens": 456,
  "total_tokens": 579,
  "latency_ms": 2100,
  "estimated_cost": 0.0012,
  "created_at": "2026-06-10T12:00:00+08:00"
}
```

建议先写入本地 JSONL 文件：

```text
logs/requests.jsonl
```

建议新增：

```text
app/llm/pricing.py
app/logs/request_log.py
```

你要重点学习：

- `prompt_tokens`、`completion_tokens`、`total_tokens` 的含义。
- token 和字符数的区别。
- 不同模型为什么要有不同价格配置。
- 流式响应时 token 统计可能有什么特殊情况。
- 日志中哪些信息不应该记录，例如 API Key 和敏感原文。

阶段总结问题：

```text
1. prompt_tokens 和 completion_tokens 分别是什么？
2. 为什么中文字符数不等于 token 数？
3. 费用估算为什么必须绑定 provider 和 model？
4. 请求日志对调试和成本控制有什么帮助？
```

### 第 7 步：超时、重试和限流

目标：让服务具备基本稳定性保护。

建议实现顺序：

```text
1. timeout
2. retry
3. rate limit
```

你要重点学习：

- timeout 解决“请求一直卡住”的问题。
- retry 解决“临时网络错误或服务端短暂失败”的问题。
- rate limit 解决“请求过多导致成本或服务压力失控”的问题。
- 哪些错误可以重试，哪些错误不应该重试。
- 为什么重试要设置最大次数和退避时间。

阶段总结问题：

```text
1. 为什么不能所有失败都无限重试？
2. timeout 和 retry 的职责有什么不同？
3. 429 状态码通常表示什么？
4. 限流是在保护用户、服务端，还是模型供应商额度？
```

### 第 8 步：Prompt 模板与版本管理

目标：把 prompt 从散落字符串变成可维护资产。

建议新增：

```text
prompts/chat_v1.md
prompts/extract_lead_v1.md
prompts/tool_weather_v1.md
docs/prompt_records.md
```

每条 prompt 记录建议包含：

```text
编号：
任务：
模型：
参数：
输入样例：
输出结果：
问题：
改进：
结论：
```

你要重点学习：

- prompt 为什么需要版本号。
- prompt 修改为什么要记录模型、参数和样例。
- 同一个 prompt 在不同模型上为什么效果不同。
- prompt 示例本质上也是一种测试用例。

## 4. 一周节奏建议

### 第 1 天

- 整理当前 `LLMClient`。
- 新建 FastAPI 项目骨架。
- 实现 `/health` 和 `/chat`。
- 跑通一次完整 HTTP 调用。

### 第 2 天

- 实现 `/chat/stream`。
- 学习 SSE 和 `StreamingResponse`。
- 用浏览器、curl 或简单前端观察流式效果。

### 第 3 天

- 实现 `/extract`。
- 学习 JSON Schema 和 Pydantic 校验。
- 准备 3 个结构化抽取样例。

### 第 4 天

- 实现 `/tools/weather_or_mock`。
- 实现 `/chat/with-tools`。
- 跑通一次工具调用闭环。

### 第 5 天

- 加入 token、耗时、费用估算。
- 写入 `logs/requests.jsonl`。
- 学会查看请求成本和延迟。

### 第 6 天

- 加入 timeout、retry、简单限流。
- 整理错误处理。
- 完善 README 启动和接口示例。

### 第 7 天

- 完成模型 API 对比表。
- 完成 10 个 prompt 示例与效果记录。
- 写一份阶段复盘，总结自己真正掌握的点和仍不清楚的点。

## 5. 让 AI 帮你写代码的推荐提示词

### 实现 FastAPI 基础服务

```text
请基于当前工程实现 ai-gateway 的第一步：FastAPI 基础服务。

要求：
1. 保留现有 llm_client.py 的核心逻辑，不要大改。
2. 新增 app/main.py、app/schemas.py、app/services/chat_service.py。
3. 实现 GET /health 和 POST /chat。
4. 每个关键函数加适合初学者理解的中文注释。
5. 代码要能通过 uvicorn app.main:app --reload 启动。
6. 实现后告诉我每个文件的作用，以及我应该重点学习哪些知识点。
```

### 实现 SSE 流式接口

```text
请继续实现 /chat/stream，使用 SSE 返回模型流式输出。

要求：
1. 使用 FastAPI StreamingResponse。
2. 每个 chunk 使用 SSE 格式返回。
3. 解释生成器、StreamingResponse、SSE data 格式之间的关系。
4. 保持代码适合初学者阅读。
```

### 实现结构化抽取

```text
请继续实现 /extract 接口。

要求：
1. 使用 Pydantic 定义请求和响应模型。
2. 使用 JSON Schema 或 response_format 约束模型输出。
3. 模型输出后再用 Pydantic 做程序侧校验。
4. 给出 3 个测试样例。
5. 解释 JSON Schema 和 Pydantic 的区别。
```

### 实现工具调用

```text
请继续实现工具调用功能。

要求：
1. 先实现 /tools/weather_or_mock。
2. 再实现 /chat/with-tools。
3. 使用模型 Function Calling / tools 能力。
4. 演示模型请求调用工具、后端执行工具、模型总结工具结果的完整流程。
5. 解释工具调用中模型和后端各自负责什么。
```

### 实现日志和费用估算

```text
请继续实现请求日志和费用估算。

要求：
1. 每次请求记录 provider、model、endpoint、token、耗时、费用估算。
2. 日志写入 logs/requests.jsonl。
3. 不要记录 API Key。
4. 代码中解释 prompt_tokens、completion_tokens、total_tokens 的含义。
```

## 6. 最终交付物清单

完成本阶段后，项目中应包含：

- FastAPI 项目 `ai-gateway`。
- `/chat` 普通对话接口。
- `/chat/stream` 流式输出接口。
- `/extract` 结构化抽取接口。
- `/tools/weather_or_mock` mock 工具接口。
- `/chat/with-tools` 工具调用演示接口。
- 请求日志 `logs/requests.jsonl`。
- 模型 API 对比表 `docs/model_api_comparison.md`。
- 10 个 prompt 示例与效果记录 `docs/prompt_records.md`。
- 完整 README，包含启动方式、接口示例和学习总结。

## 7. 模型 API 对比表建议字段

建议在 `docs/model_api_comparison.md` 中记录：

```text
供应商
模型名
base_url
是否 OpenAI-compatible
是否支持 streaming
是否支持 JSON 输出
是否支持 tools / function calling
上下文窗口
价格
响应速度体感
适合场景
踩坑记录
```

至少对比两个模型供应商，例如：

- Qwen
- DeepSeek

如果你后续有 OpenAI Key，也可以加入 OpenAI。

## 8. Prompt 示例与效果记录建议

建议准备 10 个 prompt，覆盖以下类型：

- 普通问答。
- 代码解释。
- 学习计划生成。
- 文本摘要。
- 信息抽取。
- JSON 结构化输出。
- 分类判断。
- 改写润色。
- 工具调用意图识别。
- 多轮上下文对话。

每个 prompt 都要记录：

```text
Prompt 版本：
使用模型：
temperature：
输入：
输出：
结果评价：
发现的问题：
下一版改进方向：
```

## 9. 学习方式建议

推荐你的节奏是：

```text
AI 写一个小模块
  -> 你先跑通
  -> 再逐行读代码
  -> 改 1 到 2 个参数观察变化
  -> 写 5 到 10 行总结
  -> 再进入下一个模块
```

不要只看生成结果。真正的学习点在于：

- 为什么这么分层。
- 请求和响应数据如何流动。
- 模型不稳定时后端如何兜底。
- 哪些逻辑属于模型，哪些逻辑必须由程序负责。
- 如何记录、观察、优化一个 AI 后端。

## 10. 下一步建议

下一步最适合先实现 FastAPI 骨架和 `/chat` 接口。这个任务难度适中，可以把当前命令行模型调用自然升级成后端服务，也能为后面的流式输出、结构化抽取和工具调用打好基础。

# 企业版 Agent 会话记忆开发设计方案

## 1. 目标

当前项目已经具备：

- OpenAI 兼容模型调用封装。
- FastAPI API 层。
- `/chat` 普通聊天接口。
- `/chat/with-tools` 工具调用接口。
- 内部工具与 MCP 工具注册机制。
- JSONL 请求日志。

下一阶段目标是把当前“调用方手动传 `history`”的无状态聊天，升级为企业 Agent 常见的有状态会话系统：

```text
conversation_id -> 后端自动查询历史 -> 构造上下文 -> 调用模型/工具 -> 保存新消息
```

这样可以逐步支持：

- ChatGPT/Codex 类连续对话体验。
- 会话列表与消息历史。
- 工具调用审计。
- token、费用、耗时统计。
- 后续扩展摘要记忆、RAG、权限、多租户。

## 2. 当前代码现状

当前 `request.history` 只来自 API 请求体：

```python
messages = LLMClient.build_messages(
    user_prompt=request.message,
    system_prompt=request.system_prompt,
    history=[item.model_dump() for item in request.history],
)
```

也就是说：

- 后端不会自动保存每轮用户消息。
- 后端不会自动保存模型回复。
- `logs/requests.jsonl` 只记录调用元数据，不是聊天历史。
- 如果要连续对话，当前必须由前端或调用方每次手动带上 `history`。

当前模式属于无状态 API：

```text
client -> history + message -> backend -> LLM -> answer
```

企业版目标模式应该是有状态 API：

```text
client -> conversation_id + message
backend -> DB 查询历史 -> LLM/tools -> DB 保存结果 -> answer
```

## 3. 推荐总体架构

```text
API 层
  app/api/routes/chat.py
  app/api/routes/conversations.py

Service 层
  app/services/chat_service.py
  app/services/tool_service.py
  app/services/conversation_service.py
  app/services/context_service.py

Repository / DB 层
  app/db/session.py
  app/db/models.py
  app/repositories/conversation_repository.py
  app/repositories/message_repository.py
  app/repositories/tool_call_repository.py

存储层
  SQLite       本地开发与学习阶段
  PostgreSQL  企业生产环境
  Redis       后续用于缓存、限流、异步任务状态
  Vector DB   后续用于 RAG、长期记忆、知识库检索
```

第一阶段建议使用 SQLite 起步，但模型设计按照 PostgreSQL 兼容思路编写，后续迁移成本更低。

## 4. 数据模型设计

### 4.1 conversations

用于保存一次会话的元数据。

```text
id              string / UUID
user_id         string
title           string
status          active / archived / deleted
created_at      datetime
updated_at      datetime
metadata_json   JSON
```

说明：

- `id` 作为 `conversation_id` 返回给前端。
- `user_id` 用于后续多用户、多租户、权限隔离。
- `title` 可由首轮问题截断生成，后续也可由模型自动总结。
- `metadata_json` 用于扩展业务字段，避免频繁改表。

### 4.2 messages

用于保存会话中的每一条消息。

```text
id                  string / UUID
conversation_id     string / UUID
role                system / user / assistant / tool
content             text
provider            string
model               string
prompt_tokens        int
completion_tokens    int
total_tokens         int
created_at          datetime
metadata_json        JSON
```

说明：

- `role=user` 保存用户输入。
- `role=assistant` 保存模型最终回复。
- `role=tool` 可选保存工具返回内容，或者只放入 `tool_calls` 表。
- token 字段便于后续做计费、成本分析和上下文裁剪。

### 4.3 tool_calls

用于保存工具调用审计。

```text
id                      string / UUID
conversation_id         string / UUID
assistant_message_id    string / UUID nullable
tool_name               string
arguments_json          JSON
result_json             JSON
status                  success / failed
latency_ms              int
error_code              string nullable
created_at              datetime
```

说明：

- 记录模型请求了什么工具。
- 记录工具参数和执行结果。
- 对写文件、执行命令、调用外部 API 等高风险能力非常重要。

## 5. API 设计

### 5.1 新增会话接口

```text
POST   /api/v1/conversations
GET    /api/v1/conversations
GET    /api/v1/conversations/{conversation_id}
GET    /api/v1/conversations/{conversation_id}/messages
DELETE /api/v1/conversations/{conversation_id}
```

### 5.2 改造聊天接口

保留现有接口路径：

```text
POST /api/v1/chat
POST /api/v1/chat/with-tools
```

请求体新增 `conversation_id`：

```json
{
  "conversation_id": "可选，不传则新建会话",
  "message": "请读取 README.md 并总结",
  "provider": "qwen",
  "model": "qwen-plus",
  "temperature": 0.3
}
```

响应体新增 `conversation_id` 和 `message_id`：

```json
{
  "conversation_id": "conv_xxx",
  "message_id": "msg_xxx",
  "answer": "...",
  "provider": "qwen",
  "model": "qwen-plus",
  "usage": {},
  "tool_calls": []
}
```

### 5.3 `history` 字段定位

当前 `request.history` 可以保留，但建议定位为兼容字段：

```text
临时外部上下文 / 兼容旧接口
```

企业标准主路径应改为：

```text
conversation_id -> 后端查库 -> 自动拼 history
```

## 6. Service 层设计

### 6.1 conversation_service.py

职责：

- 创建会话。
- 查询会话。
- 查询会话消息。
- 追加用户消息。
- 追加助手消息。
- 更新会话标题与更新时间。

建议函数：

```python
def create_conversation(user_id: str, title: str | None = None) -> Conversation:
    ...

def get_or_create_conversation(conversation_id: str | None, user_id: str) -> Conversation:
    ...

def append_user_message(conversation_id: str, content: str) -> Message:
    ...

def append_assistant_message(
    conversation_id: str,
    content: str,
    provider: str,
    model: str,
    usage: dict | None = None,
) -> Message:
    ...
```

### 6.2 context_service.py

职责：

- 从数据库消息构造 OpenAI-style messages。
- 合并 system prompt、历史消息和当前用户输入。
- 控制上下文长度。
- 后续支持摘要记忆。

第一阶段建议实现简单消息条数裁剪：

```text
system_prompt
+ 最近 MAX_HISTORY_MESSAGES 条历史消息
+ 当前 user message
```

后续升级为 token 预算裁剪：

```text
max_context_tokens = model_context_limit - max_output_tokens - safety_margin
```

### 6.3 chat_service.py 改造流程

目标流程：

```text
1. 获取或创建 conversation
2. 保存当前 user message
3. 从数据库读取历史消息
4. context_service 构造 messages
5. 调用 LLM
6. 保存 assistant message
7. 写 request log
8. 返回 answer + conversation_id + message_id
```

### 6.4 tool_service.py 改造流程

目标流程：

```text
1. 获取或创建 conversation
2. 保存当前 user message
3. 从数据库读取历史消息
4. 构造 messages + tools
5. 第一次请求模型
6. 如果模型返回 tool_calls：
     6.1 执行 execute_tool()
     6.2 保存 tool_call 审计记录
     6.3 把工具结果追加到 messages
     6.4 第二次请求模型生成最终回答
7. 保存 assistant final answer
8. 写 request log
9. 返回 answer + conversation_id + tool_calls
```

## 7. 配置设计

建议新增 `.env` 配置：

```env
DATABASE_URL=sqlite:///./data/ai_agent.db
MAX_HISTORY_MESSAGES=20
```

生产环境示例：

```env
DATABASE_URL=postgresql+psycopg://user:password@host:5432/ai_agent
MAX_HISTORY_MESSAGES=30
```

后续可增加：

```env
MAX_CONTEXT_TOKENS=12000
ENABLE_CONVERSATION_SUMMARY=true
CONVERSATION_SUMMARY_TRIGGER_MESSAGES=40
```

## 8. 推荐目录结构

```text
app/
  api/
    routes/
      chat.py
      conversations.py
  db/
    __init__.py
    session.py
    models.py
  repositories/
    __init__.py
    conversation_repository.py
    message_repository.py
    tool_call_repository.py
  services/
    chat_service.py
    tool_service.py
    conversation_service.py
    context_service.py
  schemas.py
```

## 9. 开发顺序

建议按以下顺序补代码：

1. 新增 `DATABASE_URL` 和 `MAX_HISTORY_MESSAGES` 配置。
2. 引入 SQLAlchemy 2.x。
3. 新增 `app/db/session.py`。
4. 新增 `app/db/models.py`，定义 `Conversation`、`Message`、`ToolCall`。
5. 新增 repository 层。
6. 新增 conversation 相关 Pydantic schema。
7. 新增 `/conversations` 路由。
8. 改造 `/chat` 支持 `conversation_id`。
9. 改造 `/chat/with-tools` 支持 `conversation_id`。
10. 实现 `context_service` 的最近消息裁剪。
11. 实现工具调用审计落库。
12. 补充基础测试。
13. 后续再做摘要记忆、RAG、权限、多租户。

## 10. 企业版后续演进

### 10.1 摘要记忆

当会话消息过长时，将早期消息压缩成摘要：

```text
conversation_summary + 最近 N 条消息 + 当前用户消息
```

摘要可保存在：

```text
conversations.metadata_json.summary
```

或单独建表：

```text
conversation_summaries
```

### 10.2 RAG / 长期记忆

聊天历史数据库不能替代知识库检索。

推荐分层：

```text
PostgreSQL:
  会话、消息、用户、权限、审计

Vector DB:
  文档 chunk、知识库、长期记忆、用户偏好

Object Storage:
  附件、图片、文件产物
```

### 10.3 权限与审计

企业 Agent 必须考虑：

- `user_id` 与 `tenant_id`。
- 会话隔离。
- 工具权限。
- 高风险工具人工确认。
- 敏感信息脱敏。
- 工具调用审计。
- API Key / OAuth / SSO。

### 10.4 异步任务

长时间工具调用、文件处理、批量任务可以引入：

```text
Redis + Celery / RQ / Dramatiq
```

短期内不建议过早引入，先把同步链路打稳。

## 11. 阶段验收标准

第一阶段完成后，应满足：

- 不传 `conversation_id` 时自动创建新会话。
- 传 `conversation_id` 时自动加载历史消息。
- `/conversations/{id}/messages` 能看到完整历史。
- `/chat` 能连续对话。
- `/chat/with-tools` 能连续对话并保存工具调用。
- `request.history` 不再是主路径，只作为兼容字段存在。
- 日志、消息、工具调用三类数据边界清晰。

## 12. 总结

当前项目下一步最关键的企业化升级不是先做复杂 Agent，而是先补齐：

```text
conversation_id + 数据库消息历史 + 上下文构造 + 工具调用审计
```

这一步完成后，项目就会从“学习版 LLM API Demo”升级为“可继续扩展的企业 Agent 后端骨架”。

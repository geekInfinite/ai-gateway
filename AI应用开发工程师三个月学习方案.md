# AI 应用开发工程师三个月学习方案

生成日期：2026-06-08  
适用对象：GNSS 位置服务公司研发效能工程师，已有 Java、C++、Python、Vue 经验，希望 3 个月内转向 AI 应用开发岗位。

## 1. 目标岗位画像

AI 应用开发工程师不是纯算法研究岗，核心价值是把大模型能力接入真实业务系统，做出可上线、可评估、可观测、可迭代的 AI 产品。结合近期招聘信息与主流技术文档，当前岗位高频要求集中在：

1. 大模型 API 与应用后端：OpenAI、Claude、Gemini、DeepSeek、Qwen、GLM、Kimi 等模型接入，流式响应，函数调用，结构化输出，成本与延迟控制。
2. Prompt Engineering 与 Context Engineering：提示词模板、角色约束、Few-shot、输出格式约束、长上下文管理、上下文压缩、记忆机制。
3. RAG 知识库问答：文档解析、切分、Embedding、向量检索、混合检索、Rerank、引用溯源、评估与调优。
4. Agent 与工作流编排：Tool Calling、任务规划、反思、记忆、多 Agent 协作、人类审批、失败重试、工具权限控制。
5. MCP 与工具生态：通过 Model Context Protocol 把模型与外部工具、数据库、文件系统、业务 API 连接起来。
6. AI 工程化：FastAPI/Spring Boot 服务化、异步任务、队列、缓存、数据库、Docker、Kubernetes、CI/CD、日志、监控。
7. LLMOps：Prompt 版本管理、Trace、评估集、自动化回归测试、线上反馈闭环、成本统计、质量监控。
8. 安全与合规：Prompt Injection 防护、敏感信息脱敏、工具调用权限、内容安全、数据隔离、审计。
9. 前端产品能力：Vue/React 聊天界面、流式输出、引用卡片、文件上传、审批流、Agent 状态可视化。
10. 业务落地能力：能把行业知识、业务流程和 AI 能力结合，交付可演示、可部署、可解释的系统。

## 2. 招聘要求与技能映射

| 招聘关键词 | 需要掌握的能力 | 推荐技术栈 | 你的迁移优势 |
|---|---|---|---|
| 大模型应用开发 | 模型 API、流式响应、结构化输出、函数调用 | Python、FastAPI、OpenAI SDK、DashScope/Qwen、DeepSeek API、LiteLLM | Python/Java 后端经验可直接迁移 |
| RAG/知识库 | 文档解析、Chunking、Embedding、向量库、Rerank、引用 | LangChain、LlamaIndex、Milvus、Qdrant、pgvector、Elasticsearch、bge/e5、bge-reranker | GNSS 文档、运维知识库、接口文档可做项目素材 |
| Agent | 工具调用、规划、记忆、工作流、人类审批 | LangGraph、OpenAI Agents SDK、AutoGen、CrewAI、Semantic Kernel | 研发效能场景天然适合做 Agent |
| MCP | 标准化工具接入、资源暴露、权限边界 | MCP Python/TypeScript SDK、stdio/SSE/HTTP transport | 可封装 Git、CI、日志、定位服务 API |
| AI 工程化 | 服务化、鉴权、队列、容器、部署、监控 | FastAPI、Spring Boot、Redis、PostgreSQL、Celery/RQ、Docker、K8s、Prometheus | 研发效能工程经验很强 |
| LLMOps | Trace、评估、Prompt 管理、质量回归 | Langfuse、LangSmith、Arize Phoenix、Ragas、OpenTelemetry | 研发效能背景与测试/流水线能力高度匹配 |
| 前端交互 | Chat UI、文件上传、流式渲染、引用展示 | Vue 3、TypeScript、SSE/WebSocket、Element Plus/Naive UI | 已有 Vue 经验 |
| 安全治理 | 注入防护、权限、审计、脱敏、沙箱 | Guardrails、Pydantic、OPA、JWT、RBAC | 企业级工程意识是加分项 |

## 3. 技术知识全景

### 3.1 大模型基础

必须理解的概念：

- Token、上下文窗口、Temperature、Top-p、Stop、最大输出长度。
- Chat Completions、Responses/Agents 类 API、流式输出、JSON/Schema 约束输出。
- Function Calling/Tool Calling：模型决定何时调用工具，应用负责执行工具并回填结果。
- Embedding：把文本转为向量，用于语义检索、聚类、相似度匹配。
- Rerank：对初步召回结果重新排序，提高 RAG 答案质量。
- 微调/SFT/LoRA/RLHF/RLAIF：AI 应用岗不一定要精通训练，但要知道何时优先用 Prompt、RAG、微调。
- 多模态：图片、语音、文档、地图截图、轨迹图等输入输出形式。
- 成本模型：输入 Token、输出 Token、Embedding、Rerank、缓存、并发、延迟。

### 3.2 Prompt 与上下文工程

需要能独立完成：

- 编写系统提示词：角色、边界、任务步骤、输出格式、错误处理。
- Few-shot 示例设计：通过正反例约束模型行为。
- 结构化输出：JSON Schema、Pydantic 校验、失败重试。
- 长上下文管理：摘要、滑动窗口、重要事实记忆、用户画像。
- Prompt 版本管理：每次修改都能记录原因、对比效果。
- 防注入：识别“忽略之前指令”“泄露系统提示词”“伪造工具返回”等攻击。

### 3.3 RAG 核心链路

标准链路：

1. 数据接入：PDF、Word、Markdown、HTML、代码仓库、数据库、API、工单、日志。
2. 数据清洗：去噪、表格处理、标题层级、元数据保留。
3. 文档切分：固定窗口、按标题切分、语义切分、Parent-Child Chunk。
4. 向量化：选择 Embedding 模型，批量入库。
5. 检索：向量检索、BM25、混合检索、元数据过滤。
6. Rerank：对 TopK 结果重排。
7. 生成：把检索结果作为上下文，要求引用来源。
8. 评估：答案正确性、上下文相关性、召回率、幻觉率、延迟、成本。
9. 监控：线上问题采样、bad case 归因、数据更新。

重点技术：

- 向量数据库：Milvus、Qdrant、Weaviate、Pinecone、pgvector。
- 搜索引擎：Elasticsearch/OpenSearch，适合混合检索。
- 文档解析：Unstructured、MinerU、marker、PyMuPDF、python-docx。
- RAG 框架：LangChain、LlamaIndex。
- 评估工具：Ragas、DeepEval、Langfuse eval、LangSmith eval。

### 3.4 Agent 与工作流

岗位最常见的 Agent 能力：

- 工具调用：数据库查询、HTTP API、地图服务、代码搜索、工单系统、CI/CD。
- 规划与执行：把复杂任务拆解为多个步骤。
- 状态管理：保存任务进度、对话上下文、工具结果。
- 记忆机制：短期记忆、长期记忆、用户偏好、业务事实。
- Human-in-the-loop：高风险操作前让人审批。
- 多 Agent：研究员、执行员、审查员、总结员分工协作。
- 错误恢复：工具失败重试、超时降级、模型异常兜底。
- 可观测性：记录每次模型调用、工具调用、输入输出、耗时、成本。

推荐学习顺序：

1. 先用原生 Tool Calling 写一个小 Agent。
2. 再用 LangGraph 做有状态工作流。
3. 再接入 MCP，把工具能力标准化。
4. 最后加入 Trace、评估、审批、安全策略。

### 3.5 MCP

MCP 是当前 Agent 工程化岗位里越来越常见的关键词。它的价值是让 AI 客户端以统一协议发现和调用外部工具、资源与提示词模板。

需要掌握：

- MCP Server 与 MCP Client 的关系。
- Tools：可被模型调用的动作，如查询订单、查日志、触发流水线。
- Resources：可读取的上下文资源，如文件、数据库记录、接口文档。
- Prompts：可复用的提示词模板。
- Transport：stdio、SSE、HTTP。
- 安全边界：工具白名单、参数校验、敏感字段过滤、审计日志。

建议项目：封装一个“研发效能 MCP Server”，提供 Git 查询、CI 状态查询、服务日志检索、发布单查询、GNSS 接口文档查询等工具。

### 3.6 AI 工程化与部署

必须能交付的工程能力：

- FastAPI 构建 AI 后端服务，提供 Chat、RAG、Agent、文件上传、反馈接口。
- Vue 构建前端，支持流式输出、引用展示、会话历史、文件管理、Agent 步骤展示。
- PostgreSQL 存储用户、会话、文档元数据、反馈。
- Redis 做缓存、限流、异步任务状态。
- Celery/RQ/Arq 做文档解析和向量化异步任务。
- Docker Compose 本地一键启动。
- Kubernetes 基础部署，理解 HPA、ConfigMap、Secret、Ingress。
- CI/CD：单元测试、集成测试、镜像构建、灰度发布。
- 可观测：日志、Trace、Metrics、成本报表。

### 3.7 安全与质量

AI 应用上线前必须考虑：

- Prompt Injection：外部文档可能诱导模型越权。
- 数据泄露：系统提示词、API Key、用户隐私、企业内部文档。
- 工具越权：模型不能直接执行危险操作，必须有权限与审批。
- 幻觉：答案必须引用来源，不知道就承认不知道。
- 评估集：至少准备 100 条业务问题，覆盖正常、边界、错误、攻击样例。
- 回归测试：Prompt、模型、检索参数变化后自动跑评估。
- 人工反馈：点赞/点踩、纠错、补充标准答案。

## 4. 三个月学习路线

整体节奏：每周 10-15 小时，建议工作日每天 1.5 小时，周末集中 4-6 小时。目标不是“看完课程”，而是每两周产出一个可展示模块。

### 第 1 阶段：AI 应用基础与模型 API（第 1-2 周）

目标：能独立写一个支持流式输出、结构化输出、工具调用的 AI 后端。

学习内容：

- 大模型 API 基本调用：OpenAI/兼容接口、DeepSeek、Qwen、Kimi 至少选两个。
- Chat、Streaming、JSON Schema、Function Calling。
- Token、上下文窗口、成本、超时、重试、限流。
- FastAPI 基础服务化。
- Pydantic 数据校验。
- SSE/WebSocket 流式返回。
- Prompt 基础模板与版本管理。

实践任务：

- 写一个 `ai-gateway` 服务：
  - `/chat`：普通对话。
  - `/chat/stream`：流式输出。
  - `/extract`：从文本中抽取结构化 JSON。
  - `/tools/weather_or_mock`：演示工具调用。
  - 记录每次请求的模型、Token、耗时、费用估算。

交付物：

- 一个 FastAPI 项目。
- 一份模型 API 对比表。
- 10 个 Prompt 示例与效果记录。

### 第 2 阶段：RAG 知识库系统（第 3-5 周）

目标：完成一个可上传文档、可检索、可引用来源、可评估的知识库问答系统。

学习内容：

- 文档解析：PDF、Markdown、HTML、Word。
- Chunk 策略：按标题、固定长度、重叠窗口、Parent-Child。
- Embedding 模型：bge、e5、text-embedding 系列。
- 向量数据库：优先 Qdrant 或 Milvus；轻量项目可用 pgvector。
- 混合检索：BM25 + 向量检索。
- Rerank：bge-reranker 或模型重排。
- RAG 评估：命中率、上下文相关性、答案正确性、幻觉率。

实践任务：

- 建设“GNSS/研发效能知识库助手”：
  - 上传公司公开文档或自造 GNSS 文档样例。
  - 支持接口文档、定位算法说明、部署手册、故障处理 SOP。
  - 答案必须带引用来源。
  - 支持“不知道”的拒答策略。
  - 加入 50 条 QA 评估集。

交付物：

- 一个 RAG 服务。
- 一份 RAG 参数实验表：Chunk 大小、TopK、Rerank 前后效果。
- 一份 bad case 分析文档。

### 第 3 阶段：Agent 与工作流编排（第 6-8 周）

目标：做出一个能调用工具、拆解任务、保存状态、支持人工审批的 Agent。

学习内容：

- Tool Calling 原理与参数校验。
- LangGraph：节点、边、状态、条件分支、Checkpointer。
- OpenAI Agents SDK：Agent、Handoffs、Guardrails、Tracing。
- 多 Agent 分工：Planner、Executor、Reviewer。
- Human-in-the-loop：高风险动作前暂停。
- Agent 失败模式：循环、工具误用、上下文污染、权限过大。

实践任务：

- 建设“研发效能 Agent”：
  - 输入：用户说“帮我分析某服务最近发布失败原因”。
  - Agent 步骤：
    1. 查询发布记录。
    2. 查询 CI 日志。
    3. 查询服务错误日志。
    4. 检索知识库中的故障 SOP。
    5. 给出原因、证据、修复建议。
    6. 如果要触发回滚或重跑流水线，必须人工确认。
  - 工具可先用 mock 数据，后续再接真实系统。

交付物：

- 一个 LangGraph Agent。
- Agent 执行步骤可视化。
- 20 个端到端测试用例。
- 失败重试与人工审批演示。

### 第 4 阶段：MCP 与工具生态（第 9 周）

目标：能写 MCP Server，把内部工具暴露给 AI Agent。

学习内容：

- MCP Tools、Resources、Prompts。
- MCP Server 开发。
- 参数 schema 与权限控制。
- stdio/SSE/HTTP transport。
- MCP 与 LangGraph/Agent 客户端集成。

实践任务：

- 写一个 `devops-mcp-server`：
  - `search_docs(query)`：检索知识库。
  - `get_ci_status(pipeline_id)`：查询流水线状态。
  - `search_logs(service, time_range, keyword)`：查日志。
  - `get_gnss_api_doc(api_name)`：查 GNSS 接口说明。
  - `create_incident_summary(incident_id)`：生成故障摘要。

交付物：

- 一个可运行 MCP Server。
- 工具权限清单。
- 与 Agent 集成的 Demo。

### 第 5 阶段：LLMOps、评估与可观测（第 10-11 周）

目标：让 AI 应用具备“上线感”，能解释质量、成本、延迟、失败原因。

学习内容：

- Langfuse/LangSmith/Phoenix：Trace、Session、Generation、Tool Call。
- Prompt 版本管理。
- 自动化评估：规则评估、人工标注、LLM-as-a-Judge。
- RAG 指标：Context Precision、Context Recall、Faithfulness、Answer Relevancy。
- Agent 指标：任务成功率、工具调用准确率、人工介入率、循环率。
- 线上反馈闭环。

实践任务：

- 为前面的 RAG 与 Agent 接入 Langfuse：
  - 记录模型调用、工具调用、检索结果、最终答案。
  - 建 100 条评估集。
  - 每次修改 Prompt 或检索参数自动跑评估。
  - 输出质量报告。

交付物：

- 一张质量看板。
- 一份评估报告。
- 一套回归测试脚本。

### 第 6 阶段：作品集打磨与面试准备（第 12 周）

目标：把项目包装成可以投递和面试讲清楚的作品。

学习内容：

- AI 应用架构表达。
- RAG/Agent 面试高频问题。
- 项目 README、架构图、Demo 视频。
- 简历关键词优化。
- 行业场景包装。

最终作品建议：

项目名：面向 GNSS 位置服务与研发效能的 AI Agent 平台

核心功能：

- 企业知识库 RAG：支持接口文档、定位服务 SOP、部署文档、故障案例问答。
- 研发效能 Agent：自动分析 CI/CD 失败、日志异常、发布风险。
- MCP 工具服务：统一封装 Git、CI、日志、知识库、GNSS API。
- LLMOps 看板：Trace、质量评估、成本、延迟、用户反馈。
- 前端控制台：Vue 聊天界面、引用来源、Agent 步骤、人工审批。

简历表述示例：

> 独立设计并实现面向 GNSS 位置服务研发效能场景的 AI Agent 平台，基于 FastAPI + Vue + LangGraph + Qdrant + Langfuse 构建 RAG 知识库、工具调用 Agent、MCP 工具服务与评估监控闭环。系统支持文档上传、混合检索、Rerank、引用溯源、CI/日志工具调用、人类审批和质量回归评估，可用于定位服务故障分析、发布失败诊断与研发知识问答。

## 5. 每周详细安排

| 周次 | 主题 | 学习重点 | 必做产出 |
|---|---|---|---|
| 第 1 周 | 模型 API 入门 | Chat、Streaming、JSON 输出、成本统计 | FastAPI AI Gateway |
| 第 2 周 | Tool Calling | 函数调用、参数校验、错误重试、Prompt 模板 | 工具调用 Demo |
| 第 3 周 | 文档处理 | PDF/Markdown 解析、Chunk、元数据 | 文档入库流水线 |
| 第 4 周 | 向量检索 | Embedding、Qdrant/Milvus、TopK、过滤 | 基础 RAG |
| 第 5 周 | RAG 优化 | 混合检索、Rerank、引用、评估集 | 可评估知识库 |
| 第 6 周 | Agent 基础 | LangGraph 状态机、工具节点、条件分支 | 单 Agent 工作流 |
| 第 7 周 | Agent 进阶 | 记忆、多步骤规划、人工审批 | 研发效能 Agent |
| 第 8 周 | 多 Agent 与安全 | Reviewer、Guardrails、权限控制 | 安全 Agent Demo |
| 第 9 周 | MCP | MCP Server、Tools、Resources、Prompts | devops-mcp-server |
| 第 10 周 | LLMOps | Langfuse、Trace、Prompt 版本 | 可观测接入 |
| 第 11 周 | 评估体系 | Ragas、LLM-as-a-Judge、回归测试 | 质量报告 |
| 第 12 周 | 项目包装 | README、架构图、简历、面试题 | 可投递作品集 |

## 6. 推荐技术栈组合

### 主线技术栈

- 后端：Python 3.11+、FastAPI、Pydantic、SQLAlchemy。
- AI 编排：LangGraph、LangChain、OpenAI Agents SDK。
- RAG：Qdrant 或 Milvus、Elasticsearch/OpenSearch、bge/e5 embedding、bge-reranker。
- LLMOps：Langfuse、Ragas、OpenTelemetry。
- 前端：Vue 3、TypeScript、SSE/WebSocket、Element Plus/Naive UI。
- 数据：PostgreSQL、Redis、对象存储 MinIO。
- 部署：Docker Compose、Kubernetes 基础、GitHub Actions/GitLab CI。
- 协议：MCP、REST、SSE。

### 国内求职补充

- 模型平台：阿里云百炼/DashScope、火山方舟、百度千帆、智谱 GLM、Moonshot/Kimi、DeepSeek。
- 国产向量库与云产品：Milvus/Zilliz、腾讯/阿里/华为云向量检索产品。
- 企业集成：钉钉、飞书、企业微信机器人。

## 7. 面试高频问题清单

### RAG

- RAG 的完整流程是什么？
- 为什么 RAG 会答非所问？如何定位问题？
- Chunk 大小如何选择？
- 向量检索和 BM25 有什么区别？为什么要混合检索？
- Rerank 的作用是什么？放在链路哪里？
- 如何减少幻觉？
- 如何让答案带引用来源？
- 如何评估 RAG 系统效果？
- 知识库更新后如何增量索引？

### Agent

- Tool Calling 和普通 API 调用有什么区别？
- Agent 为什么容易陷入循环？如何限制？
- LangGraph 相比简单 ReAct Agent 的优势是什么？
- 什么场景必须 Human-in-the-loop？
- 多 Agent 是否一定比单 Agent 好？
- 如何做工具权限控制？
- Agent 执行失败如何恢复？
- 如何评估 Agent 成功率？

### 工程化

- 如何控制大模型调用成本？
- 如何处理流式输出？
- 如何做并发、限流、重试？
- 如何管理 Prompt 版本？
- 如何做线上 Trace 和质量监控？
- 如何保护 API Key 和内部数据？
- 如何做 AI 应用的自动化测试？

### 你的差异化方向

- 如何把 GNSS 领域知识接入 RAG？
- 如何做定位服务故障诊断 Agent？
- 如何用 AI 提升研发效能？
- 如何把 CI/CD、日志、工单系统封装成工具？
- 如何用研发效能方法建设 LLMOps？

## 8. 每日学习模板

工作日 1.5 小时：

- 20 分钟：读文档或源码。
- 40 分钟：写代码。
- 20 分钟：记录实验结果。
- 10 分钟：总结一个面试问题。

周末 4-6 小时：

- 2 小时：完成一个功能模块。
- 1 小时：写测试和评估。
- 1 小时：整理 README/架构图。
- 1 小时：复盘 bad case。

每周必须输出：

- 一段可运行代码。
- 一份实验记录。
- 一组评估数据。
- 一段可放进简历的项目描述。

## 9. 作品集验收标准

3 个月后至少达到以下水平：

- 能从 0 到 1 搭建一个 AI 应用后端。
- 能解释并实现 RAG 全链路。
- 能做一个有工具调用和状态管理的 Agent。
- 能开发一个简单 MCP Server。
- 能用 Langfuse 或同类工具观察模型、检索、工具调用过程。
- 能构建至少 100 条评估集，并根据结果调优。
- 能用 Vue 做一个基础 AI 控制台。
- 能把系统 Docker Compose 一键启动。
- 能在面试中讲清楚架构、取舍、效果和失败案例。

## 10. 优先级建议

如果时间紧，优先级如下：

1. 必须掌握：模型 API、Prompt、RAG、FastAPI、向量数据库、流式输出。
2. 强烈建议：LangGraph、Tool Calling、Langfuse、Ragas、Docker。
3. 加分项：MCP、多 Agent、人类审批、K8s、混合检索、Rerank。
4. 可后置：模型微调、强化学习、多模态生成、复杂训练框架。

对你来说，最有竞争力的切入点不是“重新变成算法工程师”，而是“懂 AI 应用的新型研发效能工程师”。你已经有后端、多语言、前端和工程化经验，应该把 AI 能力包装进研发流程、位置服务故障分析、知识库、CI/CD 和工具平台里，这比泛泛做聊天机器人更容易形成差异化。

## 11. 参考来源

以下来源用于提炼近期岗位要求与技术趋势：

- HackQuest：高级 AI 应用开发工程师/Agent 架构师，提到 Agent 架构、RAG、Tool Calling、Workflow、Memory、多 Agent 协作。https://www.hackquest.io/jobs/506335
- 天工就业：AI 应用工程师/RAG 工程师，提到 RAG 链路、Agent 编排、对话流程、可观测性与评估体系。https://jobs.tiangong.edu.cn/correcruit/content/id/54911.html
- 新浪招聘信息：AI 应用开发岗位，提到 AI Agent、RAG、Prompt、模型服务 API 对接。https://k.sina.com.cn/article_7857201856_1d45362c001903ciza.html
- 荔枝招聘：大模型应用工程师，提到 AI Agent、RAG 优化、模型工作流编排与业务落地。https://jobs.lizhiinc.com/job/social/detail/7576911295640095018.html
- Siemens Agentic AI Software Engineer JD：提到 LangGraph、LangChain、Semantic Kernel、AutoGen、MCP、RAG、云、Kubernetes、微服务、REST API。https://agentic-engineering-jobs.com/jobs/siemens-senior-agentic-ai-software-engineer-us-hybrid-tnWZVf
- GEICO AI Agent Platform JD：提到 FastAPI、AKS、Agent Skill、Tool Dispatch、Context Management、RAG、Memory、Observability。https://agentic-engineering-jobs.com/jobs/geico-staff-machine-learning-engineer-ai-agent-platform-q6dfCz
- OpenAI Agents SDK 文档：Agent、工具、交接、流式、Trace、Guardrails。https://platform.openai.com/docs/guides/agents-sdk/
- OpenAI Agents SDK Tracing 文档：记录 LLM 生成、工具调用、handoff、guardrail 等事件。https://github.com/openai/openai-agents-python/blob/main/docs/tracing.md
- LangGraph Persistence 文档：状态持久化、checkpoint、人类参与流程。https://langchain-5e9cc07a.mintlify.app/oss/python/langgraph/persistence
- Model Context Protocol 官方仓库：MCP 规范与文档。https://github.com/modelcontextprotocol/modelcontextprotocol
- Langfuse 文档：LLM Observability、Trace、Evaluation、Prompt 与指标。https://langfuse.com/docs


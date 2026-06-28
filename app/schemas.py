"""
FastAPI / service 层共用的数据模型。

这一阶段我们先把“结构化抽取”相关的模型放在这里。

学习重点：
1. Pydantic 模型可以同时服务两个方向：
   - 对外：校验 API 请求和响应数据。
   - 对内：把模型返回的 JSON 再校验一遍，防止脏数据进入程序。
2. JSON Schema 可以从 Pydantic 模型自动生成。
   也就是说，我们只需要维护一份 Python 类型定义，就能得到：
   - 程序侧校验规则。
   - 发给大模型看的结构约束。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


ProviderName = Literal["openai", "deepseek", "qwen", "custom"]
MessageRole = Literal["system", "user", "assistant", "tool"]
ToolSource = Literal["internal", "mcp"]


class HealthResponse(BaseModel):
    """健康检查响应。"""

    status: str = Field(..., description="服务状态")
    app_name: str = Field(..., description="应用名称")
    version: str = Field(..., description="应用版本")
    environment: str = Field(..., description="运行环境")
    timestamp: datetime = Field(..., description="服务端当前 UTC 时间")


class AppConfigResponse(BaseModel):
    """前端启动配置。"""

    chat_response_mode: Literal["complete", "stream"] = Field(
        ...,
        description="前端聊天默认响应模式",
    )
    enable_chat_tools: bool = Field(
        ...,
        description="前端聊天是否默认启用 tools 自动调用流程",
    )


class ChatMessage(BaseModel):
    """一条历史对话消息。

    history 使用这个模型，而不是裸 dict，是为了让 API 调用方不能随意传入奇怪结构。
    """

    role: MessageRole = Field(..., description="消息角色")
    content: str = Field(..., min_length=1, description="消息内容")


class ChatRequest(BaseModel):
    """普通对话和流式对话共用的请求体。"""

    conversation_id: Optional[str] = Field(
        default=None,
        description="会话 ID；不传则后端自动创建新会话",
    )
    message: str = Field(..., min_length=1, description="当前用户输入")
    system_prompt: Optional[str] = Field(
        default=None,
        description="系统提示词，用于控制助手身份、规则和输出风格",
    )
    history: List[ChatMessage] = Field(
        default_factory=list,
        description="历史对话，按 user/assistant 顺序传入",
    )
    provider: ProviderName = Field(default="qwen", description="模型供应商")
    model: Optional[str] = Field(default=None, description="模型名；为空时使用 provider 默认模型")
    temperature: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="随机性；普通聊天可用 0.7，严谨任务建议降低",
    )
    max_tokens: Optional[int] = Field(
        default=None,
        gt=0,
        description="限制模型最大输出 token 数",
    )
    file_ids: List[str] = Field(
        default_factory=list,
        description="本轮消息关联的上传文件 ID；模型可通过工具按需读取这些文件",
    )
    timeout: float = Field(
        default=60.0,
        gt=0,
        description="单次模型请求超时时间，单位秒",
    )


class ChatResponse(BaseModel):
    """普通对话响应。"""

    conversation_id: Optional[str] = Field(default=None, description="本轮所属会话 ID")
    message_id: Optional[str] = Field(default=None, description="本轮助手回复消息 ID")
    answer: str = Field(..., description="模型完整回复")
    provider: ProviderName = Field(..., description="本次使用的模型供应商")
    model: str = Field(..., description="本次使用的模型名称")
    usage: Optional[Dict[str, Any]] = Field(default=None, description="token 与费用统计")

class UploadedFileResponse(BaseModel):
    """上传文件响应。"""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., description="上传文件 ID，后续聊天通过这个 ID 引用文件")
    conversation_id: Optional[str] = Field(default=None, description="文件关联的会话 ID，可为空")
    original_filename: str = Field(..., description="用户上传时的原始文件名")
    content_type: str = Field(..., description="文件 MIME 类型")
    size_bytes: int = Field(..., description="文件大小，单位字节")
    created_at: datetime = Field(..., description="上传时间")


class UploadedFileListResponse(BaseModel):
    """上传文件列表响应。"""

    items: List[UploadedFileResponse] = Field(default_factory=list, description="上传文件列表")

class ToolCallStep(BaseModel):
    """一次工具调用步骤。

    用于帮助你学习 function calling 的中间过程：
    模型决定调用什么工具、传了什么参数、工具返回了什么。
    """

    tool_name: str = Field(..., description="工具名称")
    arguments: Dict[str, Any] = Field(..., description="模型生成的工具参数")
    result: Dict[str, Any] = Field(..., description="后端真实执行工具后的结果")


class ToolDefinitionResponse(BaseModel):
    """返回给 API 调用方看的工具定义。"""

    name: str = Field(..., description="提供给模型调用的工具名")
    description: str = Field(..., description="工具说明")
    source: ToolSource = Field(..., description="工具来源：internal 或 mcp")
    parameters: Dict[str, Any] = Field(..., description="工具参数 JSON Schema")


class ToolListResponse(BaseModel):
    """工具列表响应。"""

    items: List[ToolDefinitionResponse] = Field(default_factory=list, description="当前可用工具")


class ToolCallRequest(BaseModel):
    """通用工具调用请求。

    这个接口绕过模型，直接调用工具，适合调试：
    - 先确认工具本身能工作。
    - 再交给模型通过 function calling 自动选择。
    """

    name: str = Field(..., description="工具名，例如 weather_or_mock")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="工具参数")


class ToolCallResponse(BaseModel):
    """通用工具调用响应。"""

    name: str = Field(..., description="工具名")
    source: ToolSource = Field(..., description="工具来源")
    result: Dict[str, Any] = Field(..., description="工具执行结果")


class ChatWithToolsResponse(ChatResponse):
    """带工具调用的聊天响应。"""

    tool_calls: List[ToolCallStep] = Field(default_factory=list, description="本轮执行过的工具调用")


class ConversationCreateRequest(BaseModel):
    """创建会话请求。"""

    title: Optional[str] = Field(default=None, max_length=200, description="会话标题；为空时使用默认标题")
    metadata_json: Dict[str, Any] = Field(default_factory=dict, description="业务扩展字段")


class ConversationResponse(BaseModel):
    """会话元数据响应。"""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., description="会话 ID")
    user_id: str = Field(..., description="会话所属用户或调用方")
    title: str = Field(..., description="会话标题")
    status: str = Field(..., description="会话状态")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="最近更新时间")
    metadata_json: Dict[str, Any] = Field(default_factory=dict, description="业务扩展字段")


class ConversationListResponse(BaseModel):
    """会话列表响应。"""

    items: List[ConversationResponse] = Field(default_factory=list, description="会话列表")


class MessageResponse(BaseModel):
    """会话消息响应。"""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., description="消息 ID")
    conversation_id: str = Field(..., description="所属会话 ID")
    role: MessageRole = Field(..., description="消息角色")
    content: str = Field(..., description="消息内容")
    provider: Optional[str] = Field(default=None, description="生成该消息的模型供应商")
    model: Optional[str] = Field(default=None, description="生成该消息的模型名称")
    prompt_tokens: int = Field(default=0, description="提示词 token 数")
    completion_tokens: int = Field(default=0, description="输出 token 数")
    total_tokens: int = Field(default=0, description="总 token 数")
    created_at: datetime = Field(..., description="创建时间")
    metadata_json: Dict[str, Any] = Field(default_factory=dict, description="业务扩展字段")


class MessageListResponse(BaseModel):
    """会话消息列表响应。"""

    items: List[MessageResponse] = Field(default_factory=list, description="消息列表")


class ToolCallAuditResponse(BaseModel):
    """工具调用审计响应。"""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., description="工具调用记录 ID")
    conversation_id: str = Field(..., description="所属会话 ID")
    assistant_message_id: Optional[str] = Field(default=None, description="触发或关联的助手消息 ID")
    tool_name: str = Field(..., description="工具名称")
    arguments_json: Dict[str, Any] = Field(default_factory=dict, description="工具参数")
    result_json: Dict[str, Any] = Field(default_factory=dict, description="工具结果")
    status: str = Field(..., description="执行状态：success 或 failed")
    latency_ms: int = Field(..., description="工具执行耗时")
    error_code: Optional[str] = Field(default=None, description="失败错误码")
    created_at: datetime = Field(..., description="创建时间")


class ToolCallAuditListResponse(BaseModel):
    """工具调用审计列表响应。"""

    items: List[ToolCallAuditResponse] = Field(default_factory=list, description="工具调用审计列表")


class WeatherResponse(BaseModel):
    """天气工具响应。

    当前是 mock 数据，不访问真实天气 API。
    """

    city: str = Field(..., description="城市")
    weather: str = Field(..., description="天气状况")
    temperature_c: int = Field(..., description="摄氏温度")
    source: str = Field(default="mock", description="数据来源")


class RequestLogResponse(BaseModel):
    """请求日志查询响应。"""

    items: List[Dict[str, Any]] = Field(default_factory=list, description="最近的模型请求日志")


class ExtractRequest(BaseModel):
    """结构化抽取接口的请求体。

    示例：
        {
          "text": "张三，28岁，电话13800000000，想咨询AI课程",
          "schema_name": "lead",
          "provider": "qwen",
          "model": "qwen-plus"
        }

    注意：
    - schema_name 决定“要抽取成什么结构”。
    - provider / model 允许调用方临时切换模型，方便你做模型对比实验。
    """

    text: str = Field(..., min_length=1, description="需要被抽取信息的原始文本")
    schema_name: str = Field(
        default="lead",
        description="抽取结构名称。当前示例内置 lead，可继续扩展 resume/order 等",
    )
    provider: ProviderName = Field(default="qwen", description="模型供应商")
    model: Optional[str] = Field(default=None, description="模型名；为空时使用 provider 默认模型")
    temperature: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        description="抽取任务建议使用 0，让输出尽可能稳定",
    )


class LeadExtraction(BaseModel):
    """销售线索抽取结果。

    这个模型既是“目标 JSON 格式”，也是“程序侧校验规则”。

    大模型最终应该返回类似：
        {
          "name": "张三",
          "age": 28,
          "phone": "13800000000",
          "intent": "咨询AI课程"
        }

    字段设计建议：
    - 能确定的字段给具体类型，例如 age: Optional[int]。
    - 不一定出现的字段使用 Optional。
    - description 尽量写清楚，因为它会进入 JSON Schema，帮助模型理解字段含义。
    """

    # extra="forbid" 表示不允许模型额外返回未定义字段。
    # 例如模型如果返回 {"name": "张三", "foo": "bar"}，Pydantic 会报错。
    # 这就是程序侧兜底的一部分：字段必须在我们定义的业务边界内。
    model_config = ConfigDict(extra="forbid")

    # 这里使用 Optional[str]，但不设置 default=None。
    # 含义是：字段必须出现，但值可以是 null。
    # 这比“字段可省略”更适合结构化抽取，因为调用方能拿到稳定字段集合。
    name: Optional[str] = Field(..., description="客户姓名；文本中没有则为 null")
    age: Optional[int] = Field(..., ge=0, le=130, description="客户年龄；文本中没有则为 null")
    phone: Optional[str] = Field(..., description="客户手机号或电话号码；文本中没有则为 null")
    intent: Optional[str] = Field(..., description="客户意图，例如咨询课程、购买产品、售后反馈")


class ExtractResponse(BaseModel):
    """结构化抽取接口的响应体。

    data 使用 Dict[str, Any]，是为了让 /extract 将来支持不同 schema。
    例如 schema_name=lead 时 data 是 LeadExtraction；
    schema_name=resume 时 data 可以是 ResumeExtraction。
    """

    schema_name: str = Field(..., description="本次使用的抽取结构名称")
    data: Dict[str, Any] = Field(..., description="通过 Pydantic 校验后的结构化数据")
    raw_json: str = Field(..., description="模型原始返回文本，便于学习和调试")

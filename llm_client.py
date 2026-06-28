"""
通用大模型 API 调用类。

目标：
1. 用同一套代码调用 OpenAI / OpenAI 兼容接口 / DeepSeek / Qwen。
2. 把“供应商差异”收敛到配置里，后续做 AI 应用时尽量只关心业务逻辑。
3. 注释写得详细一些，方便你边用边学。

安装依赖：
    pip install openai python-dotenv

环境变量可参考 .env.example。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Iterator, List, Literal, Optional

from openai import OpenAI


# Python 里常用 Literal 来限制字符串取值范围。
# 这里不是必须，但可以让编辑器更容易提示你可选 provider。
ProviderName = Literal["openai", "deepseek", "qwen", "custom"]


@dataclass(frozen=True)
class ProviderConfig:
    """一个模型供应商的最小配置。

    Attributes:
        name:
            供应商名称，只用于打印、调试、日志。
        api_key_env:
            读取 API Key 的环境变量名。
        base_url_env:
            读取 base_url 的环境变量名。
            不同地域、代理服务、兼容平台的地址可能不同，所以允许用环境变量覆盖。
        base_url:
            OpenAI SDK 会把请求发到这个地址。
            OpenAI 官方接口通常不需要传 base_url；兼容接口需要传。
        default_model:
            不显式传 model 时使用的默认模型。
    """

    name: str
    api_key_env: str
    base_url_env: Optional[str]
    base_url: Optional[str]
    default_model: str


# 预置几个常用供应商。
#
# 说明：
# - OpenAI 官方 API：SDK 默认就是 https://api.openai.com/v1，所以 base_url=None。
# - DeepSeek：官方文档说明可用 OpenAI SDK，并设置 base_url 为 https://api.deepseek.com。
# - Qwen / 阿里云百炼 DashScope：中国大陆北京地域的 OpenAI 兼容 endpoint 常见为
#   https://dashscope.aliyuncs.com/compatible-mode/v1。
#   国际站或其他地域可以通过 DASHSCOPE_BASE_URL 覆盖。
PROVIDER_CONFIGS: Dict[ProviderName, ProviderConfig] = {
    "openai": ProviderConfig(
        name="OpenAI",
        api_key_env="OPENAI_API_KEY",
        base_url_env="OPENAI_BASE_URL",
        base_url=None,
        default_model="gpt-4.1-mini",
    ),
    "deepseek": ProviderConfig(
        name="DeepSeek",
        api_key_env="DEEPSEEK_API_KEY",
        base_url_env="DEEPSEEK_BASE_URL",
        base_url="https://api.deepseek.com",
        default_model="deepseek-chat",
    ),
    "qwen": ProviderConfig(
        name="Qwen",
        api_key_env="DASHSCOPE_API_KEY",
        base_url_env="DASHSCOPE_BASE_URL",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        # default_model="qwen-plus",
        default_model= "qwen3.5-plus",
    ),
}


class LLMClient:
    """大模型 API 基本调用类。

    这个类故意保持“薄封装”：
    - 底层仍然使用官方 openai 包，稳定性更好；
    - 上层只暴露最常用的 chat / stream_chat / ask 方法；
    - 后续你要加 RAG、Agent、工具调用、JSON 输出，都可以继续往这里扩展。
    """

    def __init__(
        self,
        provider: ProviderName = "openai",
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        custom_base_url: Optional[str] = None,
        timeout: float = 60.0,
    ) -> None:
        """初始化客户端。

        Args:
            provider:
                选择供应商："openai" / "deepseek" / "qwen" / "custom"。
                如果你用的是硅基流动、OpenRouter、本地 vLLM、OneAPI 等
                OpenAI 兼容接口，可以选 "custom" 并传 custom_base_url。
            model:
                模型名。不传时使用该 provider 的 default_model。
            api_key:
                API Key。不传时从对应环境变量读取。
                学习阶段推荐用环境变量，避免把密钥写进代码。
            custom_base_url:
                自定义兼容接口地址。
                provider="custom" 时必须传；其他 provider 也可传，用于覆盖默认地址。
            timeout:
                单次请求超时时间，单位秒。
        """

        if provider == "custom":
            if not custom_base_url:
                raise ValueError('provider="custom" 时必须传入 custom_base_url。')

            config = ProviderConfig(
                name="Custom OpenAI-Compatible API",
                api_key_env="CUSTOM_LLM_API_KEY",
                base_url_env="CUSTOM_LLM_BASE_URL",
                base_url=custom_base_url,
                default_model=model or "",
            )
        else:
            config = PROVIDER_CONFIGS[provider]

        self.provider = provider
        self.config = config
        self.model = model or config.default_model

        if not self.model:
            raise ValueError("请传入 model，或为 provider 配置 default_model。")

        resolved_api_key = api_key or os.getenv(config.api_key_env)
        if not resolved_api_key:
            raise ValueError(
                f"未找到 API Key。请设置环境变量 {config.api_key_env}，"
                "或初始化 LLMClient 时传入 api_key。"
            )

        # OpenAI SDK 的关键抽象：
        # - api_key 决定鉴权；
        # - base_url 决定请求发往哪里。
        # 许多“OpenAI 兼容接口”的本质就是复用同一套请求/响应格式，
        # 只改 base_url、api_key 和 model。
        #
        # base_url 优先级：
        # 1. 初始化时传入的 custom_base_url，适合在代码里临时覆盖；
        # 2. 环境变量里的 *_BASE_URL，适合不同机器/地域切换；
        # 3. PROVIDER_CONFIGS 里的默认值。
        resolved_base_url = (
            custom_base_url
            or (os.getenv(config.base_url_env) if config.base_url_env else None)
            or config.base_url
        )

        client_kwargs: Dict[str, Any] = {
            "api_key": resolved_api_key,
            "timeout": timeout,
        }
        if resolved_base_url:
            client_kwargs["base_url"] = resolved_base_url

        self.client = OpenAI(**client_kwargs)

    @staticmethod
    def build_messages(
        user_prompt: str,
        system_prompt: Optional[str] = None,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> List[Dict[str, str]]:
        """把 system / history / user prompt 组装成 messages。

        Chat Completions API 的核心输入是 messages 列表。
        每一条 message 通常有两个字段：
        - role：消息角色，常见为 system / user / assistant。
        - content：消息内容。

        Args:
            user_prompt:
                当前用户问题。
            system_prompt:
                系统提示词，用来定义助手身份、规则、输出风格。
            history:
                历史对话。格式示例：
                [
                    {"role": "user", "content": "你好"},
                    {"role": "assistant", "content": "你好！有什么可以帮你？"},
                ]

        Returns:
            可以直接传给 chat.completions.create 的 messages。
        """

        messages: List[Dict[str, str]] = []

        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        if history:
            messages.extend(history)

        messages.append({"role": "user", "content": user_prompt})
        return messages

    def chat(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **extra_params: Any,
    ) -> str:
        """发送一次普通非流式对话请求，并返回模型回复文本。

        Args:
            messages:
                对话消息列表。可以用 build_messages 辅助构造。
            model:
                临时覆盖初始化时的模型。
            temperature:
                随机性。越低越稳定，越高越发散。
                常见取值：
                - 0.0 ~ 0.3：适合代码、严谨问答、结构化输出。
                - 0.7 左右：适合通用对话。
                - 1.0 以上：适合头脑风暴、创意写作。
            max_tokens:
                限制输出长度。不同模型/供应商的上限不同。
            **extra_params:
                透传给底层 API 的额外参数。
                例如 response_format、top_p、presence_penalty 等。

        Returns:
            模型回复的 content 字符串。
        """

        request: Dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        request.update(extra_params)

        response = self.client.chat.completions.create(**request)

        # choices[0] 表示取第一条候选回复。
        # content 可能为 None，所以这里用 or "" 保证返回字符串。
        return response.choices[0].message.content or ""

    def ask(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        history: Optional[List[Dict[str, str]]] = None,
        **chat_params: Any,
    ) -> str:
        """最简单的提问方法：传入字符串，返回字符串。

        适合学习和小脚本；正式应用里你可能会更常直接用 chat，
        因为 chat 能精确控制 messages 和上下文。
        """

        messages = self.build_messages(
            user_prompt=prompt,
            system_prompt=system_prompt,
            history=history,
        )
        return self.chat(messages=messages, **chat_params)

    def stream_chat(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
        **extra_params: Any,
    ) -> Iterator[str]:
        """发送一次流式对话请求，逐段 yield 模型输出。

        流式输出适合命令行、网页聊天框、长文本生成：
        模型一边生成，你一边显示，用户体验会更“实时”。
        """

        request: Dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        request.update(extra_params)

        stream = self.client.chat.completions.create(**request)

        for chunk in stream:
            # 流式返回的每个 chunk 只包含一小段增量文本。
            # 有些 chunk 可能只是角色/结束标记，没有 content。
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    def stream_ask(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        history: Optional[List[Dict[str, str]]] = None,
        **chat_params: Any,
    ) -> Iterator[str]:
        """最简单的流式提问方法：传入字符串，逐段返回字符串。"""

        messages = self.build_messages(
            user_prompt=prompt,
            system_prompt=system_prompt,
            history=history,
        )
        yield from self.stream_chat(messages=messages, **chat_params)

    @staticmethod
    def append_history(
        history: List[Dict[str, str]],
        user_content: str,
        assistant_content: str,
    ) -> List[Dict[str, str]]:
        """把一轮问答追加到历史对话里。

        这里返回同一个 history 对象，方便链式使用。
        学习时注意：真实产品里不能无限追加历史，否则上下文会越来越长、
        费用越来越高、速度越来越慢。后续可以学习“上下文裁剪”和“摘要记忆”。
        """

        history.append({"role": "user", "content": user_content})
        history.append({"role": "assistant", "content": assistant_content})
        return history


def print_stream(chunks: Iterable[str]) -> str:
    """命令行里打印流式输出，并收集完整文本。

    Returns:
        完整回复文本。这样你既能实时显示，也能把结果存入历史记录。
    """

    parts: List[str] = []
    for chunk in chunks:
        print(chunk, end="", flush=True)
        parts.append(chunk)
    print()
    return "".join(parts)

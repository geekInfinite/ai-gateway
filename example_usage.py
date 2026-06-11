"""
LLMClient 使用示例。

运行前：
1. 安装依赖：
       pip install -r requirements.txt
2. 复制 .env.example 为 .env，并填入你要使用的平台 API Key。
3. 运行：
       python example_usage.py
"""

from dotenv import load_dotenv

from llm_client import LLMClient, print_stream


def main() -> None:
    # python-dotenv 会读取当前目录下的 .env 文件，
    # 并把里面的 KEY=VALUE 加载为环境变量。
    load_dotenv()

    # 选择 provider：
    # - "openai"：OpenAI 官方 API
    # - "deepseek"：DeepSeek 官方 API
    # - "qwen"：阿里云百炼 / DashScope Qwen OpenAI 兼容模式
    # - "custom"：其他 OpenAI 兼容接口
    client = LLMClient(
        provider="qwen",
        model="qwen-plus",
        # model 可以不传，默认用 llm_client.py 里配置的 default_model。
        # 你也可以显式写 model="deepseek-chat" / "qwen-plus" / "gpt-4.1-mini"。
    )

    system_prompt = (
        "你是一位耐心的 AI 应用开发导师。"
        "请用清晰、简洁、适合初学者的方式回答。"
    )

    question = "请用一个生活类比解释什么是大模型 API。"

    # 普通非流式调用：等待模型完整生成后一次性返回。
    answer = client.ask(
        prompt=question,
        system_prompt=system_prompt,
        temperature=0.3,
    )
    print("=== 普通调用 ===")
    print(answer)

    # 流式调用：模型边生成边打印。
    print("\n=== 流式调用 ===")
    chunks = client.stream_ask(
        prompt="请给我 3 个适合初学者的大模型 API 练手项目。",
        system_prompt=system_prompt,
        temperature=0.5,
    )
    print_stream(chunks)

    # 多轮对话示例：用 history 保存上下文。
    print("\n=== 多轮对话 ===")
    history = []

    first_question = "我想做一个 AI 周报助手，第一步应该做什么？"
    first_answer = client.ask(first_question, system_prompt=system_prompt, history=history)
    client.append_history(history, first_question, first_answer)
    print("Q1:", first_question)
    print("A1:", first_answer)

    second_question = "如果只用 Python 命令行版本，最小可行功能是什么？"
    second_answer = client.ask(second_question, system_prompt=system_prompt, history=history)
    client.append_history(history, second_question, second_answer)
    print("\nQ2:", second_question)
    print("A2:", second_answer)


if __name__ == "__main__":
    main()

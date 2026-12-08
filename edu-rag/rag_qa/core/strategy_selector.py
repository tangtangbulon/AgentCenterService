import re
from base import config, logger

_STRATEGIES = ("回溯问题检索", "子查询检索", "假设问题检索", "直接检索")


def normalize_strategy(raw: str) -> str:
    cleaned = re.sub(r"[\"'`（）()\s]", "", raw or "")
    for s in _STRATEGIES:
        if s in cleaned:
            return s
    if "hyde" in cleaned.lower():
        return "假设问题检索"
    return "直接检索"


class StrategySelector:
    def __init__(self, client=None):
        if client is not None:
            self.client = client
        else:
            from openai import OpenAI
            self.client = OpenAI(
                api_key=config.DASHSCOPE_API_KEY,
                base_url=config.DASHSCOPE_BASE_URL,
                timeout=15.0,
            )

    def call_dashscope(self, prompt: str) -> str:
        try:
            completion = self.client.chat.completions.create(
                model=config.LLM_MODEL,
                messages=[
                    {"role": "system", "content": "你是一个有用的助手。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                timeout=15.0,
            )
            raw = completion.choices[0].message.content if completion.choices else "直接检索"
            return normalize_strategy(raw or "直接检索")
        except Exception as e:
            logger.error(f"DashScope API 调用失败: {e}")
            return "直接检索"

    def select_strategy(self, query: str) -> str:
        prompt = (
            f"请分析用户查询「{query}」，仅返回最适合的检索策略名称之一："
            "直接检索、假设问题检索、子查询检索、回溯问题检索。"
        )
        strategy = self.call_dashscope(prompt)
        logger.info(f"为查询 '{query}' 选择的检索策略：{strategy}")
        return strategy

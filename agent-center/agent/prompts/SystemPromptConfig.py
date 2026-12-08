from ac_core.nacos_manager import PromptWatcher
from config import config_manager


class SystemPromptStore:
    """Thin read-only view backed by lifecycle PromptWatcher (no import-time network I/O)."""

    def __init__(self, watcher: PromptWatcher | None = None):
        self._watcher = watcher

    def bind(self, watcher: PromptWatcher) -> None:
        self._watcher = watcher

    def get(self, key_path: str, default: str = "") -> str:
        did = config_manager.get(key_path, "")
        if self._watcher and did:
            val = self._watcher.get(did, "")
            if val:
                return val
        return default

    @property
    def chat_route_message(self) -> str:
        return self.get(
            "prompt.route.chat.data-id",
            "Classify the user intent into one of: RECOMMEND, BUY, CONSULT, KNOWLEDGE, UNKNOWN.",
        )

    @property
    def chat_recommend_message(self) -> str:
        return self.get("prompt.recommend.chat.data-id", "你是天机教育课程推荐智能体。")

    @property
    def chat_buy_message(self) -> str:
        return self.get("prompt.buy.chat.data-id", "你是天机教育课程购买智能体。")

    @property
    def chat_consult_message(self) -> str:
        return self.get("prompt.consult.chat.data-id", "你是天机教育课程咨询智能体，当前时间：{now}。")

    @property
    def chat_knowledge_message(self) -> str:
        return self.get("prompt.knowledge.chat.data-id", "你是天机教育IT知识讲解智能体。")

    @property
    def chat_unknown_message(self) -> str:
        return self.get("prompt.unknown.chat.data-id", "你是天机教育AI助手。")

    @property
    def chat_system_message(self) -> str:
        return self.get("prompt.system.chat.data-id", "你是天机教育AI文本助手。")

    @property
    def chat_a2a_intent_message(self) -> str:
        return self.get(
            "prompt.a2a.intent.data-id",
            "根据以下可用智能体选择最匹配的一个名称返回：{agent_cards}",
        )


system_prompt_config = SystemPromptStore()

import re
from agent.prompts.SystemPromptConfig import system_prompt_config
from agent.tianji.nodes.BaseNodeAgent import BaseNodeAgent

_INTENT_RE = re.compile(r"\b(RECOMMEND|BUY|CONSULT|KNOWLEDGE|UNKNOWN)\b")


class IntentAgent(BaseNodeAgent):
    def system_prompt(self):
        return system_prompt_config.chat_route_message

    def do_result(self, new_messages: list) -> dict:
        content = new_messages[-1].content if new_messages else ""
        if not isinstance(content, str):
            content = str(content)
        found = _INTENT_RE.findall(content.upper())
        intent = found[-1] if found else "UNKNOWN"
        return {"intent": intent}

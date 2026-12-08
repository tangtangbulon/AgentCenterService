from agent.prompts.SystemPromptConfig import system_prompt_config
from agent.tianji.nodes.BaseNodeAgent import BaseNodeAgent


class UnknownAgent(BaseNodeAgent):
    def system_prompt(self):
        return system_prompt_config.chat_unknown_message

from agent.prompts.SystemPromptConfig import system_prompt_config
from agent.tianji.nodes.BaseNodeAgent import BaseNodeAgent


class KnowledgeAgent(BaseNodeAgent):
    def system_prompt(self):
        return system_prompt_config.chat_knowledge_message

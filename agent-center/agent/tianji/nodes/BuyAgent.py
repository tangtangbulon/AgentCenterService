from agent.prompts.SystemPromptConfig import system_prompt_config
from agent.tianji.nodes.BaseNodeAgent import BaseNodeAgent


class BuyAgent(BaseNodeAgent):
    tool_names = ["pre_place_order"]

    def system_prompt(self):
        return system_prompt_config.chat_buy_message

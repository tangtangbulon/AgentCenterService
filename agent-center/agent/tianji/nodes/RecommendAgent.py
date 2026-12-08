from agent.prompts.SystemPromptConfig import system_prompt_config
from agent.tianji.nodes.BaseNodeAgent import BaseNodeAgent


class RecommendAgent(BaseNodeAgent):
    tool_names = ["query_course_by_id", "query_recommend_data"]

    def system_prompt(self):
        return system_prompt_config.chat_recommend_message

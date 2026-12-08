from datetime import datetime
from agent.prompts.SystemPromptConfig import system_prompt_config
from agent.tianji.nodes.BaseNodeAgent import BaseNodeAgent


class ConsultAgent(BaseNodeAgent):
    tool_names = ["query_course_by_id"]

    def system_prompt(self):
        return system_prompt_config.chat_consult_message

    def system_prompt_params(self) -> dict[str, str]:
        return {"now": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

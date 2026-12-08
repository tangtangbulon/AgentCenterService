from abc import ABC, abstractmethod
from typing import Any

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.messages import SystemMessage
from langchain_core.runnables import RunnableConfig

from agent.memory_utils import trim_history
from agent.tianji.RouteState import RouteState
from agent.tianji.mcp.MCPService import mcp_service
from config import config_manager, logger


class BaseNodeAgent(ABC):
    tool_names: list[str] = []

    def __init__(self, model: Any = None):
        self._model = model
        self._agent = None

    def system_prompt_params(self) -> dict[str, str]:
        return {}

    @abstractmethod
    def system_prompt(self) -> str:
        pass

    def _render_prompt(self) -> str:
        prompt = self.system_prompt()
        for k, v in self.system_prompt_params().items():
            prompt = prompt.replace(f"{{{k}}}", str(v))
        return prompt

    async def init(self) -> None:
        if self._agent is not None:
            return
        if self._model is None:
            api_key = config_manager.get("ai.openai.api-key")
            if not api_key:
                logger.warning("ALIYUN_API_KEY unset; node %s deferred", type(self).__name__)
                return
            self._model = init_chat_model(
                model=config_manager.get("ai.openai.model", "qwen-max"),
                model_provider="openai",
                api_key=api_key,
                base_url=config_manager.get("ai.openai.base-url"),
                temperature=float(config_manager.get("ai.openai.temperature", 0.8)),
                timeout=float(config_manager.get("ai.openai.timeout", 30)),
            )
        tools = []
        if self.tool_names:
            try:
                tools = await mcp_service.get_tools(self.tool_names)
            except Exception as e:
                logger.warning("Lazy MCP load failed for %s: %s", type(self).__name__, e)
        self._agent = create_agent(model=self._model, tools=tools)

    def do_result(self, new_messages: list) -> dict:
        return {"messages": new_messages}

    async def execute(self, state: RouteState) -> dict:
        await self.init()
        if self._agent is None:
            raise RuntimeError(f"Agent node {type(self).__name__} not initialized")
        history = trim_history(list(state["messages"]), max_messages=20)
        prompts = [SystemMessage(content=self._render_prompt())] + history
        cfg = RunnableConfig(tags=[type(self).__name__], recursion_limit=15)
        res = await self._agent.ainvoke({"messages": prompts}, config=cfg)
        all_msgs = res.get("messages", [])
        # Return ONLY newly produced messages to avoid exponential history duplication in RouteState
        new_msgs = all_msgs[len(prompts):]
        return self.do_result(new_msgs)

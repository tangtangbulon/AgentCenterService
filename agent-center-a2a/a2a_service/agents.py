from datetime import datetime
from typing import Any, AsyncIterator

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, SystemMessage, ToolMessage

from ac_core.config import ConfigManager
from ac_core.context import request_id_ctx, user_id_ctx, user_token_ctx
from ac_core.nacos_manager import PromptWatcher

from .mcp_client import MCPToolRegistry


DEFAULT_PROMPTS = {
    "recommend": "你是天机教育课程推荐智能体，请根据学员需求调用工具推荐合适课程。",
    "buy": "你是天机教育课程购买智能体，请协助学员完成预下单。",
    "consult": "你是天机教育课程咨询智能体，当前时间：{now}。",
    "knowledge": "你是天机教育知识讲解智能体，请清晰解答IT技术问题。",
    "unknown": "你是天机教育AI助手，请礼貌回答学员问题。",
}


class BaseA2AAgent:
    slug: str = ""
    tool_names: list[str] = []

    def __init__(self, cfg: ConfigManager, prompt_watcher: PromptWatcher | None,
                 mcp_registry: MCPToolRegistry, logger: Any, model: Any = None):
        self.cfg = cfg
        self.prompt_watcher = prompt_watcher
        self.mcp_registry = mcp_registry
        self.logger = logger
        self._model = model
        self._agent = None

    def system_prompt(self) -> str:
        did = self.cfg.get(f"prompt.{self.slug}.chat.data-id", "")
        raw = self.prompt_watcher.get(did, "") if (self.prompt_watcher and did) else ""
        template = raw or DEFAULT_PROMPTS.get(self.slug, "You are a helpful assistant.")
        # Safe token substitution (never raw .format() which crashes on literal JSON braces)
        return template.replace("{now}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    async def init(self) -> None:
        if self._agent is not None:
            return
        if self._model is None:
            api_key = self.cfg.get("ai.openai.api-key")
            if not api_key:
                self.logger.warning("ALIYUN_API_KEY unset; agent %s waiting for runtime config", self.slug)
                return
            self._model = init_chat_model(
                model=self.cfg.get("ai.openai.model", "qwen-max"),
                model_provider="openai",
                api_key=api_key,
                base_url=self.cfg.get("ai.openai.base-url"),
                temperature=float(self.cfg.get("ai.openai.temperature", 0.8)),
                timeout=float(self.cfg.get("ai.openai.timeout", 30)),
            )
        tools = []
        if self.tool_names:
            try:
                tools = await self.mcp_registry.get_tools(self.tool_names)
            except Exception as e:
                self.logger.warning("Lazy MCP tool load failed for %s: %s", self.slug, e)
        self._agent = create_agent(model=self._model, tools=tools)

    async def execute(self, question: str, metadata: dict | None = None) -> AsyncIterator[dict]:
        meta = metadata or {}
        t_rid = request_id_ctx.set(str(meta.get("request_id", "")) or request_id_ctx.get())
        t_uid = user_id_ctx.set(str(meta.get("user_id", "")) or user_id_ctx.get())
        t_ut = user_token_ctx.set(str(meta.get("user_token", "")) or user_token_ctx.get())
        try:
            await self.init()
            if self._agent is None:
                yield {"content": "模型服务尚未配置或初始化失败。", "error": True, "done": True}
                return

            messages: list[Any] = [SystemMessage(content=self.system_prompt())]
            for item in meta.get("history") or []:
                if isinstance(item, dict):
                    role = item.get("role")
                    content = str(item.get("content", ""))
                    if role == "user":
                        messages.append(HumanMessage(content=content))
                    elif role == "assistant":
                        messages.append(AIMessage(content=content))
            messages.append(HumanMessage(content=question))

            async for msg, _ in self._agent.astream(
                {"messages": messages},
                config={"recursion_limit": 15},
                stream_mode="messages",
            ):
                if isinstance(msg, AIMessageChunk) and msg.content:
                    yield {"content": str(msg.content), "tool": False, "done": False}
                elif isinstance(msg, ToolMessage):
                    yield {
                        "content": str(msg.content),
                        "tool": True,
                        "name": msg.name or "",
                        "status": getattr(msg, "status", "success"),
                        "done": False,
                    }
            yield {"content": "", "done": True}
        except Exception as e:
            self.logger.exception("Agent %s execution failed", self.slug)
            yield {"content": f"处理请求时出错：{type(e).__name__}", "error": True, "done": True}
        finally:
            request_id_ctx.reset(t_rid)
            user_id_ctx.reset(t_uid)
            user_token_ctx.reset(t_ut)


class RecommendAgent(BaseA2AAgent):
    slug = "recommend"
    tool_names = ["query_course_by_id", "query_recommend_data"]


class BuyAgent(BaseA2AAgent):
    slug = "buy"
    tool_names = ["pre_place_order"]


class ConsultAgent(BaseA2AAgent):
    slug = "consult"
    tool_names = ["query_course_by_id"]


class KnowledgeAgent(BaseA2AAgent):
    slug = "knowledge"
    tool_names = []


class UnknownAgent(BaseA2AAgent):
    slug = "unknown"
    tool_names = []


AGENT_CLASSES = {
    "recommend": RecommendAgent,
    "buy": BuyAgent,
    "consult": ConsultAgent,
    "knowledge": KnowledgeAgent,
    "unknown": UnknownAgent,
}

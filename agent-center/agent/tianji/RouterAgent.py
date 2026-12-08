import asyncio
from typing import Any, AsyncIterable

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from agent.BaseAgent import BaseAgent, STOP_EVENT, format_sse_data, make_sse_event
from agent.cancellation import CancellationManager
from agent.memory_utils import heal_dangling_tool_calls, scoped_thread_id
from agent.tianji.RouteState import RouteState
from agent.tianji.mcp.MCPService import mcp_service
from agent.tianji.nodes.BuyAgent import BuyAgent
from agent.tianji.nodes.ConsultAgent import ConsultAgent
from agent.tianji.nodes.IntentAgent import IntentAgent
from agent.tianji.nodes.KnowledgeAgent import KnowledgeAgent
from agent.tianji.nodes.RecommendAgent import RecommendAgent
from agent.tianji.nodes.UnknownAgent import UnknownAgent
from config import logger


class RouterAgent(BaseAgent):
    """Agent 1001: Multi-agent LangGraph router with scoped threads, O(1) stop, and dangling tool_calls healing."""

    def __init__(self, checkpointer_provider: Any, chat_session_dao: Any,
                 cancellation: CancellationManager, model: Any = None):
        self._checkpointer_provider = checkpointer_provider
        self._session_dao = chat_session_dao
        self._cancel = cancellation
        self._intent = IntentAgent(model=model)
        self._recommend = RecommendAgent(model=model)
        self._buy = BuyAgent(model=model)
        self._consult = ConsultAgent(model=model)
        self._knowledge = KnowledgeAgent(model=model)
        self._unknown = UnknownAgent(model=model)
        self.checkpointer = None
        self.graph = None

    def id(self) -> int:
        return 1001

    async def init(self) -> None:
        if self.graph is not None:
            return
        self.checkpointer = await self._checkpointer_provider()
        builder = StateGraph(RouteState)
        builder.add_node("intent_agent", self._intent.execute)
        builder.add_node("recommend_agent", self._recommend.execute)
        builder.add_node("buy_agent", self._buy.execute)
        builder.add_node("consult_agent", self._consult.execute)
        builder.add_node("knowledge_agent", self._knowledge.execute)
        builder.add_node("unknown_agent", self._unknown.execute)

        builder.add_edge(START, "intent_agent")
        builder.add_conditional_edges(
            "intent_agent",
            lambda s: s.get("intent", "UNKNOWN"),
            {
                "RECOMMEND": "recommend_agent",
                "BUY": "buy_agent",
                "CONSULT": "consult_agent",
                "KNOWLEDGE": "knowledge_agent",
                "UNKNOWN": "unknown_agent",
            },
        )
        for n in ("recommend_agent", "buy_agent", "consult_agent", "knowledge_agent", "unknown_agent"):
            builder.add_edge(n, END)
        self.graph = builder.compile(checkpointer=self.checkpointer)

    async def execute(self, question: str, session_id: str, user_id: int, user_token: str) -> AsyncIterable[str]:
        await self.init()
        self._cancel.register(self.id(), session_id)
        try:
            await self._session_dao.update_title(session_id, self.id(), user_id, question)
            tid = scoped_thread_id(self.id(), user_id, session_id)
            cfg = RunnableConfig(configurable={"thread_id": tid}, recursion_limit=15)

            await heal_dangling_tool_calls(self.graph, cfg)

            tool_messages: list[ToolMessage] = []
            stream = self.graph.astream(
                {"messages": [HumanMessage(content=question)]},
                config=cfg,
                stream_mode="messages",
                subgraphs=True,
            )
            try:
                async for _, chunk in stream:
                    if self._cancel.is_stopped(self.id(), session_id):
                        await stream.aclose()
                        break
                    msg, meta = chunk
                    if "IntentAgent" in meta.get("tags", []):
                        continue
                    if isinstance(msg, AIMessageChunk) and msg.content:
                        yield make_sse_event(1001, str(msg.content))
                    elif isinstance(msg, ToolMessage):
                        tool_messages.append(msg)
            finally:
                if hasattr(stream, "aclose"):
                    try:
                        await stream.aclose()
                    except Exception:
                        pass

            tool_result = mcp_service.merge_tool_results(tool_messages)
            if tool_result:
                yield make_sse_event(1003, tool_result)
        except asyncio.CancelledError:
            logger.info("RouterAgent stream cancelled for session_id=%s", session_id)
        except Exception:
            logger.exception("RouterAgent error for session_id=%s", session_id)
            yield make_sse_event(2001, "AI 服务暂时不可用，请稍后再试")
        finally:
            self._cancel.clear(self.id(), session_id)
            yield format_sse_data(STOP_EVENT)

    async def session_detail(self, user_id: int, session_id: str) -> list:
        await self.init()
        tid = scoped_thread_id(self.id(), user_id, session_id)
        cfg = RunnableConfig(configurable={"thread_id": tid})
        state_snapshot = await self.graph.aget_state(cfg)
        messages = (getattr(state_snapshot, "values", None) or {}).get("messages", [])

        result = []
        pending_tools: list[ToolMessage] = []
        for message in messages:
            if isinstance(message, HumanMessage) and message.content:
                pending_tools.clear()
                result.append({"type": "USER", "content": message.content, "params": {}})
            elif isinstance(message, ToolMessage):
                pending_tools.append(message)
            elif isinstance(message, AIMessage) and message.content:
                params = mcp_service.merge_tool_results(pending_tools) if pending_tools else {}
                pending_tools.clear()
                result.append({"type": "ASSISTANT", "content": message.content, "params": params})
        return result

    async def delete_session(self, user_id: int, session_id: str) -> None:
        await self.init()
        tid = scoped_thread_id(self.id(), user_id, session_id)
        if hasattr(self.checkpointer, "adelete_thread"):
            await self.checkpointer.adelete_thread(tid)

import asyncio
import json
from typing import Any, AsyncIterable

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from agent.BaseAgent import BaseAgent, STOP_EVENT, format_sse_data, make_sse_event
from agent.cancellation import CancellationManager
from agent.memory_utils import heal_dangling_tool_calls, scoped_thread_id, trim_history
from agent.prompts.SystemPromptConfig import system_prompt_config
from agent.tja2a.TJA2AClient import TJA2AClient
from agent.tja2a.a2aState import A2AState
from config import config_manager, logger


class TJA2AAgent(BaseAgent):
    """Agent 1003: Distributed A2A orchestrator with pooled HTTP, intent whitelist, and scoped threads."""

    def __init__(
        self,
        checkpointer_provider: Any,
        chat_session_dao: Any,
        cancellation: CancellationManager,
        a2a_client: TJA2AClient | None = None,
        intent_model: Any = None,
    ):
        self._checkpointer_provider = checkpointer_provider
        self._session_dao = chat_session_dao
        self._cancel = cancellation
        self._a2a = a2a_client or TJA2AClient()
        self._intent_model = intent_model
        self._intent_agent = None
        self.checkpointer = None
        self.graph = None

    def id(self) -> int:
        return 1003

    async def init(self) -> None:
        if self.graph is not None:
            return
        self.checkpointer = await self._checkpointer_provider()
        await self._a2a.discover_cards()
        if self._intent_model is None:
            api_key = config_manager.get("ai.openai.api-key")
            if api_key:
                self._intent_model = init_chat_model(
                    model=config_manager.get("ai.openai.model", "qwen-max"),
                    model_provider="openai",
                    api_key=api_key,
                    base_url=config_manager.get("ai.openai.base-url"),
                    temperature=0.0,
                    timeout=float(config_manager.get("ai.openai.timeout", 30)),
                )
        if self._intent_model is not None:
            self._intent_agent = create_agent(model=self._intent_model, tools=[])

        builder = StateGraph(A2AState)
        builder.add_node("intent_agent", self._run_intent)
        builder.add_node("work_agent", self._run_work)
        builder.add_edge(START, "intent_agent")
        builder.add_edge("intent_agent", "work_agent")
        builder.add_edge("work_agent", END)
        self.graph = builder.compile(checkpointer=self.checkpointer)

    async def _run_intent(self, state: A2AState) -> dict:
        cards = [
            {"name": c.name, "description": c.description}
            for c in self._a2a.agent_cards.values()
        ]
        if self._intent_agent is None or not cards:
            return {"agent_name": "UnknownAgent"}
        prompt = system_prompt_config.chat_a2a_intent_message.replace(
            "{agent_cards}", json.dumps(cards, ensure_ascii=False)
        )
        history = trim_history(list(state["messages"]), max_messages=10)
        res = await self._intent_agent.ainvoke(
            {"messages": [SystemMessage(content=prompt)] + history},
            config=RunnableConfig(recursion_limit=10),
        )
        raw = str(res["messages"][-1].content or "").strip()
        chosen = "UnknownAgent"
        for name in self._a2a.agent_cards:
            if name in raw:
                chosen = name
                break
        return {"agent_name": chosen}

    async def _run_work(self, state: A2AState) -> dict:
        writer = get_stream_writer()
        agent_name = state.get("agent_name") or "UnknownAgent"
        msgs = list(state["messages"])
        question = str(msgs[-1].content) if msgs else ""
        history = [
            {"role": "user" if isinstance(m, HumanMessage) else "assistant", "content": str(m.content)}
            for m in msgs[:-1]
            if isinstance(m, (HumanMessage, AIMessage)) and m.content
        ][-10:]

        chunks: list[str] = []
        async for ev in self._a2a.send_message(
            agent_name=agent_name,
            question=question,
            history=history,
            user_token=state.get("user_token", ""),
            request_id=state.get("request_id", ""),
        ):
            if ev.get("type") == "text":
                chunks.append(ev["content"])
                writer({"eventType": 1001, "eventData": ev["content"]})
            elif ev.get("type") == "tool_result":
                writer({"eventType": 1003, "eventData": ev["content"]})
            elif ev.get("error"):
                writer({"eventType": 2001, "eventData": ev["content"]})
        return {"messages": [AIMessage(content="".join(chunks))]}

    async def execute(self, question: str, session_id: str, user_id: int, user_token: str) -> AsyncIterable[str]:
        await self.init()
        self._cancel.register(self.id(), session_id)
        try:
            await self._session_dao.update_title(session_id, self.id(), user_id, question)
            tid = scoped_thread_id(self.id(), user_id, session_id)
            cfg = RunnableConfig(configurable={"thread_id": tid}, recursion_limit=15)
            await heal_dangling_tool_calls(self.graph, cfg)

            stream = self.graph.astream(
                {
                    "messages": [HumanMessage(content=question)],
                    "user_token": user_token,
                    "request_id": "",
                },
                config=cfg,
                stream_mode="custom",
            )
            try:
                async for item in stream:
                    if self._cancel.is_stopped(self.id(), session_id):
                        await stream.aclose()
                        break
                    yield format_sse_data(item)
            finally:
                if hasattr(stream, "aclose"):
                    try:
                        await stream.aclose()
                    except Exception:
                        pass
        except asyncio.CancelledError:
            logger.info("TJA2AAgent stream cancelled for session_id=%s", session_id)
        except Exception:
            logger.exception("TJA2AAgent error for session_id=%s", session_id)
            yield make_sse_event(2001, "AI 服务暂时不可用，请稍后再试")
        finally:
            self._cancel.clear(self.id(), session_id)
            yield format_sse_data(STOP_EVENT)

    async def session_detail(self, user_id: int, session_id: str) -> list:
        await self.init()
        tid = scoped_thread_id(self.id(), user_id, session_id)
        cfg = RunnableConfig(configurable={"thread_id": tid})
        snap = await self.graph.aget_state(cfg)
        messages = (getattr(snap, "values", None) or {}).get("messages", [])
        result = []
        for m in messages:
            if isinstance(m, HumanMessage) and m.content:
                result.append({"type": "USER", "content": m.content, "params": {}})
            elif isinstance(m, AIMessage) and m.content:
                result.append({"type": "ASSISTANT", "content": m.content, "params": {}})
        return result

    async def delete_session(self, user_id: int, session_id: str) -> None:
        await self.init()
        tid = scoped_thread_id(self.id(), user_id, session_id)
        if hasattr(self.checkpointer, "adelete_thread"):
            await self.checkpointer.adelete_thread(tid)

    async def destroy(self) -> None:
        await self._a2a.aclose()

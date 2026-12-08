import asyncio
from typing import Any, AsyncIterable

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessageChunk, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from agent.BaseAgent import BaseAgent, STOP_EVENT, format_sse_data, make_sse_event
from agent.cancellation import CancellationManager
from agent.prompts.SystemPromptConfig import system_prompt_config
from config import config_manager, logger


class TextAgent(BaseAgent):
    """Agent 1002: Async streaming text assistant with session title persistence and stop support."""

    def __init__(self, chat_session_dao: Any, cancellation: CancellationManager, model: Any = None):
        self._session_dao = chat_session_dao
        self._cancel = cancellation
        self._model = model
        self._agent = None

    def id(self) -> int:
        return 1002

    async def init(self) -> None:
        if self._agent is not None:
            return
        if self._model is None:
            api_key = config_manager.get("ai.openai.api-key")
            if not api_key:
                logger.warning("ALIYUN_API_KEY unset; TextAgent deferred")
                return
            self._model = init_chat_model(
                model=config_manager.get("ai.openai.model", "qwen-max"),
                model_provider="openai",
                api_key=api_key,
                base_url=config_manager.get("ai.openai.base-url"),
                temperature=float(config_manager.get("ai.openai.temperature", 0.8)),
                timeout=float(config_manager.get("ai.openai.timeout", 30)),
            )
        self._agent = create_agent(model=self._model, tools=[])

    async def execute(self, question: str, session_id: str, user_id: int, user_token: str) -> AsyncIterable[str]:
        await self.init()
        self._cancel.register(self.id(), session_id)
        try:
            await self._session_dao.update_title(session_id, self.id(), user_id, question)
            if self._agent is None:
                yield make_sse_event(2001, "AI 服务尚未配置")
                return

            prompts = [
                SystemMessage(content=system_prompt_config.chat_system_message),
                HumanMessage(content=question),
            ]
            cfg = RunnableConfig(recursion_limit=10)
            stream = self._agent.astream({"messages": prompts}, config=cfg, stream_mode="messages")
            try:
                async for token, _ in stream:
                    if self._cancel.is_stopped(self.id(), session_id):
                        await stream.aclose()
                        break
                    if isinstance(token, AIMessageChunk) and token.content:
                        yield make_sse_event(1001, str(token.content))
            finally:
                if hasattr(stream, "aclose"):
                    try:
                        await stream.aclose()
                    except Exception:
                        pass
        except asyncio.CancelledError:
            logger.info("TextAgent stream cancelled for session_id=%s", session_id)
        except Exception:
            logger.exception("TextAgent error for session_id=%s", session_id)
            yield make_sse_event(2001, "AI 服务暂时不可用，请稍后再试")
        finally:
            self._cancel.clear(self.id(), session_id)
            yield format_sse_data(STOP_EVENT)

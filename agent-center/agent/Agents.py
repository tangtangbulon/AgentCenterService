from typing import Dict

from agent.BaseAgent import BaseAgent
from agent.cancellation import CancellationManager
from agent.tianji.RouterAgent import RouterAgent
from agent.tianji.TextAgent import TextAgent
from agent.tja2a.TJA2AAgent import TJA2AAgent


def build_agents(checkpointer_provider, chat_session_dao, cancellation: CancellationManager) -> Dict[int, BaseAgent]:
    router = RouterAgent(checkpointer_provider, chat_session_dao, cancellation)
    text = TextAgent(chat_session_dao, cancellation)
    a2a = TJA2AAgent(checkpointer_provider, chat_session_dao, cancellation)
    return {
        router.id(): router,
        text.id(): text,
        a2a.id(): a2a,
    }

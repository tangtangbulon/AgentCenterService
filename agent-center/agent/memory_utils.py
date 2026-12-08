from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage


def scoped_thread_id(agent_id: int, user_id: int, session_id: str) -> str:
    return f"{int(agent_id)}:{int(user_id)}:{session_id}"


def find_dangling_tool_calls(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    """Return tool_call dicts from the trailing AIMessage if matching ToolMessages are missing."""
    if not messages:
        return []
    last_ai_idx = -1
    for idx in range(len(messages) - 1, -1, -1):
        if isinstance(messages[idx], AIMessage):
            last_ai_idx = idx
            break
    if last_ai_idx == -1:
        return []
    ai_msg = messages[last_ai_idx]
    tool_calls = getattr(ai_msg, "tool_calls", None) or []
    if not tool_calls:
        return []
    answered_ids = {
        getattr(m, "tool_call_id", None)
        for m in messages[last_ai_idx + 1 :]
        if isinstance(m, ToolMessage)
    }
    return [tc for tc in tool_calls if tc.get("id") and tc["id"] not in answered_ids]


async def heal_dangling_tool_calls(graph: Any, config: dict) -> int:
    """Repair interrupted checkpoints so DashScope/OpenAI never rejects unmatched tool_calls."""
    try:
        snapshot = await graph.aget_state(config)
    except Exception:
        return 0
    values = getattr(snapshot, "values", None) or {}
    messages = values.get("messages") or []
    missing = find_dangling_tool_calls(messages)
    if not missing:
        return 0
    synthetic = [
        ToolMessage(
            content='{"cancelled": true}',
            tool_call_id=tc["id"],
            name=tc.get("name", "cancelled_tool"),
        )
        for tc in missing
    ]
    await graph.aupdate_state(config, {"messages": synthetic})
    return len(synthetic)


def trim_history(messages: list[BaseMessage], max_messages: int = 20) -> list[BaseMessage]:
    """Keep leading SystemMessage (if any) and up to max_messages recent messages without splitting tool pairs."""
    if len(messages) <= max_messages:
        return list(messages)
    head: list[BaseMessage] = []
    rest = list(messages)
    if rest and isinstance(rest[0], SystemMessage):
        head = [rest[0]]
        rest = rest[1:]
    sliced = rest[-max_messages:]
    # Do not start sliced window on an orphan ToolMessage
    while sliced and isinstance(sliced[0], ToolMessage):
        sliced.pop(0)
    return head + sliced

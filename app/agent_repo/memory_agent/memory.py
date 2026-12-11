"""Long-term memory for the memory agent: a tool and a callback that WRITE memories.

Session state vs. memory:
    state ("user:" keys)  exact key/value pairs that the code writes itself
    memory (Memory Bank)  facts that an LLM extracts from conversations,
                          found again by similarity search across sessions

Two ways to WRITE memories (this module):
    1. after_agent_callback  → memorize_turn()     automatic, after every turn
    2. tool via ToolContext  → memorize_session()  on demand, when the user asks

Two ways to READ memories (ADK built-in tools, see agent.py):
    a. PreloadMemoryTool → searches memory with the user message before every
                           model call and adds the results to the request
    b. load_memory       → the model searches memory itself with its own query

Memory Bank generates memories asynchronously: new facts appear a few seconds
after a turn, not within the same turn.
"""

import structlog

from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import ToolContext

logger = structlog.get_logger(__name__)


async def memorize_session(tool_context: ToolContext) -> dict:
    """Save the whole conversation of this session to long-term memory.

    Use this when the user explicitly asks you to remember the conversation,
    e.g. "remember this", "save our chat", "don't forget what I told you".
    """
    try:
        # Sends all events of the session to the memory service. Memory Bank
        # extracts facts and consolidates them with the existing memories,
        # so facts already saved are updated rather than duplicated.
        await tool_context.add_session_to_memory()
    except ValueError as e:  # no memory service configured
        return {"status": "error", "message": str(e)}
    return {
        "status": "ok",
        "message": "Conversation sent to memory; facts are extracted in the background.",
    }


async def memorize_turn(callback_context: CallbackContext) -> None:
    """after_agent_callback: save the events of the current turn to memory.

    Only this turn's events (same invocation_id) are sent; earlier turns were
    already saved by previous calls. Returning None keeps the agent's response.
    """
    events = [
        event
        for event in callback_context.session.events
        if event.invocation_id == callback_context.invocation_id
    ]
    if not events:
        return None
    try:
        await callback_context.add_events_to_memory(events=events)
        logger.info("Turn sent to memory", event_count=len(events))
    except Exception:
        # Memory is a nice-to-have: never fail the user's turn because of it.
        logger.warning("Failed to save turn to memory", exc_info=True)
    return None

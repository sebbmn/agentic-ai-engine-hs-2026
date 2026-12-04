"""Session state for the summarizer: keys, tools and callbacks.

State scopes (by key prefix):
    (none)   this session only            e.g. "last_summary", "turn_count"
    user:    all sessions of this user    e.g. "user:summary_preferences"
    app:     all users of this app        e.g. "app:total_turns"
    temp:    current turn only, not saved

Three ways to WRITE state are used in this agent:
    1. a tool via ToolContext          → save_summary_preferences()
    2. output_key on the LlmAgent      → "last_summary" (see agent.py)
    3. a callback via CallbackContext  → count_turn()

Two ways to READ state:
    a. {key?} placeholders in the instruction (see prompt.py)
    b. tool_context.state.get(...) in a tool → get_summary_stats()
"""

from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import ToolContext

PREFERENCES_KEY = "user:summary_preferences"
LAST_SUMMARY_KEY = "last_summary"
TURN_COUNT_KEY = "turn_count"
TOTAL_TURNS_KEY = "app:total_turns"


def save_summary_preferences(preferences: str, tool_context: ToolContext) -> dict:
    """Save the user's summary preferences so they apply to all future summaries.

    Use this when the user states how summaries should generally look,
    e.g. length, audience, tone, format or language. Pass an empty string
    to clear the preferences.

    Args:
        preferences: The preferences in one short sentence,
            e.g. "Max 50 words, for a manager, in German."
    """
    # tool_context is injected by ADK and hidden from the model's tool schema.
    tool_context.state[PREFERENCES_KEY] = preferences
    return {"status": "saved" if preferences else "cleared", "preferences": preferences}


def get_summary_stats(tool_context: ToolContext) -> dict:
    """Get statistics and saved settings of the summarizer.

    Use this when the user asks about their saved preferences or how many
    requests have been handled.
    """
    state = tool_context.state
    return {
        "preferences": state.get(PREFERENCES_KEY, ""),
        "turns_in_this_session": state.get(TURN_COUNT_KEY, 0),
        "turns_all_users": state.get(TOTAL_TURNS_KEY, 0),
    }


def count_turn(callback_context: CallbackContext) -> None:
    """after_agent_callback: count summarizer turns per session and per app.

    Returning None keeps the agent's own response unchanged.
    """
    state = callback_context.state
    state[TURN_COUNT_KEY] = state.get(TURN_COUNT_KEY, 0) + 1
    state[TOTAL_TURNS_KEY] = state.get(TOTAL_TURNS_KEY, 0) + 1
    return None

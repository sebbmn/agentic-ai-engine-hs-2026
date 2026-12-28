"""Memory agent – a personal assistant that remembers the user across sessions.

Uses Agent Platform Memory Bank (VertexAiMemoryBankService, passed to the Runner
in agent_team_handler.py). Memories are scoped per app and user, so they survive
"New session" and restarts, and are shared by all Cloud Run instances.
"""

from google.adk.agents import LlmAgent
from google.adk.tools import load_memory
from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from app import config
from app.agent_repo.memory_agent.memory import memorize_session, memorize_turn
from app.agent_repo.memory_agent.prompt import MEMORY_AGENT_INSTRUCTION


memory_agent = LlmAgent(
    name="memory_agent",
    model=config.DEFAULT_LLM_MODEL,
    description="Personal assistant that remembers the user across sessions.",
    instruction=MEMORY_AGENT_INSTRUCTION,
    tools=[
        # Built-in: runs before every model call (the model never calls it),
        # searches memory with the user's message and inserts the matching
        # facts into the request as <PAST_CONVERSATIONS>.
        PreloadMemoryTool(),
        # Built-in: function tool the model calls with its own search query,
        # e.g. when the user asks "what do you know about me?".
        load_memory,
        # Custom: saves the whole session to memory when the user asks for it.
        memorize_session,
    ],
    # Saves every turn to memory automatically (see memory.py).
    after_agent_callback=memorize_turn,
)

# Exposed for `adk web app/agent_repo` and `adk eval`.
root_agent = memory_agent

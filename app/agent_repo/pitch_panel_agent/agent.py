"""Pitch panel – an agent team that evaluates startup pitches like a TV show.

Workflow:
    pitch_panel_agent (SequentialAgent)
    ├─ market_analyst      google_search            → state["market_research"]
    ├─ investor_panel      (ParallelAgent)
    │   ├─ venture_capitalist                       → state["verdict_vc"]
    │   ├─ skeptic_investor                         → state["verdict_skeptic"]
    │   └─ fan_investor                             → state["verdict_fan"]
    └─ show_host           reads all state keys     → final wrap-up

Agents share data through session state: output_key saves an agent's final
answer under a key, and {key} placeholders in later instructions read it.
"""

from google.adk.agents import LlmAgent, ParallelAgent, SequentialAgent
from google.adk.tools import google_search

from app import config
from app.agent_repo.pitch_panel_agent.prompt import (
    FAN_INVESTOR_INSTRUCTION,
    MARKET_ANALYST_INSTRUCTION,
    SHOW_HOST_INSTRUCTION,
    SKEPTIC_INVESTOR_INSTRUCTION,
    VENTURE_CAPITALIST_INSTRUCTION,
)


# Step 1: research. google_search is its only tool, so no wrapper is needed.
market_analyst = LlmAgent(
    name="market_analyst",
    model=config.DEFAULT_LLM_MODEL,
    description="Researches competitors and market facts for a startup pitch.",
    instruction=MARKET_ANALYST_INSTRUCTION,
    tools=[google_search],
    output_key="market_research",
)

# Step 2: three investor personas judge the pitch at the same time.
venture_capitalist = LlmAgent(
    name="venture_capitalist",
    model=config.DEFAULT_LLM_MODEL,
    description="Numbers-driven investor focused on scale and business model.",
    instruction=VENTURE_CAPITALIST_INSTRUCTION,
    output_key="verdict_vc",
)

skeptic_investor = LlmAgent(
    name="skeptic_investor",
    model=config.DEFAULT_LLM_MODEL,
    description="Brutally honest investor looking for reasons the idea fails.",
    instruction=SKEPTIC_INVESTOR_INSTRUCTION,
    output_key="verdict_skeptic",
)

fan_investor = LlmAgent(
    name="fan_investor",
    model=config.DEFAULT_LLM_MODEL,
    description="Enthusiastic investor looking for what is brilliant about the idea.",
    instruction=FAN_INVESTOR_INSTRUCTION,
    output_key="verdict_fan",
)

investor_panel = ParallelAgent(
    name="investor_panel",
    description="Three investors evaluate the pitch in parallel.",
    sub_agents=[venture_capitalist, skeptic_investor, fan_investor],
)

# Step 3: the host combines everything into the final verdict.
show_host = LlmAgent(
    name="show_host",
    model=config.DEFAULT_LLM_MODEL,
    description="Wraps up the round with a verdict table and a score.",
    instruction=SHOW_HOST_INSTRUCTION,
)

pitch_panel_agent = SequentialAgent(
    name="pitch_panel_agent",
    description="Startup pitch show: market research, three investors, final verdict.",
    sub_agents=[market_analyst, investor_panel, show_host],
)

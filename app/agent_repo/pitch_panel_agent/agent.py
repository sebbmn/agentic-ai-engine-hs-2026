"""Pitch panel – an agent team that evaluates startup pitches like a TV show.

Workflow:
    pitch_panel_agent (SequentialAgent)
    ├─ market_analyst        google_search         → state["market_research"]
    ├─ investor_panel        (ParallelAgent)       → first verdicts
    │   ├─ victoria_vance                          → state["verdict_vc"]
    │   ├─ sam_sterling                            → state["verdict_skeptic"]
    │   └─ felix_fox                               → state["verdict_fan"]
    ├─ debate                (LoopAgent, max 2 rounds)
    │   ├─ victoria_vance_debate                   → overwrites state["verdict_vc"]
    │   ├─ sam_sterling_debate                     → overwrites state["verdict_skeptic"]
    │   ├─ felix_fox_debate                        → overwrites state["verdict_fan"]
    │   └─ moderator         exit_loop if nobody changed their mind
    └─ show_host             reads all state keys  → final wrap-up

Agents share data through session state: output_key saves an agent's final
answer under a key, and {key} placeholders in later instructions read it.
"""

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.tools import exit_loop, google_search

from app import config
from app.agent_repo.pitch_panel_agent.prompt import (
    DEBATE_TASK,
    FIRST_VERDICT_TASK,
    INVESTORS,
    MARKET_ANALYST_INSTRUCTION,
    MODERATOR_INSTRUCTION,
    SHOW_HOST_INSTRUCTION,
)

DEBATE_MAX_ROUNDS = 2


def _investor(investor: dict, *, suffix: str, task: str) -> LlmAgent:
    """Create one investor agent.

    An ADK agent can only have one parent, so the panel and the debate round
    each need their own instances – built from the same persona.
    """
    return LlmAgent(
        name=f"{investor['agent_name']}{suffix}",
        model=config.DEFAULT_LLM_MODEL,
        description=f"{investor['label']}, investor on the pitch panel.",
        instruction=investor["persona"] + task,
        output_key=investor["state_key"],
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

# Step 2: three investors give their first verdict at the same time.
investor_panel = ParallelAgent(
    name="investor_panel",
    description="Three investors evaluate the pitch in parallel.",
    sub_agents=[_investor(i, suffix="", task=FIRST_VERDICT_TASK) for i in INVESTORS.values()],
)

# Step 3: debate. Investors react to each other in turn; the moderator ends the
# loop early (exit_loop) once nobody changes their mind.
moderator = LlmAgent(
    name="moderator",
    model=config.DEFAULT_LLM_MODEL,
    description="Ends the debate once the positions are settled.",
    instruction=MODERATOR_INSTRUCTION,
    tools=[exit_loop],
)

debate = LoopAgent(
    name="debate",
    description="Investors react to each other until positions are settled.",
    max_iterations=DEBATE_MAX_ROUNDS,
    sub_agents=[
        *(_investor(i, suffix="_debate", task=DEBATE_TASK) for i in INVESTORS.values()),
        moderator,
    ],
)

# Step 4: the host combines everything into the final verdict.
show_host = LlmAgent(
    name="show_host",
    model=config.DEFAULT_LLM_MODEL,
    description="Wraps up the round with a verdict table and a score.",
    instruction=SHOW_HOST_INSTRUCTION,
)

pitch_panel_agent = SequentialAgent(
    name="pitch_panel_agent",
    description="Startup pitch show: research, investor verdicts, debate, final wrap-up.",
    sub_agents=[market_analyst, investor_panel, debate, show_host],
)


# Display names and icons for the chat UI (one bubble per team member).
MEMBERS: dict[str, dict] = {
    "market_analyst": {"label": "Market Analyst", "icon": "🔎"},
    "moderator": {"label": "Moderator", "icon": "🔔"},
    "show_host": {"label": "Show Host", "icon": "🎤"},
    **{
        f"{i['agent_name']}{suffix}": {"label": i["label"], "icon": i["icon"]}
        for i in INVESTORS.values()
        for suffix in ("", "_debate")
    },
}

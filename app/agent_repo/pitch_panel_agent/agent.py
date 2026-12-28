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
    ├─ show_host             reads all state keys  → state["show_wrap_up"]
    └─ report_clerk          save_document         → pitch report as .md + .pdf artifacts

Agents share data through session state: output_key saves an agent's final
answer under a key, and {key} placeholders in later instructions read it.

Artifacts (files, stored in GCS by the Runner's artifact service):
    load: market_analyst uses load_artifacts to read an uploaded pitch deck
    save: report_clerk uses save_document to write the report as Markdown + PDF
"""

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.tools import exit_loop, load_artifacts
from google.adk.tools.google_search_tool import GoogleSearchTool

from app import config
from app.context.artifacts.document_tools import save_document
from app.context.okf import OkfToolset
from app.agent_repo.pitch_panel_agent.prompt import (
    DEBATE_TASK,
    FIRST_VERDICT_TASK,
    INVESTORS,
    MARKET_ANALYST_INSTRUCTION,
    MODERATOR_INSTRUCTION,
    REPORT_CLERK_INSTRUCTION,
    SHOW_HOST_INSTRUCTION,
)

DEBATE_MAX_ROUNDS = 2

# Open Knowledge Format (OKF) knowledge base: structured Markdown + YAML
# frontmatter + semantic links for startup benchmarks, regulation, and moats.
okf_toolset = OkfToolset()


def _investor(investor: dict, *, suffix: str, task: str, tools: list | None = None) -> LlmAgent:
    """Create one investor agent.

    An ADK agent can only have one parent, so the panel and the debate round
    each need their own instances – built from the same persona.
    """
    return LlmAgent(
        name=f"{investor['agent_name']}{suffix}",
        model=config.DEFAULT_LLM_MODEL,
        description=f"{investor['label']}, investor on the pitch panel.",
        instruction=investor["persona"] + task,
        tools=tools or [],
        output_key=investor["state_key"],
    )


# Step 1: research. Reads an uploaded pitch deck (load_artifacts), searches
# the web, and consults the OKF startup-evaluation knowledge base.
# Built-in google_search can't be combined with other tools, so ADK wraps it
# in a search-only sub-agent (bypass_multi_tools_limit).
market_analyst = LlmAgent(
    name="market_analyst",
    model=config.DEFAULT_LLM_MODEL,
    description="Researches competitors, market facts, and OKF investment benchmarks for a startup pitch.",
    instruction=MARKET_ANALYST_INSTRUCTION,
    tools=[GoogleSearchTool(bypass_multi_tools_limit=True), load_artifacts, okf_toolset],
    output_key="market_research",
)

# Step 2: three investors give their first verdict at the same time (with OKF access).
investor_panel = ParallelAgent(
    name="investor_panel",
    description="Three investors evaluate the pitch in parallel.",
    sub_agents=[
        _investor(i, suffix="", task=FIRST_VERDICT_TASK, tools=[okf_toolset])
        for i in INVESTORS.values()
    ],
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
    output_key="show_wrap_up",
)

# Step 5: the clerk writes the full report and saves it as downloadable files.
report_clerk = LlmAgent(
    name="report_clerk",
    model=config.DEFAULT_LLM_MODEL,
    description="Saves the pitch report as Markdown and PDF files.",
    instruction=REPORT_CLERK_INSTRUCTION,
    tools=[save_document],
)

pitch_panel_agent = SequentialAgent(
    name="pitch_panel_agent",
    description="Startup pitch show: research, investor verdicts, debate, wrap-up, PDF report.",
    sub_agents=[market_analyst, investor_panel, debate, show_host, report_clerk],
)

# Exposed for `adk web app/agent_repo` and `adk eval`.
root_agent = pitch_panel_agent


# Display names and icons for the chat UI (one bubble per team member).
MEMBERS: dict[str, dict] = {
    "market_analyst": {"label": "Market Analyst", "icon": "🔎"},
    "moderator": {"label": "Moderator", "icon": "🔔"},
    "show_host": {"label": "Show Host", "icon": "🎤"},
    "report_clerk": {"label": "Report Clerk", "icon": "🗂️"},
    **{
        f"{i['agent_name']}{suffix}": {"label": i["label"], "icon": i["icon"]}
        for i in INVESTORS.values()
        for suffix in ("", "_debate")
    },
}

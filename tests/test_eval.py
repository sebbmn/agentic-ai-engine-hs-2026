"""ADK evaluation tests: schema validation, `adk web` discovery, and optional live eval runs.

Schema and discovery tests run completely offline (no LLM/GCP calls).
To execute live LLM evaluations against Vertex AI / Gemini:

    RUN_LIVE_EVAL=1 pytest tests/test_eval.py -k live

Or interactively via the ADK Web UI (Slide 194):

    adk web app/agent_repo
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from google.adk.cli.utils.agent_loader import AgentLoader
from google.adk.evaluation.agent_evaluator import AgentEvaluator
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.evaluation.local_eval_sets_manager import LocalEvalSetsManager

ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = ROOT / "app" / "agent_repo"


def test_adk_web_agent_discovery():
    """Verify `adk web app/agent_repo` discovers and loads every registered agent."""
    loader = AgentLoader(str(AGENTS_DIR))
    discovered = loader.list_agents()

    expected = [
        "greeting_agent",
        "memory_agent",
        "pitch_panel_agent",
        "summarizer_agent",
        "weather_agent",
    ]
    assert discovered == expected

    for agent_name in expected:
        loaded = loader.load_agent(agent_name)
        assert loaded is not None
        assert loaded.name == agent_name


def test_eval_sets_and_configs_validate_against_adk_schemas():
    """Verify all *.evalset.json and test_config.json files conform to ADK 2.16 schemas."""
    evalset_files = sorted(AGENTS_DIR.glob("*/*.evalset.json"))
    assert len(evalset_files) >= 3

    for path in evalset_files:
        eval_set = EvalSet.model_validate_json(path.read_text(encoding="utf-8"))
        assert eval_set.eval_set_id
        assert len(eval_set.eval_cases) >= 1
        for case in eval_set.eval_cases:
            assert case.eval_id
            assert case.conversation

    config_files = sorted(AGENTS_DIR.glob("*/test_config.json"))
    assert len(config_files) >= 2
    for path in config_files:
        cfg = EvalConfig.model_validate_json(path.read_text(encoding="utf-8"))
        assert cfg.criteria


def test_local_eval_sets_manager_lists_eval_sets():
    """Verify the `adk web` Eval UI manager finds our EvalSets."""
    manager = LocalEvalSetsManager(str(AGENTS_DIR))
    assert "greeting_basic" in manager.list_eval_sets("greeting_agent")
    assert "summarizer_tools" in manager.list_eval_sets("summarizer_agent")
    assert "pitch_panel_okf" in manager.list_eval_sets("pitch_panel_agent")


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.getenv("RUN_LIVE_EVAL", "0") != "1",
    reason="Set RUN_LIVE_EVAL=1 with valid GCP credentials to execute live LLM evaluations.",
)
async def test_live_greeting_agent_eval():
    """Run the Greeting Agent EvalSet against Gemini using ADK's AgentEvaluator."""
    await AgentEvaluator.evaluate(
        agent_module="app.agent_repo.greeting_agent",
        eval_dataset_file_path_or_dir=str(
            AGENTS_DIR / "greeting_agent" / "greeting_basic.evalset.json"
        ),
        num_runs=1,
    )

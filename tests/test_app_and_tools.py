"""Unit tests for summarizer session state, Markdown/PDF document artifacts, and FastAPI routes."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.agent_repo.summarizer_agent.state import (
    PREFERENCES_KEY,
    TOTAL_TURNS_KEY,
    TURN_COUNT_KEY,
    count_turn,
    get_summary_stats,
    save_summary_preferences,
)
from app.api.fastapi_app import create_app
from app.context.artifacts.document_tools import save_document


def test_summarizer_state_tools_and_callback():
    state: dict = {}
    ctx = SimpleNamespace(state=state)

    saved = save_summary_preferences("Max 50 words, in German.", ctx)
    assert saved["status"] == "saved"
    assert state[PREFERENCES_KEY] == "Max 50 words, in German."

    assert count_turn(ctx) is None
    assert count_turn(ctx) is None
    assert state[TURN_COUNT_KEY] == 2
    assert state[TOTAL_TURNS_KEY] == 2

    stats = get_summary_stats(ctx)
    assert stats == {
        "preferences": "Max 50 words, in German.",
        "turns_in_this_session": 2,
        "turns_all_users": 2,
    }

    cleared = save_summary_preferences("", ctx)
    assert cleared["status"] == "cleared"
    assert state[PREFERENCES_KEY] == ""


def test_save_document_markdown_and_pdf():
    saved_artifacts: list[tuple[str, bytes, str]] = []

    class _FakeToolContext:
        async def save_artifact(self, *, filename: str, artifact):
            saved_artifacts.append((filename, artifact.inline_data.data, artifact.inline_data.mime_type))
            return len(saved_artifacts) - 1

    res = asyncio.run(
        save_document(
            title="Pitch report: AuditPilot!",
            markdown="# Pitch report: AuditPilot\n\n- Strong B2B compliance wedge\n- Good traction\n",
            formats=["md", "pdf"],
            tool_context=_FakeToolContext(),
        )
    )

    assert res["status"] == "ok"
    assert [item["filename"] for item in res["saved"]] == [
        "pitch-report-auditpilot.md",
        "pitch-report-auditpilot.pdf",
    ]
    assert saved_artifacts[0][2] == "text/markdown"
    assert saved_artifacts[1][2] == "application/pdf"
    assert saved_artifacts[1][1].startswith(b"%PDF")


def test_fastapi_health_and_agent_registry():
    client = TestClient(create_app())

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    agents_resp = client.get("/api/v1/agents")
    assert agents_resp.status_code == 200
    agents = {a["id"]: a for a in agents_resp.json()["agents"]}
    assert {
        "greeting_agent",
        "summarizer_agent",
        "weather_agent",
        "memory_agent",
        "pitch_panel_agent",
    }.issubset(agents.keys())
    assert agents["pitch_panel_agent"]["has_artifacts"] is True
    assert agents["memory_agent"]["has_memory"] is True

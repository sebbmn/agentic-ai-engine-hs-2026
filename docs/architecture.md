# Architecture, Runner & Evaluation Guide

Notes covering the Lecture 4 (OKF), Lecture 5 (ADK Runner & FastAPI/WebSocket backend), and Lecture 7 (Evaluation) hands-on exercises.

## 1. ADK Runner Implementation (Slide 133)

The app uses the **ADK Runner** runtime (full control over execution, services, and plugins) rather than `adk api_server` or a managed Agent Engine deployment:

```
agentic_ai_main.py
  └─ create_app()                      # FastAPI + OpenTelemetry + static UI + routers
       └─ ws_connection_handler        # One WebSocketConnectionHandler singleton
            └─ AgentTeamHandler        # One per WebSocket connection; shares session_handler
                 ├─ create_agent_app() # Wraps root_agent in ADK App + SaveFilesAsArtifactsPlugin
                 └─ Runner(
                      app=agent_app,
                      session_service=session_handler.service,          # VertexAiSessionService / InMemory
                      artifact_service=artifact_service_handler.service,# GcsArtifactService / InMemory
                      memory_service=memory_bank_handler.service,       # VertexAiMemoryBankService / InMemory
                    )
```

Key execution path in `app/handlers/agent_team_handler.py`:
1. **`create_agent_team_runner(agent_id)`** looks up the agent in `AGENT_REGISTRY`, wraps it in an ADK `App(name=f"{agent.name}_app", root_agent=agent, plugins=[SaveFilesAsArtifactsPlugin()])`, resolves or creates a `Session` via `SessionHandler`, and instantiates `google.adk.runners.Runner`.
2. **`_build_user_content(text, files)`** builds a `google.genai.types.Content(role="user")` — inlining UTF-8 text attachments and passing binary attachments (PDFs, images) as `inline_data` so `SaveFilesAsArtifactsPlugin` automatically saves them as versioned artifacts and inserts `[Uploaded Artifact: "<name>"]` into the prompt.
3. **`stream_agent_response(...)`** calls `self.runner.run_async(user_id=..., session_id=..., new_message=...)`, which executes the ADK event loop:
   - Loads session history & state from `session_service`.
   - Invokes the agent (or workflow: `SequentialAgent`, `ParallelAgent`, `LoopAgent`, `RemoteA2aAgent`), tool calls (built-in tools, Python function tools, `BaseToolset`, `McpToolset`), and callbacks (`after_agent_callback`).
   - Applies state updates atomically via `event.actions.state_delta` and persists events back to `session_service`.
   - Yields each text-bearing event (`partial` / `final`, tagged with `author`) back to the caller.
4. **`_log_session()`** inspects the updated `Session` after each turn and emits a structured log entry with `session_id`, `event_count`, `state`, and `last_update_time`.

## 2. FastAPI + WebSocket Backend Architecture (Slide 141)

The backend follows a **REST + WebSocket** architecture (`app/api/fastapi_app.py`):

- **Static UI & Health:** `GET /` serves `app/ui/chat.html`, `/static/*` serves CSS/JS, and `GET /health` serves Cloud Run startup/liveness probes (excluded from OTel traces).
- **REST API (`app/api/v1/agent_router.py`):**
  - `GET /api/v1/agents` — registered agents and capability flags (`has_artifacts`, `has_memory`, `has_rag`, `members`).
  - `GET /api/v1/artifacts` & `GET /api/v1/artifacts/download` — list/download session artifacts from GCS.
  - `GET /api/v1/session?agent_id=...` — inspect live session state and chronological events.
  - `GET /api/v1/memories?agent_id=...` — list or search Memory Bank facts.
  - `GET/POST/DELETE /api/v1/rag/*` — manage Vertex AI RAG corpus files.
- **Bidirectional WebSocket (`app/api/v1/ws_router.py` → `app/handlers/ws_connection_handler.py`):**
  - Endpoint: `/api/v1/ws/chat` (`ws://` locally, automatically upgrades to `wss://` over HTTPS on Cloud Run).
  - Client sends JSON frames with `action`: `select_agent`, `new_session`, or `message` (with optional base64-encoded `files`).
  - Server streams `agent_ready`, one or more `partial`/`final` frames per sub-agent (`author` drives per-member chat bubbles in `app/ui/js/chat.js`), and a terminal `done` frame so the UI re-enables input and refreshes the Artifacts/Memory panels.

## 3. Open Knowledge Format (OKF) Knowledge Base (Slide 124)

Implemented in `app/context/okf/`:
- **Corpus (`app/context/okf/corpus/*.md`):** 6 interconnected Markdown documents with YAML frontmatter (`id`, `title`, `type`, `tags`, `summary`, `provenance`, `updated`, and typed semantic `links`) covering startup pitch evaluation (DACH/EU valuation benchmarks, unit economics, market sizing, EU/Swiss regulatory risks, moats, and pitch red flags).
- **Custom `BaseToolset` (`OkfToolset`):** exposes 4 tools for progressive context loading:
  1. `list_okf_nodes` (metadata catalog only — avoids context rot),
  2. `search_okf_nodes` (keyword/tag ranking),
  3. `read_okf_node` (full Markdown body + provenance + incoming/outgoing links),
  4. `get_linked_okf_nodes` (graph traversal across semantic links).
- **Agent integration:** wired into `pitch_panel_agent` (`market_analyst` and the three `investor_panel` personas). Ships inside `app/` so it works identically locally and on Cloud Run without external vector DB setup.

## 4. Running ADK Evaluations (Slide 194)

Every agent under `app/agent_repo/` exports `root_agent` so ADK's CLI and Web UI discover all five agents automatically.

### Eval Sets included
- `app/agent_repo/greeting_agent/greeting_basic.evalset.json` + `test_config.json` (`final_response_match_v2` + `rubric_based_final_response_quality_v1` with `conciseness`, `user_intent`, `tone`).
- `app/agent_repo/summarizer_agent/summarizer_tools.evalset.json` + `test_config.json` (`tool_trajectory_avg_score` + `rubric_based_final_response_quality_v1` with `groundedness`, `conciseness`).
- `app/agent_repo/pitch_panel_agent/pitch_panel_okf.evalset.json` (verifies OKF tool calls and `save_document` trajectory).

### Run via `adk web` (Interactive Web UI)
```bash
adk web app/agent_repo
```
Open the URL printed by `adk web`, choose an agent (e.g. `greeting_agent`), open the **Eval** tab in the side panel, select the Eval Set (e.g. `greeting_basic`), and click **Run Evaluation**.

### Run via `pytest`
```bash
# Offline unit, schema & agent discovery tests (no GCP calls):
pytest

# Live LLM evaluation via ADK's AgentEvaluator (requires GCP ADC credentials):
RUN_LIVE_EVAL=1 pytest tests/test_eval.py -k live
```

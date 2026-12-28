# Agentic AI Engineering

Multi-agent system built with **Google ADK**, **FastAPI + WebSocket**, **MCP**, **A2A**, **Open Knowledge Format (OKF)**, **Memory Bank**, **GCS Artifacts**, **OpenTelemetry**, and **Google Cloud Run**.

## Agents & Services

| Component | Path | Description |
|---|---|---|
| **Welcome Agent** | `app/agent_repo/greeting_agent/` | Onboarding and course setup assistant. |
| **Summarizer Agent** | `app/agent_repo/summarizer_agent/` | Summarizes text, uploaded files, URLs (`url_context`, `load_web_page`), web search (`google_search`), and Wikipedia (MCP); persists preferences in session state; reviewed via A2A by `summary_critic`. |
| **Weather Agent** | `app/agent_repo/weather_agent/` | Current weather and forecasts via the Weather MCP server (Open-Meteo API). |
| **Memory Agent** | `app/agent_repo/memory_agent/` | Cross-session personal assistant backed by Agent Platform Memory Bank. |
| **Pitch Panel** | `app/agent_repo/pitch_panel_agent/` | Multi-agent team (`SequentialAgent` / `ParallelAgent` / `LoopAgent`) using Google Search, an OKF startup-evaluation corpus (`app/context/okf/`), pitch deck uploads, and Markdown/PDF report artifacts. |
| **Weather MCP** | `mcp_servers/weather/` | Streamable HTTP MCP server (`localhost:8001/mcp`, Open-Meteo). |
| **Wikipedia MCP** | `mcp_servers/wikipedia/` | Streamable HTTP MCP server (`localhost:8003/mcp`, Wikipedia API). |
| **Summary Critic (A2A)** | `a2a_agents/summary_critic/` | External A2A review agent (`localhost:8002`). |

## Prerequisites

- Python `3.15.2` and [`uv`](https://docs.astral.sh/uv/)
- Google Cloud account with billing enabled and [`gcloud` CLI](https://docs.cloud.google.com/sdk/docs/install-sdk)

## Setup

### 1. Google Cloud

```bash
gcloud init
gcloud auth application-default login
gcloud config set project <PROJECT_ID>
gcloud services enable aiplatform.googleapis.com --project=<PROJECT_ID>

gcloud storage buckets create gs://<BUCKET_NAME> \
  --project=<PROJECT_ID> \
  --location=europe-west3 \
  --uniform-bucket-level-access
```

### 2. Dependencies

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install uv
uv sync
uv pip install -e .
```

### 3. Environment

```bash
cp .env.example .env
```

Set these required variables in `.env`:

| Variable | Value |
|---|---|
| `GOOGLE_APPLICATION_CREDENTIALS` | Path to ADC JSON (`~/.config/gcloud/application_default_credentials.json`) |
| `GOOGLE_CLOUD_PROJECT` | Your GCP project ID |
| `GOOGLE_CLOUD_STORAGE_BUCKET` | Your GCS bucket name |
| `GOOGLE_CLOUD_LOCATION` | `europe-west3` |
| `GOOGLE_GENAI_USE_ENTERPRISE` | `TRUE` |

## Run Locally

Start the main app (chat UI at **http://localhost:8000**):

```bash
uvicorn agentic_ai_main:app --reload --port 8000
```

Start the sidecar services in separate terminals as needed:

```bash
python mcp_servers/weather/server.py                              # http://localhost:8001/mcp
python mcp_servers/wikipedia/server.py                            # http://localhost:8003/mcp
uvicorn server:app --app-dir a2a_agents/summary_critic --port 8002 # http://localhost:8002
```

## Testing & Evaluation

```bash
# Offline unit, MCP, OKF, and ADK eval schema tests
pytest

# Interactive ADK Web UI & Eval tab
adk web app/agent_repo

# Live LLM evaluation via ADK AgentEvaluator (requires GCP credentials)
RUN_LIVE_EVAL=1 pytest tests/test_eval.py -k live
```

## Cloud Run Deployment

```bash
PROJECT_ID=<PROJECT_ID> ./scripts/setup_iam.sh
gcloud builds submit --region=europe-west3 --config deploy/cloudbuild.yaml .
```

See [deploy/README.md](deploy/README.md) for Artifact Registry setup, scaling, and teardown.

## Documentation

- [docs/architecture.md](docs/architecture.md) — ADK Runner, FastAPI/WebSocket backend, OKF corpus, and evaluation
- [docs/observability.md](docs/observability.md) — Cloud Logging, Monitoring, Trace (OpenTelemetry), and Audit Logs
- [app/agent_repo/pitch_panel_agent/README.md](app/agent_repo/pitch_panel_agent/README.md) — Pitch Panel workflow and state flow
- [deploy/README.md](deploy/README.md) — Cloud Run 4-container deployment and cost controls

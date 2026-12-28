# Deployment

This guide covers deploying the application to **Cloud Run**.

Complete the local setup in the [main README](../README.md) first:

- [1. Prerequisites](../README.md#1-prerequisites)
- [2. Google Cloud Setup](../README.md#2-google-cloud-setup): project, billing limit, login, Cloud Storage bucket and Agent Platform API
- [4. Project Setup](../README.md#4-project-setup)
- [5. Configure `.env`](../README.md#5-configure-env)
- [6. Run the Application locally](../README.md#6-run-the-application-locally)

## 1. Cloud Run Deployment

The application deploys to Cloud Run as **one service with four containers** (one ingress container + three sidecars). The containers of an instance share `localhost`, so the app reaches the sidecars at the same URLs as locally, and the sidecars get no public URL:

| Container | Image | Description | Port |
|---|---|---|---|
| `app` (ingress) | `agentic-ai-engineering` | FastAPI + ADK agents (uvicorn), the only container that receives traffic | 8080 |
| `weather-mcp` (sidecar) | `weather-mcp` | Weather MCP server (Open-Meteo API), used by the Weather agent | 8001 |
| `wikipedia-mcp` (sidecar) | `wikipedia-mcp` | Wikipedia MCP server, used by the Summarizer agent | 8003 |
| `summary-critic` (sidecar) | `summary-critic` | A2A summary critic, used by the Summarizer | 8002 |

### 1.1 Architecture

**Regions:** the Cloud Run service runs in **`europe-north1`** (Finland, Tier 1 pricing: cheaper CPU and memory than `europe-west3`, which is Tier 2). Everything else stays in **`europe-west3`**: Gemini, Agent Runtime (Sessions + Memory Bank), RAG Engine, the Cloud Storage bucket, Artifact Registry and Cloud Build. The calls between the two EU regions add a little latency and minor data-transfer costs (text only).

```
Cloud Run instance (scales 0 … 2), containers share localhost
┌─────────────────────────────────────────────────────────┐
│  ┌──────────────────────┐    localhost:8001/mcp         │
│  │  app (port 8080)     │──────────► weather-mcp        │
│  │  FastAPI + ADK       │    localhost:8002             │
│  │  agents              │──────────► summary-critic     │
│  └──────────────────────┘                               │
└──────────────┬──────────────────────────────────────────┘
               │
               ▼
        Agent Platform APIs
        (Sessions, Memory Bank, RAG Engine, Gemini)
        GCS (Artifacts)
        Cloud Trace (OpenTelemetry)
```

Services the app uses on Cloud Run:

- **VertexAiSessionService**: persistent sessions that survive container restarts and scale-out (backed by Agent Runtime in `europe-west3`)
- **VertexAiMemoryBankService**: long-term agent memory (same Agent Runtime)
- **GcsArtifactService**: artifact storage in Cloud Storage
- **Gemini**: LLM inference via Gemini Enterprise Agent Platform

### 1.2 Key files

| File | Purpose |
|---|---|
| `deploy/Dockerfile` | Main app container image |
| `mcp_servers/weather/Dockerfile` | Weather MCP sidecar image |
| `mcp_servers/wikipedia/Dockerfile` | Wikipedia MCP sidecar image |
| `a2a_agents/summary_critic/Dockerfile` | Summary critic sidecar image |
| `deploy/service.yaml` | Cloud Run service definition (Knative) |
| `deploy/cloudbuild.yaml` | Cloud Build pipeline: builds and pushes the three images, then deploys them |
| `scripts/setup_iam.sh` | One-time setup: enables the APIs and grants the IAM roles |

The image installs exactly the package versions in `uv.lock`, without the `dev` group. The ADK evaluation tools are therefore not in the image: evals run locally only.

### 1.3 One-time setup

Run these steps once per project, from the project root. The commands use bash syntax; on Windows, run them in Git Bash.

**1. Enable the APIs and grant the IAM roles:**

```bash
PROJECT_ID=<PROJECT_ID> ./scripts/setup_iam.sh
```

The script enables Agent Platform, Cloud Storage, Cloud Run, Cloud Build, Artifact Registry and Cloud Logging. It then grants roles to two service accounts:

- **Cloud Run runtime service account** (Compute Engine default): Agent Platform, Cloud Storage and logging
- **Cloud Build service account**: push images, deploy to Cloud Run, act as the runtime service account

> **Note:** Newer projects may run Cloud Build as the Compute Engine default service account instead of `<PROJECT_NUMBER>@cloudbuild.gserviceaccount.com`. The build log shows which account a build used. If it's the Compute Engine one, pass it to the script: `CLOUDBUILD_SA=<PROJECT_NUMBER>-compute@developer.gserviceaccount.com`.

**2. Create the Artifact Registry repository for the images:**

```bash
gcloud artifacts repositories create agentic-ai-engineering \
  --repository-format=docker \
  --location=europe-west3
```

**Limit the image storage (cost control).** Every deploy pushes three new images (several hundred MB each), and Artifact Registry bills storage above the free 0.5 GB. This cleanup policy keeps the 3 newest versions of each image and deletes the rest:

```bash
cat > /tmp/ar-cleanup.json <<'JSON'
[
  {"name": "keep-3-newest", "action": {"type": "Keep"},
   "mostRecentVersions": {"keepCount": 3}},
  {"name": "delete-older", "action": {"type": "Delete"},
   "condition": {"tagState": "any", "olderThan": "1d"}}
]
JSON
gcloud artifacts repositories set-cleanup-policies agentic-ai-engineering \
  --location=europe-west3 --policy=/tmp/ar-cleanup.json --no-dry-run
```

Cloud Run imports its own copy of an image at deploy time and keeps it while a revision serves traffic, so deleting old images never breaks the running service. A rollback to a much older revision may fail if its image was deleted; redeploy instead.

**3. Allow Cloud Trace export:**

OpenTelemetry traces (FastAPI HTTP spans + ADK agent/LLM/tool spans) are exported to **Cloud Trace** automatically on Cloud Run, over OTLP to the Telemetry API (`telemetry.googleapis.com`). Enable that API and give the runtime service account the `cloudtrace.agent` role, which includes the `telemetry.traces.write` permission:

```bash
PROJECT_ID=$(gcloud config get-value project)
PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')

gcloud services enable telemetry.googleapis.com

gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/cloudtrace.agent"
```

ADK's metrics (agent/tool duration, token usage) are exported to **Cloud Monitoring** when `OTEL_METRICS_ENABLED=true` (set in `deploy/service.yaml`). That needs one more role:

```bash
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/monitoring.metricWriter"
```

See [docs/observability.md](../docs/observability.md) for where to find logs, metrics, traces and audit logs.

View traces in **Cloud Console → Trace → Trace explorer**.

To enable telemetry locally, set `OTEL_ENABLED=true` (requires `gcloud auth application-default login`). To keep only 10 % of traces, set `OTEL_TRACES_SAMPLER_RATIO=0.1`.

**4. Point `deploy/service.yaml` at your bucket:**

Set `GOOGLE_CLOUD_STORAGE_BUCKET` in `deploy/service.yaml` to the bucket you created in the [main README](../README.md#24-create-a-cloud-storage-bucket).

### 1.4 Deploy with Cloud Build (recommended)

From the project root:

```bash
gcloud builds submit --region=europe-west3 --config deploy/cloudbuild.yaml .
```

Cloud Build runs in Google Cloud, so you don't need Docker locally. The pipeline:

1. Builds the three images in parallel (app, `weather-mcp`, `summary-critic`) and tags each with the build ID and `latest`
2. Pushes them to Artifact Registry: `europe-west3-docker.pkg.dev/<PROJECT_ID>/agentic-ai-engineering/<image>`
3. Fills in the project ID and the build ID tags in `deploy/service.yaml`, then deploys a new Cloud Run revision
4. Allows public access, so the chat UI opens without login (see [1.6](#16-public-access))

`gcloud builds submit` uploads your local files, including uncommitted changes. Files listed in `.gitignore`, such as `.env` and `.venv`, are not uploaded.

### 1.5 Deploy manually (step by step)

This requires Docker running locally.

**1. Let Docker push to Artifact Registry** (once):

```bash
gcloud auth configure-docker europe-west3-docker.pkg.dev
```

**2. Build and push the three images:**

```bash
REPO=europe-west3-docker.pkg.dev/<PROJECT_ID>/agentic-ai-engineering
docker build --platform linux/amd64 -t $REPO/agentic-ai-engineering:latest -f deploy/Dockerfile .
docker build --platform linux/amd64 -t $REPO/weather-mcp:latest mcp_servers/weather
docker build --platform linux/amd64 -t $REPO/summary-critic:latest a2a_agents/summary_critic
docker push $REPO/agentic-ai-engineering:latest
docker push $REPO/weather-mcp:latest
docker push $REPO/summary-critic:latest
```

`--platform linux/amd64` matters on Apple Silicon Macs: Cloud Run only runs amd64 images.

**3. Deploy the service:**

`deploy/service.yaml` contains the placeholder `PROJECT_ID`. Write a copy with your project ID filled in, so the file in the repository stays unchanged:

```bash
sed "s|PROJECT_ID|<PROJECT_ID>|g" deploy/service.yaml > /tmp/service.yaml
gcloud run services replace /tmp/service.yaml --region europe-north1
```

> **Note:** If you redeploy with an unchanged `service.yaml`, Cloud Run may see no change and not create a new revision, so the newly pushed `:latest` image isn't picked up. To avoid this, tag each build with a unique tag, as Cloud Build does with the build ID: use e.g. `TAG=$(date +%Y%m%d-%H%M%S)` in place of `latest` in step 2, and add `-e "s|:latest|:$TAG|g"` to the `sed` command above.

### 1.6 Public access

By default, Cloud Run requires IAM authentication, and the URL answers **403 Forbidden** to everyone else. To open the chat UI without login, the service grants `allUsers` the Cloud Run Invoker role:

```bash
gcloud run services add-iam-policy-binding agentic-ai-engineering \
  --region europe-north1 \
  --member="allUsers" \
  --role="roles/run.invoker"
```

- **Cloud Build** (section 1.4) runs this command in its last step on every deploy. Running it again changes nothing.
- **Manual deploy** (section 1.5): run it once after the first deploy.

> **Note:** Anyone with the URL can then use the agents, and the Gemini calls are billed to your project. `deploy/service.yaml` caps the service at 2 instances, and the budget alert from the [main README](../README.md#22-set-a-gcp-billing-limit) notifies you as spending grows.

To make the service private again, remove the binding and delete step 4 from `deploy/cloudbuild.yaml`, otherwise the next deploy grants it again:

```bash
gcloud run services remove-iam-policy-binding agentic-ai-engineering \
  --region europe-north1 \
  --member="allUsers" \
  --role="roles/run.invoker"
```

### 1.7 Verify the deployment and open the UI

Get the service URL:

```bash
gcloud run services describe agentic-ai-engineering \
  --region europe-north1 \
  --format="value(status.url)"
```

The chat UI is served by the same FastAPI container at the root path (`/`). No separate frontend deployment is needed. When the page is served over `https://`, the WebSocket switches to `wss://` and connects back to the same Cloud Run host.

**With public access** (section 1.6, the default with Cloud Build), open the URL directly:

```
https://<SERVICE_URL>/
```

**If you made the service private**, use the Cloud Run local proxy to access it:

```bash
gcloud run services proxy agentic-ai-engineering \
  --region europe-north1 \
  --port 8080
```

Then open **http://localhost:8080** in your browser. The proxy adds your IAM token to every request.

### 1.8 Environment variables

**Set in `deploy/service.yaml`:**

| Variable | Value | Description |
|---|---|---|
| `GOOGLE_CLOUD_PROJECT` | `PROJECT_ID` | GCP project ID; the placeholder is replaced at deploy time |
| `GOOGLE_CLOUD_LOCATION` | `europe-west3` | Region for Gemini, RAG Engine, Sessions and Memory Bank |
| `GOOGLE_CLOUD_STORAGE_BUCKET` | `agentic-ai-eng-agentic-ai-engineering-515919` | GCS bucket for artifacts; change it to your bucket |
| `GOOGLE_GENAI_USE_ENTERPRISE` | `TRUE` | Call Gemini through Agent Platform (not the AI Studio API) |
| `MEMORY_BANK_LOCATION` | `europe-west3` | Region for Agent Runtime (sessions + memory) |
| `LOG_LEVEL` | `INFO` | Minimum log level |
| `DEFAULT_AGENT_ID` | `greeting_agent` | Agent used when a new connection starts |
| `DEFAULT_LLM_MODEL` | `gemini-3.5-flash` | Gemini model for agent LLM calls |
| `WEATHER_MCP_URL` | `http://localhost:8001/mcp` | Weather MCP sidecar |
| `WIKIPEDIA_MCP_URL` | `http://localhost:8003/mcp` | Wikipedia MCP sidecar |
| `SUMMARY_CRITIC_URL` | `http://localhost:8002` | Summary critic sidecar (A2A) |
| `SESSION_BACKEND` | `VERTEX` | Persistent sessions in Agent Runtime |
| `RAG_CORPUS` | *(empty)* | RAG corpus resource name; empty means the app reuses the corpus with its display name, or creates one on first use |
| `AGENT_ENGINE_ID` | *(empty)* | Agent Runtime resource ID; empty means the app reuses the runtime named `agentic-ai-engineering-memory`, or creates it if none exists |
| `OTEL_ENABLED` | `true` | Export traces to Cloud Trace |
| `OTEL_TRACES_SAMPLER_RATIO` | `1.0` | Share of requests that are traced |
| `OTEL_METRICS_ENABLED` | `true` | Export ADK metrics to Cloud Monitoring |

**Not set in `deploy/service.yaml`**, so the app's defaults from `app/config.py` apply. To change one, add it to the `env:` list in `deploy/service.yaml`:

| Variable | Default | Description |
|---|---|---|
| `EMBEDDING_MODEL` | `gemini-embedding-2` | Embedding model for Memory Bank |
| `EMBEDDING_LOCATION` | `eu` | Endpoint for the Memory Bank embedding model (EU multi-region) |
| `RAG_EMBEDDING_MODEL` | `text-embedding-005` | Embedding model used when the RAG corpus is created |

### 1.9 Scale the application

Cloud Run scales the number of instances automatically. These settings in `deploy/service.yaml` control it:

| Setting | Value | Meaning |
|---|---|---|
| `autoscaling.knative.dev/minScale` | `0` | Scale to zero when idle: no instance, no cost |
| `autoscaling.knative.dev/maxScale` | `2` | Never more than 2 instances: hard cap on the Cloud Run bill |
| `containerConcurrency` | `80` | Requests (open chat tabs) per instance before Cloud Run starts another one |
| `resources.limits` | 1 + 0.25 + 0.25 + 0.5 vCPU, 1.5 GiB in total | Size of one instance (all four containers) |
| `run.googleapis.com/cpu-throttling` | `true` | Request-based billing: CPU only billed while requests are open |

**Change the scaling permanently:** edit `deploy/service.yaml` and redeploy. Each Cloud Build deploy runs `services replace`, which resets everything to the file.

**Try it out temporarily** (cost: a few cents):

```bash
# Current settings
gcloud run services describe agentic-ai-engineering --region europe-north1 \
  --format="yaml(spec.template.metadata.annotations,spec.template.spec.containerConcurrency)"

# Force scale-out: 1 request per instance, up to 3 instances
gcloud run services update agentic-ai-engineering --region europe-north1 \
  --concurrency=1 --max-instances=3

# Generate load on /health only (no Gemini calls), then watch
# Console → Cloud Run → agentic-ai-engineering → Metrics → "Container instance count"
URL=$(gcloud run services describe agentic-ai-engineering --region europe-north1 --format="value(status.url)")
for i in $(seq 1 200); do curl -s -o /dev/null "$URL/health" & done; wait

# Restore the settings from service.yaml
gcloud run services update agentic-ai-engineering --region europe-north1 \
  --concurrency=80 --max-instances=2
```

> **Do not set `--min-instances` above 0** except for a short demo. A minimum instance runs (and is billed) around the clock, even when nobody uses the app. If you try it, set it back with `--min-instances=0` right away.

### 1.10 Cost control checklist

A budget **only sends alerts. It does not stop spending.** These are the guards in this setup:

| Risk | Guard |
|---|---|
| Idle instances | `minScale: 0` and request-based billing (`cpu-throttling: "true"`) |
| Runaway scale-out | `maxScale: 2` |
| **Open browser tabs** | Each open chat tab holds a WebSocket, and an open request keeps the instance billed. The socket closes after `timeoutSeconds` (300 s), but the UI reconnects. **Close the chat tab when you are done.** |
| Public URL → Gemini calls billed to you | Make the service public only for the demo; remove `allUsers` afterwards (section 1.6), or delete the service (1.11) |
| Image storage | Artifact Registry cleanup policy (section 1.3) |
| Hung builds | `timeout: 1200s` in `deploy/cloudbuild.yaml` |
| Trace volume | `OTEL_TRACES_SAMPLER_RATIO` (set it to `0.1` if traffic grows) |

Check the actual costs in **Console → Billing → Reports**, grouped by service and filtered by project. Charges appear with a delay of several hours.

Optionally lower the Gemini request quota for the project in **Console → IAM & Admin → Quotas**: filter by the Agent Platform API, select the `generate_content` requests-per-minute quota for europe-west3 and edit it to a small value. This caps the request rate, even when the URL is public.

### 1.11 Tear down

Delete everything that costs money when the deployment is no longer needed:

```bash
# Cloud Run service (all revisions and their containers)
gcloud run services delete agentic-ai-engineering --region europe-north1

# Container images (the whole repository)
gcloud artifacts repositories delete agentic-ai-engineering --location europe-west3

# Uploaded build sources (Cloud Build keeps them in this bucket)
gcloud storage rm -r "gs://$(gcloud config get-value project)_cloudbuild/source"
```

The Agent Runtime (Sessions + Memory Bank), the RAG corpus and the Cloud Storage bucket are shared with the local setup, so this does not delete them.

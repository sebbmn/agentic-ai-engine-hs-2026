# Logging & Monitoring on Google Cloud

How the deployed app (Cloud Run service `agentic-ai-engineering`, region `europe-north1`) shows up in Google Cloud's observability services, and how OpenTelemetry is set up in ADK.

## 1. The services at a glance

| Service | What it holds | Where it comes from in this app | Console |
|---|---|---|---|
| **Cloud Logging** | Log entries | Cloud Run request logs (automatic) + the app's stdout (structlog JSON) | Logging → Logs Explorer |
| **Cloud Monitoring** | Metrics, dashboards, alerts | Cloud Run built-in metrics (automatic) + ADK OTel metrics (`OTEL_METRICS_ENABLED`) | Monitoring → Metrics Explorer |
| **Cloud Trace** | Distributed traces (spans) | OTel spans from FastAPI, httpx, ADK and the critic sidecar | Trace → Trace Explorer |
| **Cloud Audit Logs** | Who did what to which resource | Google Cloud itself (every API call on the project) | Logging → Logs Explorer, log name `cloudaudit.googleapis.com/…` |
| **Error Reporting** | Grouped exceptions | Stack traces found in the logs | Error Reporting |

```
             Cloud Run instance (europe-north1)
 ┌──────────────────────────────────────────────────────┐
 │ app ── structlog JSON ──► stdout ─────────────────────┼──► Cloud Logging ◄── request logs (automatic)
 │  │  ── OTel spans (FastAPI, httpx, ADK) ──────────────┼──► Cloud Trace    (telemetry.googleapis.com, OTLP)
 │  │  ── OTel metrics (ADK gen_ai.*) ───────────────────┼──► Cloud Monitoring ◄── Cloud Run metrics (automatic)
 │  └─ A2A + traceparent ─► summary-critic ── spans ─────┼──► Cloud Trace    (same trace)
 └──────────────────────────────────────────────────────┘
 Audit logs: written by Google Cloud for every admin action (deploy, IAM change, …)
```

Logs and traces are linked: every log line written during a request carries `logging.googleapis.com/trace` and `spanId` (`app/config.py`, `_inject_otel_trace_context`), so Logs Explorer shows a **View trace** link and Trace Explorer shows the logs of a span.

## 2. Cloud Logging

Open **Logging → Logs Explorer** and paste a query.

App logs (structlog JSON, `severity` set from the log level):
```
resource.type="cloud_run_revision"
resource.labels.service_name="agentic-ai-engineering"
log_name:"run.googleapis.com%2Fstdout"
```

Only one container: add `labels.container_name="summary-critic"` (or `app`, `weather-mcp`).

Warnings and errors only: add `severity>=WARNING`.

HTTP request logs (status, latency, URL; written by Cloud Run, not by the app):
```
resource.type="cloud_run_revision"
log_name:"run.googleapis.com%2Frequests"
```

A specific structlog event, e.g. telemetry startup: `jsonPayload.event="telemetry.enabled"`.

Same from the CLI:
```bash
gcloud logging read 'resource.type="cloud_run_revision" AND jsonPayload.event="telemetry.enabled"' \
  --limit 5 --freshness 1d --format=json
```

Things worth looking at:
- **Log fields**: open an entry, look at `jsonPayload` (structlog fields), `severity`, `trace`, `labels.container_name`, `resource.labels.revision_name`.
- **Log Analytics** (Logging → Log Analytics): SQL over logs, e.g. count requests per status code.
- **Log-based metrics** and **log sinks** (to BigQuery / Cloud Storage): exist, not used here.

## 3. Cloud Monitoring

**Built-in Cloud Run metrics** (free, no setup), in Metrics Explorer → resource *Cloud Run Revision*:

| Metric | Shows |
|---|---|
| `run.googleapis.com/request_count` | Requests, by response code |
| `run.googleapis.com/request_latencies` | Latency distribution |
| `run.googleapis.com/container/instance_count` | Instances (active / idle): watch autoscaling here |
| `run.googleapis.com/container/billable_instance_time` | Billed instance time: the main Cloud Run cost driver |
| `run.googleapis.com/container/cpu/utilizations`, `…/memory/utilizations` | Per container (app / sidecars) |

The service page (Cloud Run → agentic-ai-engineering → **Metrics**) shows most of these without any query.

**ADK metrics** (OTel, exported when `OTEL_METRICS_ENABLED=true`): in Metrics Explorer, search for `gen_ai`. Useful ones:

| Metric | Shows |
|---|---|
| `gen_ai.invoke_agent.duration` | How long each agent run takes |
| `gen_ai.execute_tool.duration` | Tool latency (weather MCP, load_web_page, …) |
| `gen_ai.client.operation.duration` | Gemini call latency |
| `gen_ai.client.token.usage` | Input/output tokens: the Gemini cost driver |

Metrics are exported every 60 s and only while the instance has CPU (request-based billing), so they show up with a delay.

**Alerting** (Monitoring → Alerting): e.g. alert when `request_count` with code 5xx > 0, or when `instance_count` reaches the max. Notification channels: email.

## 4. Cloud Trace

**Trace → Trace Explorer**, filter by span name or service:

| Span | From |
|---|---|
| `GET /` , `/ws/…` | FastAPI (one span per HTTP request / WebSocket connection) |
| `invoke_agent <agent>` | ADK: one agent run |
| `call_llm`, `generate_content <model>` | ADK: one Gemini call (attributes: `gen_ai.usage.input_tokens`, `…output_tokens`) |
| `execute_tool <tool>` | ADK: one tool call, incl. MCP tools |
| `POST` (httpx) | Outgoing HTTP: MCP server, A2A critic, Google APIs |
| `summary-critic` service spans | The critic sidecar, inside the same trace |

Try it: chat with the **Summarizer**, then open the newest trace. The waterfall shows the summarizer's Gemini call, the A2A call to the critic and the critic's own `invoke_agent` / `generate_content` spans below it.

> **Privacy:** ADK puts prompt and response text into span attributes by default, so chat content is stored in Cloud Trace. Set `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=false` to keep it out.

## 5. Cloud Audit Logs

| Type | Content | Enabled | Cost |
|---|---|---|---|
| **Admin Activity** | Config changes: deploys, IAM changes, API enablement | Always, cannot be disabled | Free |
| **System Event** | Changes made by Google (e.g. instance lifecycle) | Always | Free |
| **Policy Denied** | Requests blocked by a security policy | Always | Logging pricing |
| **Data Access** | Reads/writes of user data (e.g. every Gemini call, every GCS read) | **Off** by default | Logging pricing, can be high volume: leave off |

Admin Activity queries for this project:

Who made the service public (the `allUsers` binding):
```
logName:"cloudaudit.googleapis.com%2Factivity"
protoPayload.serviceName="run.googleapis.com"
protoPayload.methodName:"SetIamPolicy"
```

All deploys of the service:
```
logName:"cloudaudit.googleapis.com%2Factivity"
protoPayload.serviceName="run.googleapis.com"
protoPayload.methodName:"ReplaceService"
```

Project IAM changes (`scripts/setup_iam.sh`) and enabled APIs:
```
logName:"cloudaudit.googleapis.com%2Factivity"
protoPayload.methodName=("SetIamPolicy" OR "google.api.serviceusage.v1.ServiceUsage.EnableService")
```

In each entry: `protoPayload.authenticationInfo.principalEmail` (who), `methodName` (what), `resourceName` (on what), `serviceData`/`request` (details, e.g. the IAM binding delta).

## 6. OpenTelemetry in ADK: how it is set up

ADK is instrumented with OTel out of the box: it creates spans (and records metrics) through the *global* OTel providers, following the GenAI semantic conventions. Nothing is exported until an application installs providers with exporters. This app does that in `app/telemetry.py`:

1. `get_gcp_exporters(enable_cloud_tracing=True, enable_cloud_metrics=…)` (from `google.adk.telemetry.google_cloud`) returns OTLP exporters for `telemetry.googleapis.com`, authenticated with Application Default Credentials (on Cloud Run: the runtime service account).
2. A `TracerProvider` (with a ratio sampler) and, if enabled, a `MeterProvider` are set as global providers, so ADK's spans and metrics flow into them.
3. FastAPI, httpx and requests are instrumented. httpx adds the W3C `traceparent` header to outgoing calls, which is how the critic sidecar (`a2a_agents/summary_critic/server.py`, ASGI middleware) joins the trace.
4. On shutdown, `shutdown_telemetry()` flushes buffered data before Cloud Run stops the instance.

Settings (env vars):

| Variable | Default | Effect |
|---|---|---|
| `OTEL_ENABLED` | on (Cloud Run), off (local) | Trace export on/off |
| `OTEL_TRACES_SAMPLER_RATIO` | `1.0` | Share of traces kept (`0.1` = 10 %) |
| `OTEL_METRICS_ENABLED` | `false` (`true` in `deploy/service.yaml`) | ADK metrics to Cloud Monitoring |
| `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS` | `true` | Prompts/responses in span attributes |

Locally: `export OTEL_ENABLED=true` (and optionally `OTEL_METRICS_ENABLED=true`), with `gcloud auth application-default login`. Local traces appear in the same Trace Explorer, service name `agentic-ai-engineering`.

Required IAM on the runtime service account: `roles/cloudtrace.agent` (traces) and `roles/monitoring.metricWriter` (metrics); see `deploy/README.md` §1.3.

## 7. Cost overview

| Service | Free per month | Notes for this app |
|---|---|---|
| Cloud Logging | 50 GiB ingestion per project | Far below. Data Access audit logs would add volume: keep them off |
| Cloud Monitoring | Google Cloud metrics (Cloud Run) free | ADK metrics are custom metrics, billed above the free allotment; small volume here. `OTEL_METRICS_ENABLED=false` stops them |
| Cloud Trace | 2.5 million spans ingested | One chat turn is tens of spans, so far below. Lower `OTEL_TRACES_SAMPLER_RATIO` if traffic grows |
| Audit Logs | Admin Activity, System Event free | Data Access off |

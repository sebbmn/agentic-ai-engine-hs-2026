"""Summary critic – an external agent that reviews summaries, served via A2A.

The agent is a plain ADK LlmAgent; `to_a2a()` wraps it in an A2A server
(Starlette app) that exposes:
  - GET  /.well-known/agent-card.json   → agent card (name, skills, URL)
  - POST /                              → JSON-RPC endpoint (message/send, ...)

Run locally (from the repo root):
    uvicorn server:app --app-dir a2a_agents/summary_critic --port 8002

Gemini access uses the usual env vars (GOOGLE_GENAI_USE_ENTERPRISE,
GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION + Application Default Credentials).
"""

import os

from google.adk.a2a.utils.agent_to_a2a import to_a2a
from google.adk.agents import LlmAgent

CRITIC_INSTRUCTION = """\
You are a strict but constructive reviewer of summaries.

The conversation contains a user's request, the source material (pasted text, a file, or
content from the web) if available, and a summary written by another agent.
Review the LAST summary in the conversation.

Score it from 1 (poor) to 5 (excellent) on:
- Faithfulness: no invented facts, opinions or numbers that are not in the source.
- Coverage: the most important points of the source are included.
- Conciseness: no filler, no repetition.
- Format: starts with a one-sentence TL;DR followed by 3-7 bullet points.

If the source is not available to you, say so and score Faithfulness and Coverage as "n/a".

Answer in Markdown, in the same language as the summary:
1. A table: Criterion | Score | Comment (one line each).
2. "Issues:" – up to 3 concrete problems (quote the problematic part), or "None".
3. A final line in bold: "**Verdict: Approved**" or "**Verdict: Needs revision**".
Keep the review short.
"""

critic_agent = LlmAgent(
    name="summary_critic",
    model=os.getenv("CRITIC_MODEL", "gemini-3.5-flash"),
    description=(
        "Reviews a summary for faithfulness, coverage, conciseness and format, "
        "and returns scores, issues and a verdict."
    ),
    instruction=CRITIC_INSTRUCTION,
)

# The agent card advertises where clients can reach this agent. Inside Docker
# or on a server this must be the *public* address, not the bind address.
a2a_app = to_a2a(
    critic_agent,
    host=os.getenv("A2A_PUBLIC_HOST", "localhost"),
    port=int(os.getenv("A2A_PUBLIC_PORT", "8002")),
    protocol=os.getenv("A2A_PUBLIC_PROTOCOL", "http"),
)


def _with_tracing(asgi_app):
    """Export this agent's spans to Cloud Trace when OTEL_ENABLED=true.

    The ASGI middleware reads the W3C `traceparent` header that the main app
    sends with each A2A call, so the critic's spans (invoke_agent,
    generate_content, ...) appear inside the caller's trace. The sampling
    decision is inherited from the caller (ParentBased sampler, the default).
    """
    if os.getenv("OTEL_ENABLED", "false").strip().lower() not in {"1", "true", "yes", "on"}:
        return asgi_app
    try:
        import atexit

        import google.auth
        from google.adk.telemetry.google_cloud import get_gcp_exporters
        from opentelemetry import trace
        from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware
        from opentelemetry.sdk.resources import SERVICE_NAME, Resource
        from opentelemetry.sdk.trace import TracerProvider

        credentials, default_project = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        project = os.getenv("GOOGLE_CLOUD_PROJECT", default_project)
        hooks = get_gcp_exporters(enable_cloud_tracing=True, google_auth=(credentials, project))
        if not hooks.span_processors:
            return asgi_app
        provider = TracerProvider(
            resource=Resource.create(
                {SERVICE_NAME: os.getenv("OTEL_SERVICE_NAME", "summary-critic"),
                 "gcp.project_id": project}
            )
        )
        for processor in hooks.span_processors:
            provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)
        atexit.register(provider.shutdown)  # flush buffered spans on exit
        return OpenTelemetryMiddleware(asgi_app)
    except Exception as exc:  # telemetry must never stop the agent
        print(f"telemetry disabled: {exc}", flush=True)
        return asgi_app


app = _with_tracing(a2a_app)

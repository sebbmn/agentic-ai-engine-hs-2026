"""OpenTelemetry setup — exports traces to Cloud Trace and (optionally) ADK
metrics to Cloud Monitoring, both via OTLP.

ADK already emits OTel spans following the GenAI semantic conventions
(``invoke_agent``, ``generate_content``, ``execute_tool``, ...) through the
global tracer provider, so installing a provider here is enough to capture the
full agent execution flow alongside FastAPI / httpx / requests HTTP spans.

Spans are exported with ADK's ``get_gcp_exporters`` helper, which sends them
over OTLP to ``telemetry.googleapis.com`` (the replacement for the deprecated
``CloudTraceSpanExporter``). This needs the Telemetry API enabled and
``roles/cloudtrace.agent`` (or ``roles/telemetry.tracesWriter``) on the
runtime service account.

Metrics: ADK also records OTel metrics (``gen_ai.invoke_agent.duration``,
``gen_ai.execute_tool.duration``, ``gen_ai.client.token.usage``, ...). With
``OTEL_METRICS_ENABLED=true`` they are exported to Cloud Monitoring (the same
``telemetry.googleapis.com`` endpoint; needs ``roles/monitoring.metricWriter``
on the runtime service account). Off by default: these are custom metrics,
which Cloud Monitoring bills above its free allotment.

Behaviour:
- On Cloud Run (``K_SERVICE`` set) — enabled by default, exports to Cloud Trace.
- Locally — disabled unless ``OTEL_ENABLED=true``.
- Force-disable anywhere with ``OTEL_ENABLED=false``.
- The ``/health`` probe endpoint is not traced (probe noise).
- ``shutdown_telemetry()`` flushes buffered spans/metrics on shutdown, so the
  last requests before Cloud Run stops an instance are not lost.
"""

from __future__ import annotations

import os

import structlog
from fastapi import FastAPI

from app.config import GOOGLE_CLOUD_PROJECT, IS_CLOUD_RUN

logger = structlog.get_logger(__name__)

_initialised = False
_providers: list = []  # tracer / meter providers to flush on shutdown

_TRUE = {"1", "true", "yes", "on"}


def _enabled() -> bool:
    override = os.getenv("OTEL_ENABLED")
    if override is not None:
        return override.strip().lower() in _TRUE
    return IS_CLOUD_RUN


def _metrics_enabled() -> bool:
    return os.getenv("OTEL_METRICS_ENABLED", "false").strip().lower() in _TRUE


def configure_telemetry(app: FastAPI) -> None:
    """Install the Cloud Trace (OTLP) exporter and instrument the FastAPI app.

    Safe to call multiple times — only the first call has effect.
    """
    global _initialised
    if _initialised:
        return

    if not _enabled():
        logger.info("telemetry.disabled", reason="OTEL_ENABLED not set and not on Cloud Run")
        return

    try:
        import google.auth
        from google.adk.telemetry.google_cloud import get_gcp_exporters
        from opentelemetry import metrics, trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        from opentelemetry.instrumentation.requests import RequestsInstrumentor
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.resources import SERVICE_NAME, Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
    except ImportError as exc:
        logger.warning("telemetry.import_failed", error=str(exc))
        return

    service_name = os.getenv("K_SERVICE", "agentic-ai-engineering")
    sample_ratio = float(os.getenv("OTEL_TRACES_SAMPLER_RATIO", "1.0"))
    metrics_enabled = _metrics_enabled()

    try:
        credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        hooks = get_gcp_exporters(
            enable_cloud_tracing=True,
            enable_cloud_metrics=metrics_enabled,
            google_auth=(credentials, GOOGLE_CLOUD_PROJECT),
        )
    except Exception as exc:  # no ADC credentials, etc.
        logger.warning("telemetry.exporter_failed", error=str(exc))
        return

    if not hooks.span_processors:
        logger.warning("telemetry.no_exporter", reason="OTLP exporter unavailable")
        return

    resource = Resource.create(
        {SERVICE_NAME: service_name, "gcp.project_id": GOOGLE_CLOUD_PROJECT}
    )
    provider = TracerProvider(
        resource=resource,
        sampler=ParentBased(TraceIdRatioBased(sample_ratio)),
    )
    for processor in hooks.span_processors:
        provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)
    _providers.append(provider)

    # ADK gets its meter from the global provider (a proxy until one is set),
    # so setting it here also activates the metrics ADK records.
    if metrics_enabled and hooks.metric_readers:
        meter_provider = MeterProvider(resource=resource, metric_readers=hooks.metric_readers)
        metrics.set_meter_provider(meter_provider)
        _providers.append(meter_provider)
    elif metrics_enabled:
        logger.warning("telemetry.no_metric_exporter", reason="OTLP metric exporter unavailable")

    FastAPIInstrumentor.instrument_app(app, excluded_urls="health")
    HTTPXClientInstrumentor().instrument()
    RequestsInstrumentor().instrument()

    _initialised = True
    logger.info(
        "telemetry.enabled",
        exporter="otlp:telemetry.googleapis.com",
        project=GOOGLE_CLOUD_PROJECT,
        service=service_name,
        sample_ratio=sample_ratio,
        metrics=bool(len(_providers) > 1),
    )


def shutdown_telemetry() -> None:
    """Flush and stop the OTel providers (call once on application shutdown)."""
    while _providers:
        provider = _providers.pop()
        try:
            provider.shutdown()
        except Exception as exc:  # never block shutdown on telemetry
            logger.warning("telemetry.shutdown_failed", error=str(exc))

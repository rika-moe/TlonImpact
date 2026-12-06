import os
from pathlib import Path

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.sampling import ALWAYS_ON, Sampler, TraceIdRatioBased

from tlon_foundation.logger import get_logger
from tlon_foundation.tracing.jsonl_exporter import JsonlSpanExporter

logger = get_logger(__name__)

SAMPLE_RATIO_ENV = "TLON_TRACE_SAMPLE_RATIO"

_initialized = False


def init_tracing(trace_store_dir: Path, otlp_endpoint: str | None = None) -> TracerProvider:
    global _initialized
    provider = trace.get_tracer_provider()
    if _initialized:
        logger.debug("tracing_already_initialized")
        return provider  # type: ignore[return-value]

    sampler: Sampler = ALWAYS_ON
    ratio_env = os.environ.get(SAMPLE_RATIO_ENV)
    if ratio_env is not None:
        try:
            sampler = TraceIdRatioBased(float(ratio_env))
        except ValueError:
            logger.warning("invalid_sample_ratio", env_var=SAMPLE_RATIO_ENV, value=ratio_env)

    provider = TracerProvider(sampler=sampler)
    provider.add_span_processor(SimpleSpanProcessor(JsonlSpanExporter(trace_store_dir)))

    if otlp_endpoint:
        _try_add_otlp_exporter(provider, otlp_endpoint)

    trace.set_tracer_provider(provider)
    _initialized = True
    logger.info("tracing_initialized", trace_store_dir=str(trace_store_dir))
    return provider


def _try_add_otlp_exporter(provider: TracerProvider, endpoint: str) -> None:
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    except ImportError:
        logger.warning(
            "otlp_exporter_unavailable",
            endpoint=endpoint,
            install_hint="uv sync --extra otlp",
        )
        return

    traces_url = f"{endpoint.rstrip('/')}/v1/traces"
    provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint=traces_url)))
    logger.info("otlp_exporter_enabled", endpoint=traces_url)


def shutdown_tracing() -> None:
    global _initialized
    if not _initialized:
        return
    provider = trace.get_tracer_provider()
    if hasattr(provider, "shutdown"):
        provider.shutdown()
    _initialized = False
    logger.info("tracing_shutdown")

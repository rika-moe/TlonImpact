import random
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from opentelemetry import context, trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

from tlon_foundation.logger import get_logger
from tlon_foundation.tracing.jsonl_exporter import SOURCE_ATTRIBUTE, format_span_id, format_trace_id

logger = get_logger(__name__)

TRACER_NAME = "tlon"


@dataclass
class SpanCtx:

    trace_id: str | None
    span_id: str | None
    parent_span_id: str | None = None


def _get_tracer() -> trace.Tracer:
    return trace.get_tracer(TRACER_NAME)


def _ctx_from_span(span: trace.Span) -> SpanCtx:
    sc = span.get_span_context()
    parent = getattr(span, "parent", None)
    return SpanCtx(
        trace_id=format_trace_id(sc.trace_id) if sc.trace_id else None,
        span_id=format_span_id(sc.span_id) if sc.span_id else None,
        parent_span_id=format_span_id(parent.span_id) if parent and parent.span_id else None,
    )


@contextmanager
def start_span(
    name: str,
    source: str,
    attributes: dict[str, Any] | None = None,
) -> Generator[SpanCtx, None, None]:
    attrs: dict[str, Any] = {SOURCE_ATTRIBUTE: source}
    if attributes:
        attrs.update(attributes)

    with _get_tracer().start_as_current_span(name, attributes=attrs) as span:
        yield _ctx_from_span(span)


@contextmanager
def continue_trace(
    trace_id: str, parent_span_id: str | None = None
) -> Generator[SpanCtx, None, None]:
    try:
        remote_trace_id = int(trace_id, 16)
        remote_span_id = int(parent_span_id, 16) if parent_span_id else 0
        if remote_trace_id <= 0:
            raise ValueError("trace_id must be positive")
    except ValueError:
        logger.warning("invalid_trace_carrier", trace_id=trace_id)
        yield SpanCtx(trace_id=None, span_id=None)
        return

    if remote_span_id == 0:
        remote_span_id = random.getrandbits(64)

    span_context = SpanContext(
        trace_id=remote_trace_id,
        span_id=remote_span_id,
        is_remote=True,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
    )
    otel_ctx = trace.set_span_in_context(NonRecordingSpan(span_context))
    token = context.attach(otel_ctx)
    try:
        yield SpanCtx(
            trace_id=trace_id,
            span_id=parent_span_id,
            parent_span_id=None,
        )
    finally:
        context.detach(token)


def get_current_trace() -> SpanCtx | None:
    sc = trace.get_current_span().get_span_context()
    if not sc.trace_id or not sc.span_id:
        return None
    return SpanCtx(
        trace_id=format_trace_id(sc.trace_id),
        span_id=format_span_id(sc.span_id),
    )

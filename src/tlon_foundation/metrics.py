from collections.abc import Callable, Iterable
from typing import Any

from opentelemetry import metrics
from opentelemetry.metrics import CallbackOptions, Observation
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    Gauge,
    Histogram,
    InMemoryMetricReader,
    Sum,
)

from tlon_foundation.component import Component
from tlon_foundation.device import Device
from tlon_foundation.events.event import Event, EventType
from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.logger import get_logger

logger = get_logger(__name__)

_HUMAN_ID_PREFIX = "human:"

_initialized = False
_reader: InMemoryMetricReader | None = None

ContainerStatsProvider = Callable[[], dict[str, dict[str, float]]]


def init_metrics() -> MeterProvider:
    global _initialized, _reader
    if _initialized:
        logger.debug("metrics_already_initialized")
        return metrics.get_meter_provider()  # type: ignore[return-value]

    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    metrics.set_meter_provider(provider)
    _reader = reader
    _initialized = True
    logger.info("metrics_initialized")
    return provider


def get_metric_reader() -> InMemoryMetricReader | None:
    return _reader


def shutdown_metrics() -> None:
    global _initialized, _reader
    if not _initialized:
        return
    provider = metrics.get_meter_provider()
    if hasattr(provider, "shutdown"):
        provider.shutdown()
    _reader = None
    _initialized = False
    logger.info("metrics_shutdown")


def _payload_value(payload: Any, key: str) -> Any:
    if isinstance(payload, dict):
        return payload.get(key)
    return getattr(payload, key, None)


class MetricsService(Component, Device):

    def __init__(
        self,
        event_bus: EventBus,
        reader: InMemoryMetricReader | None = None,
        container_stats: ContainerStatsProvider | None = None,
    ):
        Component.__init__(self, name="MetricsService")
        Device.__init__(self, event_bus=event_bus, name="MetricsService")
        self._reader = reader if reader is not None else get_metric_reader()
        self._container_stats = container_stats

        meter = metrics.get_meter("tlon")
        self._mail_sent = meter.create_counter(
            "tlon.mail.sent",
            description="Cumulative accepted mails, one per mail; agent label is the sender storage key",
        )
        self._mail_delivered = meter.create_counter(
            "tlon.mail.delivered",
            description="Cumulative recipient inbox/gateway successes; not reads, replies or agent execution",
        )
        self._agent_started = meter.create_counter(
            "tlon.agent.started",
            description="Cumulative agent start events; not distinct or currently active members",
        )
        self._agent_woken = meter.create_counter(
            "tlon.agent.woken", description="Agent wakes from sleep"
        )
        self._agent_sleeping = meter.create_counter(
            "tlon.agent.sleeping", description="Agent idle-sleeps"
        )
        self._agent_stopped = meter.create_counter("tlon.agent.stopped", description="Agent stops")
        self._agent_retired = meter.create_counter(
            "tlon.agent.retired", description="Retirement ceremonies held"
        )
        self._llm_calls = meter.create_counter("tlon.llm.calls", description="Completed LLM calls")
        self._llm_duration = meter.create_histogram(
            "tlon.llm.duration_ms",
            description="LLM call duration",
            unit="ms",
        )
        self._llm_prompt_tokens = meter.create_counter(
            "tlon.llm.prompt_tokens",
            description="Prompt (input) tokens consumed by LLM calls",
        )
        self._llm_completion_tokens = meter.create_counter(
            "tlon.llm.completion_tokens",
            description="Completion (output) tokens produced by LLM calls",
        )
        self._llm_cached_tokens = meter.create_counter(
            "tlon.llm.cached_tokens",
            description="Prompt tokens served from provider caches, normalized "
            "across vendors (OpenAI cached_tokens, DeepSeek/Moonshot "
            "prompt_cache_hit_tokens, Anthropic cache_read_input_tokens)",
        )
        self._llm_cache_write_tokens = meter.create_counter(
            "tlon.llm.cache_write_tokens",
            description="Prompt tokens written to provider caches "
            "(Anthropic cache_creation_input_tokens; zero elsewhere)",
        )
        self._tool_executions = meter.create_counter(
            "tlon.tool.executions", description="Tool executions finished"
        )
        self._tool_errors = meter.create_counter(
            "tlon.tool.errors", description="Tool executions failed"
        )
        self._agent_noisy = meter.create_counter(
            "tlon.agent.noisy", description="AGENT_NOISY public-health facts"
        )
        self._mail_orphan_scans = meter.create_counter(
            "tlon.mail.orphan_scans", description="Orphan-mail scans completed"
        )
        self._mail_endorsements = meter.create_counter(
            "tlon.mail.endorsements", description="Mail endorsements delivered"
        )

        if container_stats is not None:
            meter.create_observable_gauge(
                "tlon.container.memory_bytes",
                callbacks=[self._observe_container_memory],
                description="Actual memory usage of agent containers",
                unit="By",
            )
            meter.create_observable_gauge(
                "tlon.container.cpu_percent",
                callbacks=[self._observe_container_cpu],
                description="CPU usage of agent containers (docker stats formula)",
                unit="%",
            )
            meter.create_observable_gauge(
                "tlon.society.container_memory_bytes",
                callbacks=[self._observe_society_container_memory],
                description="Total memory usage of all agent containers (society ledger)",
                unit="By",
            )
            meter.create_observable_gauge(
                "tlon.society.containers",
                callbacks=[self._observe_society_containers],
                description="Latest sampled running container count; not member count or cumulative starts",
            )

        logger.info("metrics_service_constructed")

    async def initialize(self) -> None:
        self.subscribe(EventType.MAIL_NEW, self._on_mail_new)
        self.subscribe(EventType.MAIL_DELIVERED, self._on_mail_delivered)
        self.subscribe(EventType.AGENT_STARTED, self._on_agent_started)
        self.subscribe(EventType.AGENT_WOKEN, self._on_agent_woken)
        self.subscribe(EventType.AGENT_SLEEPING, self._on_agent_sleeping)
        self.subscribe(EventType.AGENT_STOPPED, self._on_agent_stopped)
        self.subscribe(EventType.AGENT_RETIRED, self._on_agent_retired)
        self.subscribe(EventType.AGENT_LLM_RESPONSE, self._on_llm_response)
        self.subscribe(EventType.TOOL_EXECUTE_END, self._on_tool_execute_end)
        self.subscribe(EventType.TOOL_ERROR, self._on_tool_error)
        self.subscribe(EventType.AGENT_NOISY, self._on_agent_noisy)
        self.subscribe(EventType.MAIL_ORPHAN_SCAN, self._on_mail_orphan_scan)
        self.subscribe(EventType.MAIL_ENDORSED, self._on_mail_endorsed)
        self._initialized = True
        logger.info("metrics_service_initialized")

    async def shutdown(self) -> None:
        self.unsubscribe_all()
        self._initialized = False
        logger.info("metrics_service_shutdown")


    def _on_mail_new(self, event: Event) -> None:
        try:
            self._mail_sent.add(1, {"agent": event.source})
        except Exception as e:
            logger.warning("metrics_event_failed", event_type=event.type.value, error=str(e))

    def _on_mail_delivered(self, event: Event) -> None:
        try:
            recipient = str(_payload_value(event.payload, "recipient") or "")
            kind = "human" if recipient.startswith(_HUMAN_ID_PREFIX) else "agent"
            self._mail_delivered.add(1, {"kind": kind})
        except Exception as e:
            logger.warning("metrics_event_failed", event_type=event.type.value, error=str(e))

    def _on_agent_started(self, event: Event) -> None:
        self._count_agent_event(self._agent_started, event)

    def _on_agent_woken(self, event: Event) -> None:
        self._count_agent_event(self._agent_woken, event)

    def _on_agent_sleeping(self, event: Event) -> None:
        self._count_agent_event(self._agent_sleeping, event)

    def _on_agent_stopped(self, event: Event) -> None:
        self._count_agent_event(self._agent_stopped, event)

    def _on_agent_retired(self, event: Event) -> None:
        self._count_agent_event(self._agent_retired, event)

    def _count_agent_event(self, counter: Any, event: Event) -> None:
        try:
            agent_id = str(_payload_value(event.payload, "agent_id") or "unknown")
            counter.add(1, {"agent_id": agent_id})
        except Exception as e:
            logger.warning("metrics_event_failed", event_type=event.type.value, error=str(e))

    def _on_llm_response(self, event: Event) -> None:
        try:
            agent_id = str(_payload_value(event.payload, "agent_id") or "unknown")
            attributes = {"agent_id": agent_id}
            self._llm_calls.add(1, attributes)
            duration_ms = _payload_value(event.payload, "duration_ms")
            if isinstance(duration_ms, (int, float)):
                self._llm_duration.record(float(duration_ms), attributes)
            model = str(_payload_value(event.payload, "model") or "unknown")
            token_attributes = {"agent_id": agent_id, "model": model}
            for counter, key in (
                (self._llm_prompt_tokens, "prompt_tokens"),
                (self._llm_completion_tokens, "completion_tokens"),
                (self._llm_cached_tokens, "cached_tokens"),
                (self._llm_cache_write_tokens, "cache_write_tokens"),
            ):
                value = _payload_value(event.payload, key)
                if isinstance(value, (int, float)) and value > 0:
                    counter.add(int(value), token_attributes)
        except Exception as e:
            logger.warning("metrics_event_failed", event_type=event.type.value, error=str(e))

    def _on_tool_execute_end(self, event: Event) -> None:
        try:
            tool_name = str(_payload_value(event.payload, "tool_name") or "unknown")
            self._tool_executions.add(1, {"tool_name": tool_name})
        except Exception as e:
            logger.warning("metrics_event_failed", event_type=event.type.value, error=str(e))

    def _on_tool_error(self, event: Event) -> None:
        try:
            tool_name = str(_payload_value(event.payload, "tool_name") or "unknown")
            self._tool_errors.add(1, {"tool_name": tool_name})
        except Exception as e:
            logger.warning("metrics_event_failed", event_type=event.type.value, error=str(e))

    def _on_agent_noisy(self, event: Event) -> None:
        self._count_agent_event(self._agent_noisy, event)

    def _on_mail_orphan_scan(self, event: Event) -> None:
        try:
            self._mail_orphan_scans.add(1, {})
        except Exception as e:
            logger.warning("metrics_event_failed", event_type=event.type.value, error=str(e))

    def _on_mail_endorsed(self, event: Event) -> None:
        try:
            endorser = str(_payload_value(event.payload, "endorser") or "unknown")
            self._mail_endorsements.add(1, {"endorser": endorser})
        except Exception as e:
            logger.warning("metrics_event_failed", event_type=event.type.value, error=str(e))


    def _observe_container_memory(self, options: CallbackOptions) -> Iterable[Observation]:
        assert self._container_stats is not None
        return [
            Observation(stats["memory_bytes"], {"agent_id": agent_id})
            for agent_id, stats in self._container_stats().items()
        ]

    def _observe_container_cpu(self, options: CallbackOptions) -> Iterable[Observation]:
        assert self._container_stats is not None
        return [
            Observation(stats["cpu_percent"], {"agent_id": agent_id})
            for agent_id, stats in self._container_stats().items()
        ]

    def _observe_society_container_memory(self, options: CallbackOptions) -> Iterable[Observation]:
        assert self._container_stats is not None
        total = sum(s["memory_bytes"] for s in self._container_stats().values())
        return [Observation(total)]

    def _observe_society_containers(self, options: CallbackOptions) -> Iterable[Observation]:
        assert self._container_stats is not None
        return [Observation(len(self._container_stats()))]


    def snapshot(self) -> dict[str, Any]:
        if self._reader is None:
            return {"metrics": {}}

        result: dict[str, Any] = {}
        data = self._reader.get_metrics_data()
        if data is None:
            return {"metrics": result}
        for resource_metrics in data.resource_metrics:
            for scope_metrics in resource_metrics.scope_metrics:
                for metric in scope_metrics.metrics:
                    result[metric.name] = self._metric_entry(metric)
        return {"metrics": result}

    def _metric_entry(self, metric: Any) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "description": metric.description or "",
            "unit": metric.unit or "",
        }
        data = metric.data
        if isinstance(data, Sum):
            entry["type"] = "counter"
            entry["points"] = [
                {"attributes": dict(p.attributes or {}), "value": p.value} for p in data.data_points
            ]
        elif isinstance(data, Histogram):
            entry["type"] = "histogram"
            entry["points"] = [
                {
                    "attributes": dict(p.attributes or {}),
                    "count": p.count,
                    "sum": p.sum,
                    "min": getattr(p, "min", None),
                    "max": getattr(p, "max", None),
                }
                for p in data.data_points
            ]
        elif isinstance(data, Gauge):
            entry["type"] = "gauge"
            entry["points"] = [
                {"attributes": dict(p.attributes or {}), "value": p.value} for p in data.data_points
            ]
        else:
            entry["type"] = "unknown"
            entry["points"] = []
        return entry

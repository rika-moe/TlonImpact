import pytest

from tlon_foundation.events.event import Event, EventType
from tlon_foundation.events.event_bus import EventBus
from tlon_server.application.events import EventsFacade
from tlon_server.core.notification_service import NotificationService
from tlon_server.core.session_manager import ClientSession, SessionManager


def make_session(
    mode: str = "chat",
    filters: dict | None = None,
    client_type: str = "tui",
    metadata: dict | None = None,
) -> ClientSession:
    return ClientSession(
        id=f"{client_type}-0001",
        client_type=client_type,
        connected_at="2026-01-01T00:00:00",
        mode=mode,
        filters=filters or {},
        metadata=metadata or {},
    )


def make_event(
    event_type: EventType,
    source: str = "dev-001",
    trace_id: str | None = None,
    payload: dict | None = None,
) -> Event:
    return Event(
        type=event_type,
        payload=payload if payload is not None else {},
        source=source,
        trace_id=trace_id,
    )


class TestShouldSendToSession:

    @pytest.fixture
    def service(self):
        return NotificationService(
            events=EventsFacade(event_bus=EventBus()),
            session_manager=SessionManager(),
        )


    def test_chat_mode_allows_chat_event_set(self, service):
        session = make_session(mode="chat", metadata={"username": "alice"})

        assert service._should_send_to_session(session, make_event(EventType.MAIL_NEW))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_RESPONSE))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_STARTED))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_STOPPED))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_RETIRED))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_ERROR))
        assert service._should_send_to_session(session, make_event(EventType.SYSTEM_STARTUP))

    def test_chat_mode_rejects_other_events(self, service):
        session = make_session(mode="chat")

        assert not service._should_send_to_session(session, make_event(EventType.AGENT_IDLE))
        assert not service._should_send_to_session(session, make_event(EventType.AGENT_JOIN))
        assert not service._should_send_to_session(session, make_event(EventType.TOOL_EXECUTE_START))
        assert not service._should_send_to_session(session, make_event(EventType.CONFIG_UPDATED))

    def test_agent_mode_allows_only_agent_events(self, service):
        session = make_session(mode="agent")

        assert service._should_send_to_session(session, make_event(EventType.AGENT_IDLE))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_LLM_REQUEST))

        assert not service._should_send_to_session(session, make_event(EventType.MAIL_NEW))
        assert not service._should_send_to_session(session, make_event(EventType.TOOL_EXECUTE_START))
        assert not service._should_send_to_session(session, make_event(EventType.SYSTEM_STARTUP))

    def test_event_mode_allows_everything(self, service):
        session = make_session(mode="event")

        for event_type in EventType:
            assert service._should_send_to_session(session, make_event(event_type))


    def test_chat_mode_mail_delivered_never_pushed(self, service):
        session = make_session(mode="chat", metadata={"username": "alice"})

        assert not service._should_send_to_session(
            session,
            make_event(EventType.MAIL_DELIVERED, payload={"recipient": "human:alice"}),
        )
        assert not service._should_send_to_session(
            session,
            make_event(EventType.MAIL_DELIVERED, payload={"recipient": "human:other"}),
        )
        assert not service._should_send_to_session(
            session,
            make_event(EventType.MAIL_DELIVERED, payload={"recipient": "gu-yanxi"}),
        )

    def test_event_mode_mail_delivered_not_filtered(self, service):
        session = make_session(mode="event", metadata={"username": "alice"})

        assert service._should_send_to_session(
            session,
            make_event(EventType.MAIL_DELIVERED, payload={"recipient": "human:other"}),
        )
        assert service._should_send_to_session(
            session,
            make_event(EventType.MAIL_DELIVERED, payload={"recipient": "gu-yanxi"}),
        )

    def test_non_mail_events_unaffected_by_delivery_rule(self, service):
        session = make_session(mode="chat", metadata={"username": "alice"})

        assert service._should_send_to_session(session, make_event(EventType.MAIL_NEW))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_RESPONSE))


    def test_trace_id_filter(self, service):
        session = make_session(mode="event", filters={"trace_id": "trace-abc"})

        assert service._should_send_to_session(
            session, make_event(EventType.AGENT_IDLE, trace_id="trace-abc")
        )
        assert not service._should_send_to_session(
            session, make_event(EventType.AGENT_IDLE, trace_id="trace-other")
        )
        assert not service._should_send_to_session(session, make_event(EventType.AGENT_IDLE))

    def test_trace_id_filter_falls_back_to_payload(self, service):
        session = make_session(mode="event", filters={"trace_id": "trace-abc"})

        event = make_event(EventType.MAIL_NEW, payload={"trace_id": "trace-abc"})
        assert service._should_send_to_session(session, event)

    def test_event_types_include_list(self, service):
        session = make_session(
            mode="event", filters={"event_types": ["mail.new", "agent.response"]}
        )

        assert service._should_send_to_session(session, make_event(EventType.MAIL_NEW))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_RESPONSE))
        assert not service._should_send_to_session(session, make_event(EventType.AGENT_IDLE))
        assert not service._should_send_to_session(session, make_event(EventType.TOOL_EXECUTE_START))

    def test_event_types_prefix_wildcard(self, service):
        session = make_session(mode="event", filters={"event_types": ["agent.*"]})

        assert service._should_send_to_session(session, make_event(EventType.AGENT_IDLE))
        assert not service._should_send_to_session(session, make_event(EventType.MAIL_NEW))

    def test_exclude_event_types(self, service):
        session = make_session(
            mode="event",
            filters={"exclude_event_types": ["agent.llm_request", "agent.llm_response"]},
        )

        assert not service._should_send_to_session(session, make_event(EventType.AGENT_LLM_REQUEST))
        assert not service._should_send_to_session(
            session, make_event(EventType.AGENT_LLM_RESPONSE)
        )
        assert service._should_send_to_session(session, make_event(EventType.MAIL_NEW))
        assert service._should_send_to_session(session, make_event(EventType.AGENT_IDLE))

    def test_agent_source_filter(self, service):
        session = make_session(mode="event", filters={"agent": "dev-*"})

        assert service._should_send_to_session(
            session, make_event(EventType.MAIL_NEW, source="dev-001")
        )
        assert not service._should_send_to_session(
            session, make_event(EventType.MAIL_NEW, source="pm-001")
        )

    def test_filters_combine_with_mode(self, service):
        session = make_session(mode="chat", filters={"event_types": ["agent.idle"]})

        assert not service._should_send_to_session(session, make_event(EventType.AGENT_IDLE))
        assert not service._should_send_to_session(session, make_event(EventType.MAIL_NEW))

    def test_filters_combine_with_each_other(self, service):
        session = make_session(
            mode="event",
            filters={"event_types": ["agent.*"], "exclude_event_types": ["agent.llm_request"]},
        )

        assert service._should_send_to_session(session, make_event(EventType.AGENT_IDLE))
        assert not service._should_send_to_session(session, make_event(EventType.AGENT_LLM_REQUEST))
        assert not service._should_send_to_session(session, make_event(EventType.MAIL_NEW))


class TestSessionManagerFilters:

    @pytest.mark.asyncio
    async def test_create_session_with_filters(self):
        manager = SessionManager()
        filters = {"exclude_event_types": ["agent.llm_request"]}

        session = await manager.create_session("web", filters=filters)

        assert session.filters == filters
        assert session.filters is not filters

    @pytest.mark.asyncio
    async def test_create_session_without_filters(self):
        manager = SessionManager()
        session = await manager.create_session("tui")
        assert session.filters == {}

    @pytest.mark.asyncio
    async def test_update_session_filters_replaces_wholesale(self):
        manager = SessionManager()
        session = await manager.create_session("tui", filters={"trace_id": "t-1"})

        assert manager.update_session_filters(session.id, {"event_types": ["mail.new"]})
        assert session.filters == {"event_types": ["mail.new"]}

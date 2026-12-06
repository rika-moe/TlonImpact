import { i18n, t } from "../i18n";
import { useEffect, useRef, useState } from "react";
import type { ReactElement, UIEvent } from "react";
import { toActivity } from "../lib/activity";
import type { ServerEvent, ViewProps } from "../types";
import "../styles/events.css";

const MAX_EVENTS = 500;
const FOLLOW_THRESHOLD_PX = 24;

function formatTime(ev: ServerEvent): string {
  try {
    return new Date(ev.receivedAt).toLocaleTimeString(i18n.language, { hour12: false });
  } catch {
    return "??:??:??";
  }
}

function eventJson(ev: ServerEvent): string {
  return JSON.stringify(
    {
      event_type: ev.eventType,
      source: ev.source,
      timestamp: ev.timestamp,
      trace_id: ev.traceId,
      span_id: ev.spanId,
      payload: ev.payload,
    },
    null,
    2,
  );
}

export function EventsView({ sse }: ViewProps): ReactElement {
  const [events, setEvents] = useState<ServerEvent[]>([]);
  const [paused, setPaused] = useState(false);
  const [follow, setFollow] = useState(true);
  const [expanded, setExpanded] = useState<ServerEvent | null>(null);
  const pausedRef = useRef(paused);
  pausedRef.current = paused;
  const termRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onEvent = (ev: ServerEvent): void => {
      if (pausedRef.current) return;
      setEvents((prev) =>
        prev.length >= MAX_EVENTS
          ? [...prev.slice(prev.length - MAX_EVENTS + 1), ev]
          : [...prev, ev],
      );
    };
    sse.on("event", onEvent);
    return () => {
      sse.off("event", onEvent);
    };
  }, [sse]);

  useEffect(() => {
    const el = termRef.current;
    if (follow && el) el.scrollTop = el.scrollHeight;
  }, [events, follow]);

  const onScroll = (e: UIEvent<HTMLDivElement>): void => {
    const el = e.currentTarget;
    setFollow(el.scrollHeight - el.scrollTop - el.clientHeight < FOLLOW_THRESHOLD_PX);
  };

  const clear = (): void => {
    setEvents([]);
    setExpanded(null);
  };

  return (
    <section className="panel view-panel events-view">
      <div className="events-toolbar">
        <h2 className="view-title tech-label">{t("events")}</h2>
        <span className="tech-label">{t("eventsCount", { count: events.length })}</span>
        {paused ? <span className="tech-label events-flag">{t("paused")}</span> : null}
        {!follow && !paused ? (
          <span className="tech-label events-flag">{t("followOff")}</span>
        ) : null}
        <span className="events-spacer" />
        <button
          type="button"
          className="btn btn--secondary"
          onClick={() => setPaused((prev) => !prev)}
        >
          {paused ? t("resume") : t("pause")}
        </button>
        <button type="button" className="btn btn--danger" onClick={clear}>
          {t("clear")}
        </button>
      </div>
      <div className="terminal events-terminal" ref={termRef} onScroll={onScroll}>
        {events.length === 0 ? (
          <div className="terminal-line events-empty">{t("waitingForEvents")}</div>
        ) : null}
        {events.map((ev, index) => {
          const item = toActivity(ev);
          return (
            <div key={`${ev.receivedAt}-${index}`}>
              <div
                className={`terminal-line event-row${expanded === ev ? " event-row--expanded" : ""}`}
                onClick={() => setExpanded(expanded === ev ? null : ev)}
              >
                <span className={`event-kind event-kind--${item.kind}`} />
                <span className="event-time">{formatTime(ev)} </span>
                <span className="event-title">{item.title}</span>
                {item.detail ? (
                  <span className="event-dim"> {item.detail}</span>
                ) : null}
                {ev.traceId ? (
                  <span className="event-dim"> {t("trace")}{ev.traceId.slice(0, 8)}</span>
                ) : null}
              </div>
              {expanded === ev ? <pre className="event-json">{eventJson(ev)}</pre> : null}
            </div>
          );
        })}
      </div>
    </section>
  );
}

import { valueLabel, t, formatMessage, errorFeedback, type Feedback } from "../i18n";
import { useCallback, useEffect, useState } from "react";
import type { ReactElement } from "react";
import type { SessionInfo } from "../client/rest";
import { formatConnectedAt, formatFilters, sortSessions } from "../lib/sessions";
import type { ViewProps } from "../types";
import "../styles/sessions.css";

const POLL_INTERVAL_MS = 5_000;

export function SessionsView({ rest }: ViewProps): ReactElement {
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [count, setCount] = useState(0);
  const [error, setError] = useState<Feedback | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await rest.listSessions();
      setSessions(sortSessions(data.sessions));
      setCount(data.count);
      setError(null);
    } catch (err) {
      setError(errorFeedback(err));
    }
  }, [rest]);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <section className="panel view-panel sessions-view">
      <div className="sessions-toolbar">
        <h2 className="view-title tech-label">{t("sessions")}</h2>
        <span className="tech-label">{t("sessionsCount", { count })}</span>
        <span className="tech-label">{t("auto")} {POLL_INTERVAL_MS / 1000}{t("s")}</span>
        {error ? <span className="tech-label sessions-error">{formatMessage(error)}</span> : null}
        <span className="sessions-spacer" />
        <button type="button" className="btn btn--secondary" onClick={() => void load()}>
          {t("refresh")}
        </button>
      </div>
      <div
        className="sessions-table-scroll"
        role="region"
        aria-label={t("sessionsTableLabel")}
        tabIndex={0}
      >
        <table className="sessions-table">
          <thead>
            <tr>
              <th className="tech-label">ID</th>
              <th className="tech-label">{t("client")}</th>
              <th className="tech-label">{t("mode")}</th>
              <th className="tech-label">{t("connected")}</th>
              <th className="tech-label">{t("filters")}</th>
            </tr>
          </thead>
          <tbody>
            {sessions.length === 0 ? (
              <tr>
                <td className="sessions-empty" colSpan={5}>
                  {t("noActiveSessions")}
                </td>
              </tr>
            ) : (
              sessions.map((session) => (
                <tr key={session.id}>
                  <td className="session-id" title={session.id}>
                    {session.id}
                  </td>
                  <td className="session-client-type">{session.client_type}</td>
                  <td className="session-mode">{valueLabel(session.mode)}</td>
                  <td className="session-connected">{formatConnectedAt(session.connected_at)}</td>
                  <td className="session-filters">{formatFilters(session.filters)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

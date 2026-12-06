import { t, formatMessage } from "./i18n";
import { useTranslation } from "react-i18next";
import { LanguageSelect } from "./components/LanguageSelect";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { ReactElement } from "react";
import { IdentityController } from "./lib/identity";
import { RestClient } from "./client/rest";
import { ServerHealthBadge } from "./components/ServerHealthBadge";
import type { HealthState } from "./components/ServerHealthBadge";
import { SseClient } from "./client/sse";
import type { ConnectionStatus, ViewName } from "./types";
import { VIEWS } from "./types";
import { MailView } from "./views/MailView";
import { AgentsView } from "./views/AgentsView";
import { PrototypesView } from "./views/PrototypesView";
import { EventsView } from "./views/EventsView";
import { TracesView } from "./views/TracesView";
import { MetricsView } from "./views/MetricsView";
import { SessionsView } from "./views/SessionsView";
import { LogsView } from "./views/LogsView";
import { ModelSetupGate } from "./components/ModelSetup";
import { SettingsView } from "./views/SettingsView";

type BadgeKind = "connected" | "reconnecting" | "down";

function badgeKind(status: ConnectionStatus): BadgeKind {
  if (status.state === "connected") return "connected";
  if (status.state === "disconnected") return "down";
  return "reconnecting";
}

const HEALTH_POLL_INTERVAL_MS = 30_000;

const VIEW_COMPONENTS: Record<ViewName, (props: {
  rest: RestClient;
  sse: SseClient;
  username: string;
}) => ReactElement> = {
  mail: MailView,
  agents: AgentsView,
  prototypes: PrototypesView,
  events: EventsView,
  traces: TracesView,
  metrics: MetricsView,
  sessions: SessionsView,
  logs: LogsView,
  settings: SettingsView,
};

function Operator({ rest, username }: { rest: RestClient; username: string }): ReactElement {
  const sse = useMemo(
    () => new SseClient({ clientType: "webui" }),
    [],
  );
  const [status, setStatus] = useState<ConnectionStatus>(() => sse.getStatus());
  const [health, setHealth] = useState<HealthState>(null);
  const [view, setView] = useState<ViewName>("mail");

  const navRef = useRef<HTMLElement>(null);
  const activeNavRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const revealActive = (): void => {
      const nav = navRef.current;
      const active = activeNavRef.current;
      if (!nav || !active || nav.scrollWidth <= nav.clientWidth) return;
      const bounds = nav.getBoundingClientRect();
      const item = active.getBoundingClientRect();
      if (item.left < bounds.left) nav.scrollLeft += item.left - bounds.left;
      else if (item.right > bounds.right) nav.scrollLeft += item.right - bounds.right;
    };
    revealActive();
    window.addEventListener("resize", revealActive);
    return () => window.removeEventListener("resize", revealActive);
  }, [view]);

  useEffect(() => {
    const onStatus = (s: ConnectionStatus): void => setStatus(s);
    sse.on("status", onStatus);
    sse.connect();
    return () => {
      sse.off("status", onStatus);
      sse.dispose();
    };
  }, [sse]);

  useEffect(() => {
    let cancelled = false;
    const load = async (): Promise<void> => {
      try {
        const data = await rest.health();
        if (!cancelled) setHealth({ kind: "ok", health: data });
      } catch {
        if (!cancelled) setHealth({ kind: "unreachable" });
      }
    };
    void load();
    const timer = setInterval(() => void load(), HEALTH_POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [rest]);

  const kind = badgeKind(status);
  const ActiveView = VIEW_COMPONENTS[view];

  return (
    <div className="app-shell">
      <header className="topbar">
        <h1 className="glow-title">TlonImpact</h1>
        <span className="tech-label">{window.location.host}</span>
        <ServerHealthBadge state={health} />
        <span className="spacer" />
        <LanguageSelect />
        <span className="tech-label">{t("user")} {username}</span>
        <span className={`badge badge--${kind}`}>{t(kind)}</span>
      </header>
      <nav className="sidenav" ref={navRef} aria-label={t("mainNavigation")}>
        {VIEWS.map((name) => (
          <button
            key={name}
            ref={name === view ? activeNavRef : null}
            aria-current={name === view ? "page" : undefined}
            type="button"
            className={`nav-item${name === view ? " nav-item--active" : ""}`}
            onClick={() => setView(name)}
          >
            {t(name)}
          </button>
        ))}
      </nav>
      <main className="main">
        <ActiveView rest={rest} sse={sse} username={username} />
      </main>
    </div>
  );
}

export default function App(): ReactElement {
  // Subscribe the application tree without remounting the current view.
  useTranslation();
  const rest = useMemo(() => new RestClient(), []);
  const identity = useMemo(() => new IdentityController(rest), [rest]);
  const state = useSyncExternalStore(identity.subscribe, identity.getSnapshot);
  const [username, setUsername] = useState("");
  useEffect(() => { void identity.load(); }, [identity]);
  if (state.identity?.username) {
    return <ModelSetupGate rest={rest}><Operator rest={rest} username={state.identity.username} /></ModelSetupGate>;
  }
  return (
    <main className="identity-screen">
      <section className="panel identity-panel">
        <LanguageSelect />
        <h1 className="glow-title">TLON</h1>
        {state.identity === null ? (
          <>
            <p>{state.busy ? t("identityLoading") : t("identityUnavailable")}</p>
            {state.error && <p role="alert">{formatMessage(state.error)}</p>}
            {!state.busy && <button className="btn btn--primary" onClick={() => void identity.load()}>{t("retry")}</button>}
          </>
        ) : (
          <form onSubmit={(event) => { event.preventDefault(); void identity.initialize(username); }}>
            <h2>{t("identityPrompt")}</h2>
            <p>{t("identityIntro")}</p>
            <label htmlFor="identity-username">{t("username")}</label>
            <input id="identity-username" className="input" value={username}
              onChange={(event) => setUsername(event.target.value)} required maxLength={64}
              pattern={"[A-Za-z0-9][A-Za-z0-9._\\-]*"} autoComplete="off" spellCheck={false}
              disabled={state.busy} />
            <p>{t("address")} {username.trim() || "username"}@tlon.internal</p>
            <p>{t("usernameRules")}</p>
            {state.error && <p role="alert">{formatMessage(state.error)}</p>}
            <button className="btn btn--primary" type="submit" disabled={state.busy || !username.trim()}>
              {state.busy ? t("settingUp") : t("setIdentityAndEnter")}
            </button>
          </form>
        )}
      </section>
    </main>
  );
}

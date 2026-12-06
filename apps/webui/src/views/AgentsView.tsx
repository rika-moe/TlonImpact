import { valueLabel, t, message, formatMessage, errorFeedback, type Feedback } from "../i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactElement, ReactNode } from "react";
import type { AgentSchedulingResponse, AgentConfig, AgentPersona, AgentDetail, AgentSummary, LlmModelInfo, LogEntry, RestClient } from "../client/rest";
import { wakeLabel } from "../lib/agentState";
import { AgentSchedulingActions } from "../components/AgentSchedulingActions";
import { pendingSchedulingLabel, schedulingNotice, sleepDeadline } from "../lib/agentScheduling";
import type { SchedulingAction } from "../lib/agentScheduling";
import { SchedulingInfo, StateBadge } from "../components/AgentSchedulingState";
import { buildAgentUpdate, PERSONA_FIELDS } from "../lib/agentConfig";
import { formatDurationMs } from "../lib/activity";
import { applyEvent } from "../lib/agentLiveStatus";
import type { AgentLiveStatus, LiveStatusMap } from "../lib/agentLiveStatus";
import { formatTimestamp, levelClass, logJson, logMessage, strField } from "../lib/logs";
import type { ServerEvent, ViewProps } from "../types";
import "../styles/agents.css";
import "../styles/logs.css";

type ProtoRecord = Record<string, unknown>;

type Modal =
  | { kind: "create-proto" }
  | { kind: "create-form"; prototype: string }
  | { kind: "edit"; agentId: string }
  | { kind: "delete"; agentId: string }
  | { kind: "terminate"; agentId: string }
  | { kind: "sleep"; agentId: string };

function protoLabel(p: ProtoRecord): string {
  const name = String(p["name"] ?? "?");
  const display = String(p["display_name"] ?? "");
  return display && display !== name ? `${display} — ${name}` : name;
}

export function AgentsView({ rest, sse }: ViewProps): ReactElement {
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [live, setLive] = useState<LiveStatusMap>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Feedback | null>(null);
  const [notice, setNotice] = useState<Feedback | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AgentDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [modal, setModal] = useState<Modal | null>(null);
  const [busyAgent, setBusyAgent] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const list = await rest.listAgents();
      setAgents(list);
      setError(null);
    } catch (err) {
      setError(errorFeedback(err));
    } finally {
      setLoading(false);
    }
  }, [rest]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const onAgents = (list: unknown[]): void => {
      setAgents(list as AgentSummary[]);
      setError(null);
    };
    const onEvent = (ev: ServerEvent): void => {
      setLive((prev) => applyEvent(prev, ev));
      if (ev.eventType.startsWith("agent") || ev.eventType === "config.updated") {
        void load();
      }
    };
    sse.on("agents", onAgents);
    sse.on("event", onEvent);
    return () => {
      sse.off("agents", onAgents);
      sse.off("event", onEvent);
    };
  }, [sse, load]);

  const selectAgent = (id: string): void => {
    if (selectedId === id) {
      setSelectedId(null);
      setDetail(null);
      return;
    }
    setSelectedId(id);
    setDetail(null);
    setDetailLoading(true);
    rest
      .getAgent(id)
      .then(setDetail)
      .catch((err: unknown) => setError(errorFeedback(err)))
      .finally(() => setDetailLoading(false));
  };

  const onActionDone = (msg: Feedback, result?: AgentSchedulingResponse): void => {
    if (result) setAgents((current) => current.map((agent) => agent.id === result.agent_id ? { ...agent, ...result.agent } : agent));
    setModal(null);
    setNotice(msg);
    setError(null);
    void load();
  };

  const schedule = async (agentId: string, action: SchedulingAction): Promise<void> => {
    setNotice(null);
    if (action === "sleep" || action === "terminate") {
      setModal({ kind: action, agentId });
      return;
    }
    setBusyAgent(agentId);
    try {
      const result = action === "wake" ? await rest.wakeAgent(agentId) : await rest.waitAgent(agentId);
      onActionDone(schedulingNotice(action, result), result);
    } catch (err) {
      setError(errorFeedback(err));
    } finally {
      setBusyAgent(null);
    }
  };

  return (
    <div className="agents-view">
      <div className="agents-toolbar">
        <h2 className="tech-label agents-title">{t("agents")}</h2>
        <span className="tech-label">{t("agentsCount", { count: agents.length })}</span>
        <span className="agents-spacer" />
        <button
          type="button"
          className="btn btn--secondary"
          onClick={() => {
            setNotice(null);
            void load();
          }}
        >
          {t("refresh")}
        </button>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => setModal({ kind: "create-proto" })}
        >
          {t("createButton")}
        </button>
      </div>

      {error ? <div className="agents-error-bar">{formatMessage(error)}</div> : null}
      {notice ? <div className="agents-notice">{formatMessage(notice)}</div> : null}

      {loading ? (
        <p className="agents-empty">{t("loading")}</p>
      ) : agents.length === 0 ? (
        <p className="agents-empty">{t("noAgents")}</p>
      ) : (
        <div className="agents-grid">
          {agents.map((agent) => {
            const id = agent.id;
            return (
              <div
                key={id}
                className={`agent-card${selectedId === id ? " agent-card--selected" : ""}`}
                onClick={() => selectAgent(id)}
              >
                <div className="agent-card-head">
                  <span className="agent-card-id">{id}</span>
                  <StateBadge state={agent.state} />
                </div>
                {agent.name !== id ? (
                  <div className="tech-label agent-card-name">{agent.name}</div>
                ) : null}
                <div className="tech-label agent-card-meta">
                  {agent.prototype ?? t("manual")} {t("generationLabel")} {agent.spawn_depth}
                </div>
                <SchedulingInfo status={agent} />
                <AgentLiveLine status={live[id]} />
                <div className="agent-card-actions">
                  <AgentSchedulingActions status={agent} busy={busyAgent === id} onAction={(action) => void schedule(id, action)} />
                  <button
                    type="button"
                    className="btn btn--secondary"
                    onClick={(e) => {
                      e.stopPropagation();
                      setModal({ kind: "edit", agentId: id });
                    }}
                  >
                    {t("edit")}
                  </button>
                  <button
                    type="button"
                    className="btn btn--danger"
                    onClick={(e) => {
                      e.stopPropagation();
                      setModal({ kind: "delete", agentId: id });
                    }}
                  >
                    {t("delete")}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {selectedId ? (
        <section className="panel agent-detail">
          <div className="agent-detail-head">
            <span className="tech-label">{t("detail")} {selectedId}</span>
            <span className="agents-spacer" />
            <button
              type="button"
              className="btn btn--secondary"
              onClick={() => {
                setSelectedId(null);
                setDetail(null);
              }}
            >
              {t("close")}
            </button>
          </div>
          {detailLoading ? (
            <p className="agents-empty">{t("loading")}</p>
          ) : detail ? (
            <AgentDetailPanel
              detail={detail}
              listItem={agents.find((a) => a.id === selectedId)}
            />
          ) : (
            <p className="agents-empty">{t("noDetail")}</p>
          )}
          <MemberLogs rest={rest} agentId={selectedId} />
        </section>
      ) : null}

      {modal?.kind === "create-proto" ? (
        <CreateProtoModal
          rest={rest}
          onPick={(name) => setModal({ kind: "create-form", prototype: name })}
          onClose={() => setModal(null)}
        />
      ) : null}
      {modal?.kind === "create-form" ? (
        <CreateFormModal
          rest={rest}
          prototype={modal.prototype}
          onDone={onActionDone}
          onClose={() => setModal(null)}
        />
      ) : null}
      {modal?.kind === "edit" ? (
        <EditModal
          rest={rest}
          agentId={modal.agentId}
          onDone={onActionDone}
          onClose={() => setModal(null)}
        />
      ) : null}
      {modal?.kind === "sleep" ? <SleepModal rest={rest} agentId={modal.agentId} onDone={onActionDone} onClose={() => setModal(null)} /> : null}
      {modal?.kind === "terminate" ? (
        <TerminateModal rest={rest} agentId={modal.agentId} onDone={onActionDone} onClose={() => setModal(null)} />
      ) : null}
      {modal?.kind === "delete" ? (
        <DeleteModal
          rest={rest}
          agentId={modal.agentId}
          onDone={(msg) => {
            setSelectedId((prev) => (prev === modal.agentId ? null : prev));
            setDetail(null);
            onActionDone(msg);
          }}
          onClose={() => setModal(null)}
        />
      ) : null}
    </div>
  );
}

function AgentLiveLine({ status }: { status?: AgentLiveStatus }): ReactElement {
  const llm = status?.lastLlmMs !== undefined
    ? `LLM ${formatDurationMs(status.lastLlmMs)}${status.lastLlmModel ? ` · ${status.lastLlmModel}` : ""}`
    : t("llm");
  const tool = status?.lastTool;
  const toolLabel = tool ? `${tool.name} ${tool.success ? "✓" : "✗"}` : t("tool");
  return (
    <div className="tech-label agent-card-live">
      <span className="live-item" title={llm}>{llm}</span>
      <span
        className={`live-item${tool ? ` ${tool.success ? "live-tool--ok" : "live-tool--fail"}` : ""}`}
        title={toolLabel}
      >
        {toolLabel}
      </span>
    </div>
  );
}

function DetailRow({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}): ReactElement {
  return (
    <div className="agent-detail-row">
      <span className="tech-label agent-detail-label">{label}</span>
      <span className="agent-detail-value">{children}</span>
    </div>
  );
}

function AgentDetailPanel({
  detail,
  listItem,
}: {
  detail: AgentDetail;
  listItem?: AgentSummary;
}): ReactElement {
  const prototype = listItem?.prototype ?? detail.config.prototype ?? t("manual");
  const spawnedBy = listItem?.spawned_by ?? null;
  const spawnDepth = listItem?.spawn_depth;
  const configEntries = Object.entries(detail.config).filter(
    ([key]) => key !== "prototype",
  );
  return (
    <div className="agent-detail-fields">
      <DetailRow label={t("state")}>
        <StateBadge state={listItem?.state ?? detail.state} />
      </DetailRow>
      {(listItem?.state ?? detail.state) === "sleeping" ? <DetailRow label={t("wakeAt")}>{wakeLabel(listItem?.wake_at ?? detail.wake_at)}</DetailRow> : null}
      <DetailRow label={t("runtime")}>{(listItem?.resident ?? detail.resident) ? t("resident") : t("unloaded")}</DetailRow>
      {pendingSchedulingLabel(listItem ?? detail) ? <DetailRow label={t("pendingAction")}>{pendingSchedulingLabel(listItem ?? detail)}</DetailRow> : null}
      <DetailRow label={t("name")}>{detail.name}</DetailRow>
      <DetailRow label={t("prototype")}>{prototype}</DetailRow>
      <DetailRow label={t("spawnedBy")}>{spawnedBy ?? t("rootFirstGeneration")}</DetailRow>
      <DetailRow label={t("spawnDepth")}>
        {spawnDepth !== undefined ? t("gen", { generation: spawnDepth }) : "—"}
      </DetailRow>
      {configEntries.length > 0 ? (
        <div className="agent-detail-config">
          <span className="tech-label agent-detail-label">{t("config")}</span>
          {configEntries.map(([key, value]) => (
            <DetailRow key={key} label={key}>
              {typeof value === "object" && value !== null
                ? JSON.stringify(value)
                : String(value)}
            </DetailRow>
          ))}
        </div>
      ) : null}
    </div>
  );
}

const MEMBER_LOGS_LIMIT = 20;

function MemberLogs({
  rest,
  agentId,
}: {
  rest: RestClient;
  agentId: string;
}): ReactElement {
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Feedback | null>(null);
  const [expanded, setExpanded] = useState<LogEntry | null>(null);
  const termRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setExpanded(null);
    rest
      .getAgentLogs(agentId, { limit: MEMBER_LOGS_LIMIT })
      .then((data) => {
        if (cancelled) return;
        setLogs(data.logs);
        setError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(errorFeedback(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [rest, agentId]);

  useEffect(() => {
    const el = termRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [logs]);

  return (
    <div className="agent-logs">
      <span className="tech-label agent-detail-label">{t("recentLogs")}</span>
      {error ? <div className="agents-error-bar">{formatMessage(error)}</div> : null}
      <div className="terminal agent-logs-terminal" ref={termRef}>
        {loading ? (
          <div className="terminal-line logs-empty">{t("loadingLabel")}</div>
        ) : logs.length === 0 ? (
          <div className="terminal-line logs-empty">{t("noLogEntries")}</div>
        ) : null}
        {logs.map((entry, index) => {
          const entryLevel = (strField(entry, "level") ?? "info").toLowerCase();
          return (
            <div key={index}>
              <div
                className={`terminal-line log-row${expanded === entry ? " log-row--expanded" : ""}`}
                onClick={() => setExpanded(expanded === entry ? null : entry)}
              >
                <span className="log-dim">{formatTimestamp(strField(entry, "timestamp"))} </span>
                <span className={levelClass(entryLevel)}>
                  {valueLabel(entryLevel).padEnd(7)}
                </span>{" "}
                <span className="log-msg">{logMessage(entry)}</span>
              </div>
              {expanded === entry ? <pre className="log-json">{logJson(entry)}</pre> : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}

let llmModelsPromise: Promise<LlmModelInfo[]> | null = null;

function getLlmModels(rest: RestClient): Promise<LlmModelInfo[]> {
  llmModelsPromise ??= rest.listLlmModels();
  return llmModelsPromise;
}

function formatContextWindow(tokens: number | null): string {
  if (tokens === null) return "—";
  return tokens >= 1024 ? `${Math.round(tokens / 1024)}K` : String(tokens);
}

function formatPrice(price: number | null): string {
  return price === null ? "—" : `$${price.toFixed(2)}`;
}

function modelMetaLine(m: LlmModelInfo): string {
  const parts = [t("modelContext", { size: formatContextWindow(m.context_window) })];
  parts.push(t("modelInputPrice", { price: formatPrice(m.input_price) }));
  parts.push(t("modelOutputPrice", { price: formatPrice(m.output_price) }));
  if (m.cache_read_price !== null) parts.push(t("modelCachePrice", { price: formatPrice(m.cache_read_price) }));
  if (m.supports_prompt_caching) parts.push(t("cache"));
  if (m.supports_function_calling) parts.push(t("tools"));
  return parts.join(" · ");
}

const MODEL_DROPDOWN_LIMIT = 50;

function ModelSelect({
  rest,
  value,
  onChange,
}: {
  rest: RestClient;
  value: string;
  onChange: (model: string) => void;
}): ReactElement {
  const [models, setModels] = useState<LlmModelInfo[] | null>(null);
  const [open, setOpen] = useState(false);
  const [fetchError, setFetchError] = useState<Feedback | null>(null);

  useEffect(() => {
    let cancelled = false;
    getLlmModels(rest)
      .then((list) => {
        if (!cancelled) setModels(list);
      })
      .catch((err: unknown) => {
        if (!cancelled) setFetchError(errorFeedback(err));
      });
    return () => {
      cancelled = true;
    };
  }, [rest]);

  const query = value.trim().toLowerCase();
  const filtered = (models ?? [])
    .filter(
      (m) =>
        m.model.toLowerCase().includes(query) || m.provider.toLowerCase().includes(query),
    )
    .slice(0, MODEL_DROPDOWN_LIMIT);
  const known = models?.some((m) => m.model === value.trim()) ?? true;

  return (
    <div className="model-select">
      <input
        className="input"
        value={value}
        placeholder={t("modelPlaceholder")}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onChange={(e) => {
          onChange(e.target.value);
          setOpen(true);
        }}
      />
      {fetchError ? <div className="agents-error-bar">{formatMessage(fetchError)}</div> : null}
      {!known && value.trim() !== "" ? (
        <div className="tech-label model-select-hint">{t("unlistedModelHint")}</div>
      ) : null}
      {open && filtered.length > 0 ? (
        <div className="model-select-list">
          {filtered.map((m) => (
            <div
              key={m.model}
              className={`model-select-item${
                m.deprecation_date ? " model-select-item--deprecated" : ""
              }`}
              onMouseDown={(e) => {
                e.preventDefault();
                onChange(m.model);
                setOpen(false);
              }}
            >
              <div className="model-select-name">
                {m.model}
                {m.deprecation_date ? (
                  <span className="model-select-deprecated">{t("deprecated")} {m.deprecation_date}</span>
                ) : null}
              </div>
              <div className="tech-label model-select-meta">{modelMetaLine(m)}</div>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function ModalShell({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}): ReactElement {
  return (
    <div className="agents-modal-overlay" onClick={onClose}>
      <div
        className="panel agents-modal"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") onClose();
        }}
      >
        <h3 className="tech-label agents-modal-title">{title}</h3>
        {children}
      </div>
    </div>
  );
}

function CreateProtoModal({
  rest,
  onPick,
  onClose,
}: {
  rest: RestClient;
  onPick: (name: string) => void;
  onClose: () => void;
}): ReactElement {
  const [protos, setProtos] = useState<ProtoRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Feedback | null>(null);

  useEffect(() => {
    let cancelled = false;
    rest
      .listPrototypes()
      .then((list) => {
        if (cancelled) return;
        setProtos(list);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(errorFeedback(err));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [rest]);

  return (
    <ModalShell title={t("choosePrototypeTitle")} onClose={onClose}>
      {loading ? (
        <p className="agents-empty">{t("loading")}</p>
      ) : protos.length === 0 ? (
        <p className="agents-empty">{t("noPrototypesAvailable")}</p>
      ) : (
        <div className="proto-list">
          {protos.map((p) => {
            const name = String(p["name"] ?? "?");
            return (
              <div key={name} className="proto-item" onClick={() => onPick(name)}>
                <div className="proto-name">{protoLabel(p)}</div>
                {typeof p["description"] === "string" ? (
                  <div className="tech-label proto-desc">{p["description"]}</div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}
      {error ? <div className="agents-error-bar">{formatMessage(error)}</div> : null}
    </ModalShell>
  );
}

function PersonaFields({ value, onChange }: {
  value: AgentPersona;
  onChange: (persona: AgentPersona) => void;
}): ReactElement {
  return <>{PERSONA_FIELDS.map(({ key, name, description }) => (
    <label className="agents-form-row" key={key}>
      <span className="tech-label">{name}</span>
      <span>{t(description)}</span>
      <textarea
        className="input agents-form-textarea"
        value={value[key]}
        onChange={(e) => onChange({ ...value, [key]: e.target.value })}
      />
    </label>
  ))}</>;
}

function CreateFormModal({
  rest,
  prototype,
  onDone,
  onClose,
}: {
  rest: RestClient;
  prototype: string;
  onDone: (notice: Feedback, result?: AgentSchedulingResponse) => void;
  onClose: () => void;
}): ReactElement {
  const [name, setName] = useState("");
  const [model, setModel] = useState("");
  const [persona, setPersona] = useState<AgentPersona>({ identity: "", profile: "", behavior: "" });
  const [error, setError] = useState<Feedback | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (): Promise<void> => {
    if (!name.trim()) {
      setError(message("nameIsRequired"));
      return;
    }
    if (!model.trim()) {
      setError(message("modelRequiredHint"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await rest.createAgent({
        prototype,
        name: name.trim(),
        model: model.trim(),
        persona,
      });
      onDone(message("created", { name: name.trim(), id: String(result["agent_id"]) }));
    } catch (err) {
      setError(errorFeedback(err));
      setBusy(false);
    }
  };

  return (
    <ModalShell title={t("createTitle", { prototype: prototype })} onClose={onClose}>
      <div className="agents-form">
        <label className="agents-form-row">
          <span className="tech-label">{t("nameLabel")}</span>
          <input
            className="input"
            value={name}
            autoFocus
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="agents-form-row">
          <span className="tech-label">{t("modelFieldLabel")}</span>
          <ModelSelect rest={rest} value={model} onChange={setModel} />
        </label>
        <p>{t("memberAddressHint")}</p>
        <PersonaFields value={persona} onChange={setPersona} />
      </div>
      {error ? <div className="agents-error-bar">{formatMessage(error)}</div> : null}
      <div className="agents-modal-actions">
        <button
          type="button"
          className="btn btn--secondary"
          onClick={onClose}
          disabled={busy}
        >
          {t("cancel")}
        </button>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => void submit()}
          disabled={busy}
        >
          {busy ? t("creating") : t("createAction")}
        </button>
      </div>
    </ModalShell>
  );
}

function EditModal({
  rest,
  agentId,
  onDone,
  onClose,
}: {
  rest: RestClient;
  agentId: string;
  onDone: (notice: Feedback, result?: AgentSchedulingResponse) => void;
  onClose: () => void;
}): ReactElement {
  const [persona, setPersona] = useState<AgentPersona>({ identity: "", profile: "", behavior: "" });
  const [initial, setInitial] = useState<AgentConfig | null>(null);
  const [modelName, setModelName] = useState("");
  const [error, setError] = useState<Feedback | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setInitial(null);
    setError(null);
    rest.getAgentConfig(agentId).then((config) => {
      if (cancelled) return;
      setInitial(config);
      setPersona(config.persona);
      setModelName(config.llm.model_name);
    }).catch((err: unknown) => {
      if (!cancelled) setError(errorFeedback(err));
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => { cancelled = true; };
  }, [rest, agentId]);

  const submit = async (): Promise<void> => {
    setError(null);
    try {
      const update = buildAgentUpdate(initial, persona, modelName);
      if (!update.persona && !update.llm) {
        setError(message("noConfigurationChangesToSave"));
        return;
      }
      setBusy(true);
      await rest.updateAgent(agentId, update);
      onDone(message("updated", { name: agentId }));
    } catch (err) {
      setError(errorFeedback(err));
      setBusy(false);
    }
  };

  return (
    <ModalShell title={t("editTitle", { name: agentId })} onClose={onClose}>
      {loading ? <p>{t("loading")}</p> : null}
      <fieldset className="agents-form" disabled={busy || !initial}>
        <PersonaFields value={persona} onChange={setPersona} />
        <label className="agents-form-row">
          <span className="tech-label">{t("modelName")}</span>
          <ModelSelect rest={rest} value={modelName} onChange={setModelName} />
        </label>
      </fieldset>
      {error ? <div className="agents-error-bar">{formatMessage(error)}</div> : null}
      <div className="agents-modal-actions">
        <button
          type="button"
          className="btn btn--secondary"
          onClick={onClose}
          disabled={busy}
        >
          {t("cancel")}
        </button>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => void submit()}
          disabled={busy || !initial}
        >
          {busy ? t("saving") : t("save")}
        </button>
      </div>
    </ModalShell>
  );
}

function DeleteModal({
  rest,
  agentId,
  onDone,
  onClose,
}: {
  rest: RestClient;
  agentId: string;
  onDone: (notice: Feedback, result?: AgentSchedulingResponse) => void;
  onClose: () => void;
}): ReactElement {
  const [error, setError] = useState<Feedback | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await rest.deleteAgent(agentId);
      onDone(message("removed", { name: agentId }));
    } catch (err) {
      setError(errorFeedback(err));
      setBusy(false);
    }
  };

  return (
    <ModalShell title={t("deleteTitle", { name: agentId })} onClose={onClose}>
      <p className="delete-warning">
        {t("removeMember")} {agentId}{t("removeMemberWarning")}
      </p>
      {error ? <div className="agents-error-bar">{formatMessage(error)}</div> : null}
      <div className="agents-modal-actions">
        <button
          type="button"
          className="btn btn--secondary"
          onClick={onClose}
          disabled={busy}
        >
          {t("cancel")}
        </button>
        <button
          type="button"
          className="btn btn--danger"
          onClick={() => void submit()}
          disabled={busy}
        >
          {busy ? t("removing") : t("confirmDelete")}
        </button>
      </div>
    </ModalShell>
  );
}

function TerminateModal({ rest, agentId, onDone, onClose }: {
  rest: RestClient;
  agentId: string;
  onDone: (notice: Feedback, result?: AgentSchedulingResponse) => void;
  onClose: () => void;
}): ReactElement {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Feedback | null>(null);
  const submit = async (): Promise<void> => {
    setBusy(true);
    try {
      const result = await rest.terminateAgent(agentId);
      onDone(schedulingNotice("terminate", result), result);
    } catch (err) {
      setError(errorFeedback(err));
      setBusy(false);
    }
  };
  return <ModalShell title={t("terminateTitle", { name: agentId })} onClose={onClose}>
    <p>{t("terminateWarning")}</p>
    {error ? <div className="agents-error-bar">{formatMessage(error)}</div> : null}
    <div className="agents-modal-actions">
      <button type="button" className="btn btn--secondary" disabled={busy} onClick={onClose}>{t("cancelLabel")}</button>
      <button type="button" className="btn btn--danger" disabled={busy} onClick={() => void submit()}>{busy ? t("requesting") : t("confirmTermination")}</button>
    </div>
  </ModalShell>;
}


function SleepModal({ rest, agentId, onDone, onClose }: {
  rest: RestClient;
  agentId: string;
  onDone: (notice: Feedback, result?: AgentSchedulingResponse) => void;
  onClose: () => void;
}): ReactElement {
  const [mode, setMode] = useState<"duration" | "time">("duration");
  const [minutes, setMinutes] = useState("60");
  const [time, setTime] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Feedback | null>(null);
  const submit = async (): Promise<void> => {
    setError(null);
    try {
      const wakeAt = sleepDeadline(mode, mode === "duration" ? minutes : time);
      setBusy(true);
      const result = await rest.sleepAgent(agentId, wakeAt);
      onDone(schedulingNotice("sleep", result), result);
    } catch (err) {
      setError(errorFeedback(err));
      setBusy(false);
    }
  };
  return <ModalShell title={t("sleepTitle", { name: agentId })} onClose={onClose}>
    <p>{t("sleepHint")}</p>
    <label className="agents-form-label">{t("scheduleBy")}
      <select className="input" value={mode} disabled={busy} onChange={(event) => setMode(event.target.value as "duration" | "time")}>
        <option value="duration">{t("duration")}</option><option value="time">{t("wakeTimeLocalTime")}</option>
      </select>
    </label>
    {mode === "duration" ? <label className="agents-form-label">{t("sleepDurationInMinutes")}
      <input className="input" type="number" min="1" step="1" value={minutes} disabled={busy} onChange={(event) => setMinutes(event.target.value)} />
      <div className="agents-modal-actions">{[15, 60, 480].map((duration) => <button key={duration} className="btn btn--secondary" type="button" disabled={busy} onClick={() => setMinutes(String(duration))}>{duration} {t("minutes")}</button>)}</div>
    </label> : <label className="agents-form-label">{t("wakeTimeLocalTimeZone")}
      <input className="input" type="datetime-local" value={time} disabled={busy} onChange={(event) => setTime(event.target.value)} />
    </label>}
    {error ? <div className="agents-error-bar">{formatMessage(error)}</div> : null}
    <div className="agents-modal-actions">
      <button type="button" className="btn btn--secondary" disabled={busy} onClick={onClose}>{t("cancelLabel")}</button>
      <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void submit()}>{busy ? t("savingLabel") : t("confirmSleepSchedule")}</button>
    </div>
  </ModalShell>;
}

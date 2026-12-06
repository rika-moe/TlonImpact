import { valueLabel, t, message, formatMessage, errorFeedback, type Feedback } from "../i18n";
import { useCallback, useEffect, useState } from "react";
import type { ReactElement, ReactNode } from "react";
import { PrototypeError } from "../client/rest";
import type {
  ArenaLatest,
  ArenaRun,
  ArenaRunReport,
  PrototypeDetail,
  PrototypeParameter,
  PrototypePatch,
  PrototypeSummary,
  RestClient,
} from "../client/rest";
import type { ViewProps } from "../types";
import "../styles/prototypes.css";

interface Selection {
  name: string;
  staging: boolean;
}

type Modal =
  | { kind: "new" }
  | { kind: "edit"; selection: Selection; detail: PrototypeDetail }
  | { kind: "delete"; name: string };


function writeErrMsg(err: unknown): Feedback {
  if (err instanceof PrototypeError && err.reason) {
    return message("reasonDetail", { reason: err.reason, detail: err.feedback });
  }
  return errorFeedback(err);
}

const ARENA_TERMINAL = new Set(["done", "timed_out", "failed"]);

const ARENA_POLL_MS = 4000;

export function PrototypesView({ rest }: ViewProps): ReactElement {
  const [trusted, setTrusted] = useState<PrototypeSummary[]>([]);
  const [staging, setStaging] = useState<PrototypeSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Feedback | null>(null);
  const [notice, setNotice] = useState<Feedback | null>(null);
  const [selected, setSelected] = useState<Selection | null>(null);
  const [detail, setDetail] = useState<PrototypeDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [modal, setModal] = useState<Modal | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [trustedList, stagingList] = await Promise.all([
        rest.listPrototypes(),
        rest.listStaging(),
      ]);
      setTrusted(trustedList);
      setStaging(stagingList);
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

  const fetchDetail = useCallback(
    async (sel: Selection): Promise<void> => {
      setDetail(null);
      setDetailLoading(true);
      try {
        setDetail(
          sel.staging
            ? await rest.getStagingPrototype(sel.name)
            : await rest.getPrototype(sel.name),
        );
      } catch (err) {
        setError(errorFeedback(err));
      } finally {
        setDetailLoading(false);
      }
    },
    [rest],
  );

  const selectProto = (sel: Selection): void => {
    if (selected && selected.name === sel.name && selected.staging === sel.staging) {
      setSelected(null);
      setDetail(null);
      return;
    }
    setSelected(sel);
    void fetchDetail(sel);
  };

  const refreshDetail = useCallback(() => {
    if (selected) void fetchDetail(selected);
  }, [selected, fetchDetail]);

  const approve = async (name: string, accept: boolean): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      if (accept) {
        await rest.approvePrototype(name);
        setNotice(message("approved", { name: name }));
      } else {
        await rest.rejectPrototype(name);
        setNotice(message("reviewRejected", { name: name }));
      }
      if (selected?.staging && selected.name === name) {
        setSelected(null);
        setDetail(null);
      }
      await load();
    } catch (err) {
      setError(errorFeedback(err));
    } finally {
      setBusy(false);
    }
  };

  const onActionDone = (msg: Feedback): void => {
    setModal(null);
    setNotice(msg);
    setError(null);
    void load();
    if (selected) void fetchDetail(selected);
  };

  return (
    <div className="prototypes-view">
      <div className="prototypes-toolbar">
        <h2 className="tech-label prototypes-title">{t("prototypes")}</h2>
        <span className="tech-label">
          {trusted.length} {t("trusted")} {staging.length} {t("staging")}
        </span>
        <span className="prototypes-spacer" />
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
          onClick={() => setModal({ kind: "new" })}
        >
          {t("new")}
        </button>
      </div>

      {error ? <div className="prototypes-error-bar">{formatMessage(error)}</div> : null}
      {notice ? <div className="prototypes-notice">{formatMessage(notice)}</div> : null}

      {loading ? (
        <p className="prototypes-empty">{t("loading")}</p>
      ) : (
        <div className="prototypes-layout">
          <div className="prototypes-body">
            <div className="prototypes-list">
              <section className="proto-section">
                <h3 className="tech-label proto-section-title">
                  {t("trustedLibraryHeading", { count: trusted.length })}
                </h3>
                {trusted.length === 0 ? (
                  <p className="prototypes-empty">{t("noTrustedPrototypes")}</p>
                ) : (
                  trusted.map((p) => (
                    <ProtoCard
                      key={p.name}
                      proto={p}
                      staging={false}
                      selected={
                        selected !== null && !selected.staging && selected.name === p.name
                      }
                      onSelect={() => selectProto({ name: p.name, staging: false })}
                    />
                  ))
                )}
              </section>
              {staging.length > 0 ? (
                <section className="proto-section">
                  <h3 className="tech-label proto-section-title proto-section-title--staging">
                    {t("stagingHeading", { count: staging.length })}
                  </h3>
                  {staging.map((p) => (
                    <ProtoCard
                      key={p.name}
                      proto={p}
                      staging={true}
                      selected={
                        selected !== null && selected.staging && selected.name === p.name
                      }
                      onSelect={() => selectProto({ name: p.name, staging: true })}
                    />
                  ))}
                </section>
              ) : null}
            </div>

            {selected ? (
              <section className="panel proto-detail">
                <div className="proto-detail-head">
                  <span className="tech-label">
                    {selected.staging ? t("staging") : t("trustedLabel")} // {detail?.display_name || selected.name}
                  </span>
                  <span className="prototypes-spacer" />
                  <button
                    type="button"
                    className="btn btn--secondary"
                    disabled={busy || detail === null}
                    onClick={() => {
                      if (detail) setModal({ kind: "edit", selection: selected, detail });
                    }}
                  >
                    {t("edit")}
                  </button>
                  {selected.staging ? (
                    <>
                      <button
                        type="button"
                        className="btn btn--primary"
                        disabled={busy}
                        onClick={() => void approve(selected.name, true)}
                      >
                        {t("approve")}
                      </button>
                      <button
                        type="button"
                        className="btn btn--danger"
                        disabled={busy}
                        onClick={() => void approve(selected.name, false)}
                      >
                        {t("reject")}
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn btn--danger"
                      disabled={busy}
                      onClick={() => setModal({ kind: "delete", name: selected.name })}
                    >
                      {t("delete")}
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn--secondary"
                    onClick={() => {
                      setSelected(null);
                      setDetail(null);
                    }}
                  >
                    {t("close")}
                  </button>
                </div>
                {detailLoading ? (
                  <p className="prototypes-empty">{t("loading")}</p>
                ) : detail ? (
                  <>
                    <div className="proto-meta">
                      <div className="proto-meta-row">
                        <span className="tech-label">ID</span>
                        <span className="proto-meta-value">{detail.name}</span>
                      </div>
                      <div className="proto-meta-row">
                        <span className="tech-label">{t("behaviorDisplayName")}</span>
                        <span className="proto-meta-value">
                          {detail.display_name || "—"}
                        </span>
                      </div>
                      <div className="proto-meta-row">
                        <span className="tech-label">{t("author")}</span>
                        <span className="proto-meta-value">{detail.author || "unknown"}</span>
                      </div>
                      <div className="proto-meta-row">
                        <span className="tech-label">{t("trustedLabel")}</span>
                        <span className="proto-meta-value">{String(detail.trusted)}</span>
                      </div>
                      {detail.description ? (
                        <div className="proto-meta-row">
                          <span className="tech-label">{t("description")}</span>
                          <span className="proto-meta-value">{detail.description}</span>
                        </div>
                      ) : null}
                    </div>
                    <span className="tech-label">{t("parameters")}</span>
                    {detail.parameters.length > 0 ? (
                      <ProtoParams parameters={detail.parameters} />
                    ) : (
                      <p className="prototypes-empty">{t("noParameters")}</p>
                    )}
                    <span className="tech-label">behavior.tlon</span>
                    {detail.red_flags.length > 0 ? (
                      <div className="proto-redflags">
                        {detail.red_flags.map((flag) => (
                          <span className="proto-redflag" key={flag}>
                            {t("redFlag")} {flag}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    <pre className="terminal proto-behavior">{detail.behavior}</pre>
                    {Object.entries(detail.modules).map(([path, source]) => (
                      <div key={path}>
                        <span className="tech-label">modules/{path}</span>
                        <pre className="terminal proto-behavior">{source}</pre>
                      </div>
                    ))}
                    {detail.lineage?.map((entry) => (
                      <div key={entry.name}>
                        <span className="tech-label">{t("generation")} {entry.generation} // {entry.name}</span>
                        {entry.proposal_note ? <p>{entry.proposal_note}</p> : null}
                        {entry.broken ? <p>{t("missingParentSource")}</p> : null}
                        {entry.diff_from_parent ? <pre className="terminal proto-behavior">{entry.diff_from_parent}</pre> : null}
                      </div>
                    ))}
                    {selected.staging ? (
                      <ArenaPanel
                        rest={rest}
                        protoName={selected.name}
                        arena={detail.arena ?? null}
                        onRefreshDetail={refreshDetail}
                      />
                    ) : null}
                  </>
                ) : (
                  <p className="prototypes-empty">{t("noDetail")}</p>
                )}
              </section>
            ) : (
              <section className="panel proto-detail proto-detail--empty">
                <p className="prototypes-empty">{t("selectPrototype")}</p>
              </section>
            )}
          </div>
        </div>
      )}

      {modal?.kind === "new" ? (
        <NewModal rest={rest} onDone={onActionDone} onClose={() => setModal(null)} />
      ) : null}
      {modal?.kind === "edit" ? (
        <EditModal
          rest={rest}
          selection={modal.selection}
          detail={modal.detail}
          onDone={onActionDone}
          onClose={() => setModal(null)}
        />
      ) : null}
      {modal?.kind === "delete" ? (
        <DeleteModal
          rest={rest}
          name={modal.name}
          onDone={(msg) => {
            if (selected?.name === modal.name && !selected.staging) {
              setSelected(null);
              setDetail(null);
            }
            onActionDone(msg);
          }}
          onClose={() => setModal(null)}
        />
      ) : null}
    </div>
  );
}

function ProtoCard({
  proto,
  staging,
  selected,
  onSelect,
}: {
  proto: PrototypeSummary;
  staging: boolean;
  selected: boolean;
  onSelect: () => void;
}): ReactElement {
  return (
    <div
      className={`proto-card${staging ? " proto-card--staging" : ""}${
        selected ? " proto-card--selected" : ""
      }`}
      onClick={onSelect}
    >
      <div className="proto-card-head">
        <div className="proto-card-display">{proto.display_name || proto.name}</div>
        <span
          className={`proto-card-badge${staging ? " proto-card-badge--staging" : ""}`}
        >
          {staging ? t("staging") : t("trustedLabel")}
        </span>
      </div>
      <div className="proto-card-name">{proto.name}</div>
      {proto.description ? (
        <div className="proto-card-desc">{proto.description}</div>
      ) : null}
      {proto.parameters.length > 0 ? (
        <ProtoParams parameters={proto.parameters} />
      ) : null}
      <div className="tech-label">{t("authorLabel")} {proto.author || "unknown"}</div>
    </div>
  );
}

function ProtoParams({
  parameters,
}: {
  parameters: PrototypeParameter[];
}): ReactElement {
  return (
    <div className="proto-params">
      {parameters.map((param) => (
        <span className="proto-param" key={param.name}>
          {param.name}: {param.type}
          {param.required ? " *" : ""}
        </span>
      ))}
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
    <div className="proto-modal-overlay" onClick={onClose}>
      <div
        className="panel proto-modal"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") onClose();
        }}
      >
        <h3 className="tech-label proto-modal-title">{title}</h3>
        {children}
      </div>
    </div>
  );
}

function NewModal({
  rest,
  onDone,
  onClose,
}: {
  rest: RestClient;
  onDone: (notice: Feedback) => void;
  onClose: () => void;
}): ReactElement {
  const [displayName, setDisplayName] = useState("");
  const [description, setDescription] = useState("");
  const [behavior, setBehavior] = useState("");
  const [error, setError] = useState<Feedback | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (): Promise<void> => {
    if (!displayName.trim()) {
      setError(message("behaviorNameRequired"));
      return;
    }
    if (!behavior.trim()) {
      setError(message("behaviorIsRequired"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await rest.createPrototype({
        behavior,
        display_name: displayName.trim(),
        description: description.trim() || undefined,
      });
      const created = result["prototype"] as { name: string };
      onDone(message("created", { name: displayName.trim(), id: created.name }));
    } catch (err) {
      setError(writeErrMsg(err));
      setBusy(false);
    }
  };

  return (
    <ModalShell title={t("newHandwrittenPrototype")} onClose={onClose}>
      <div className="proto-form">
        <p>{t("prototypeIdentityHint")}</p>
        <label className="proto-form-row">
          <span className="tech-label">{t("behaviorNameLabel")}</span>
          <input
            className="input"
            value={displayName}
            autoFocus
            placeholder={t("behaviorNamePlaceholder")}
            onChange={(e) => setDisplayName(e.target.value)}
          />
        </label>
        <label className="proto-form-row">
          <span className="tech-label">{t("descriptionOptional")}</span>
          <input
            className="input"
            value={description}
            placeholder={t("behaviorDescriptionPlaceholder")}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        <label className="proto-form-row">
          <span className="tech-label">behavior.tlon *</span>
          <textarea
            className="input proto-form-behavior"
            value={behavior}
            spellCheck={false}
            onChange={(e) => setBehavior(e.target.value)}
          />
        </label>
      </div>
      {error ? <div className="prototypes-error-bar">{formatMessage(error)}</div> : null}
      <div className="proto-modal-actions">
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
  selection,
  detail,
  onDone,
  onClose,
}: {
  rest: RestClient;
  selection: Selection;
  detail: PrototypeDetail;
  onDone: (notice: Feedback) => void;
  onClose: () => void;
}): ReactElement {
  const [displayName, setDisplayName] = useState(detail.display_name);
  const [description, setDescription] = useState(detail.description);
  const [behavior, setBehavior] = useState(detail.behavior);
  const [error, setError] = useState<Feedback | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (): Promise<void> => {
    const patch: PrototypePatch = {};
    if (displayName !== detail.display_name) patch.display_name = displayName;
    if (description !== detail.description) patch.description = description;
    if (behavior !== detail.behavior) patch.behavior = behavior;
    if (Object.keys(patch).length === 0) {
      setError(message("noChangesToSave"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      if (selection.staging) {
        await rest.updateStagingPrototype(selection.name, patch);
      } else {
        await rest.updatePrototype(selection.name, patch);
      }
      onDone(message("updated", { name: selection.name }));
    } catch (err) {
      setError(writeErrMsg(err));
      setBusy(false);
    }
  };

  return (
    <ModalShell title={t("editTitle", { name: selection.name })} onClose={onClose}>
      <div className="proto-form">
        <label className="proto-form-row">
          <span className="tech-label">{t("behaviorDisplayName")}</span>
          <input
            className="input"
            value={displayName}
            autoFocus
            onChange={(e) => setDisplayName(e.target.value)}
          />
        </label>
        <label className="proto-form-row">
          <span className="tech-label">{t("description")}</span>
          <input
            className="input"
            value={description}
            placeholder={t("behaviorDescriptionPlaceholder")}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        <label className="proto-form-row">
          {Object.keys(detail.modules).length > 0 ? (
            <p>{t("immutableProgramHint")}</p>
          ) : null}
          <span className="tech-label">behavior.tlon</span>
          <textarea
            className="input proto-form-behavior"
            value={behavior}
            readOnly={Object.keys(detail.modules).length > 0}
            spellCheck={false}
            onChange={(e) => setBehavior(e.target.value)}
          />
        </label>
      </div>
      {error ? <div className="prototypes-error-bar">{formatMessage(error)}</div> : null}
      <div className="proto-modal-actions">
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
          {busy ? t("saving") : t("save")}
        </button>
      </div>
    </ModalShell>
  );
}

function DeleteModal({
  rest,
  name,
  onDone,
  onClose,
}: {
  rest: RestClient;
  name: string;
  onDone: (notice: Feedback) => void;
  onClose: () => void;
}): ReactElement {
  const [error, setError] = useState<Feedback | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await rest.deletePrototype(name);
      onDone(message("deleted", { name: name }));
    } catch (err) {
      setError(errorFeedback(err));
      setBusy(false);
    }
  };

  return (
    <ModalShell title={t("deleteTitle", { name: name })} onClose={onClose}>
      <p className="proto-delete-warning">
        {t("deletePrototype")} {name}{t("deletePrototypeWarning")}
      </p>
      {error ? <div className="prototypes-error-bar">{formatMessage(error)}</div> : null}
      <div className="proto-modal-actions">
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
          {busy ? t("deleting") : t("confirmDelete")}
        </button>
      </div>
    </ModalShell>
  );
}

function ArenaPanel({
  rest,
  protoName,
  arena,
  onRefreshDetail,
}: {
  rest: RestClient;
  protoName: string;
  arena: ArenaLatest | null;
  onRefreshDetail: () => void;
}): ReactElement {
  const [model, setModel] = useState("");
  const [activeRun, setActiveRun] = useState<ArenaRun | null>(null);
  const [report, setReport] = useState<ArenaRunReport | null>(null);
  const [error, setError] = useState<Feedback | null>(null);
  const [busy, setBusy] = useState(false);

  const running = activeRun !== null && !ARENA_TERMINAL.has(activeRun.status);

  useEffect(() => {
    setActiveRun(null);
    let cancelled = false;
    rest
      .listArenaRuns()
      .then((runs) => {
        if (cancelled) return;
        const active = runs.find(
          (r) => r.prototype === protoName && !ARENA_TERMINAL.has(r.status),
        );
        if (active) setActiveRun(active);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [rest, protoName]);

  useEffect(() => {
    if (!activeRun || ARENA_TERMINAL.has(activeRun.status)) return;
    const timer = setInterval(() => {
      rest
        .getArenaRun(activeRun.run_id)
        .then((run) => {
          setActiveRun(run);
          if (ARENA_TERMINAL.has(run.status)) onRefreshDetail();
        })
        .catch(() => undefined);
    }, ARENA_POLL_MS);
    return () => clearInterval(timer);
  }, [rest, activeRun, onRefreshDetail]);

  const reportRunId =
    activeRun && ARENA_TERMINAL.has(activeRun.status)
      ? activeRun.run_id
      : (arena?.latest_run?.run_id ?? null);
  useEffect(() => {
    setReport(null);
    if (!reportRunId) return;
    let cancelled = false;
    rest
      .getArenaReport(protoName, reportRunId)
      .then((r) => {
        if (!cancelled) setReport(r);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [rest, protoName, reportRunId]);

  const start = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      const run = await rest.startArenaRun(
        protoName,
        model.trim() ? { model: model.trim() } : {},
      );
      setActiveRun(run);
    } catch (err) {
      setError(errorFeedback(err));
    } finally {
      setBusy(false);
    }
  };

  const flags = arena?.red_flags ?? [];
  return (
    <section className="proto-arena">
      <span className="tech-label">{t("arena")}</span>
      <div className="proto-arena-controls">
        <input
          className="input proto-arena-model"
          placeholder={t("arenaModelPlaceholder")}
          value={model}
          spellCheck={false}
          disabled={busy || running}
          onChange={(e) => setModel(e.target.value)}
        />
        <button
          type="button"
          className="btn btn--primary"
          disabled={busy || running}
          onClick={() => void start()}
        >
          {running ? t("running") : busy ? t("starting") : t("startArenaRun")}
        </button>
      </div>
      {activeRun ? (
        <div className="tech-label proto-arena-status">
          {t("run")} {activeRun.run_id} // {valueLabel(activeRun.status)}
          {activeRun.fed_count > 0
            ? t("arenaProgress", { completed: activeRun.completed_count, total: activeRun.fed_count })
            : ""}
          {activeRun.error ? ` // ${activeRun.error}` : ""}
        </div>
      ) : null}
      {error ? <div className="prototypes-error-bar">{formatMessage(error)}</div> : null}
      {flags.length > 0 ? (
        <div className="proto-redflags">
          {flags.map((flag, index) => (
            <span
              className="proto-redflag"
              key={`${flag.kind}-${index}`}
              title={flag.evidence}
            >
              {t("arenaLabel")} {flag.kind}
            </span>
          ))}
        </div>
      ) : null}
      {report ? (
        <pre className="terminal proto-behavior proto-arena-report">
          {report.arena_md}
        </pre>
      ) : null}
    </section>
  );
}

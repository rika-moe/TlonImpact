import { t, formatMessage } from "../i18n";
import { LanguageSelect } from "./LanguageSelect";
import { useEffect, useId, useMemo, useState, useSyncExternalStore } from "react";
import type { ReactElement, ReactNode } from "react";
import type { RestClient } from "../client/rest";
import { ModelSetupController } from "../lib/model-setup";

const DEFAULT_MODELS: Record<string, string> = {
  deepseek: "deepseek/deepseek-flash",
  openai: "openai/gpt-4o-mini",
  anthropic: "anthropic/claude-sonnet-4-5",
  gemini: "gemini/gemini-2.5-flash",
};

function useSetup(rest: RestClient): ModelSetupController {
  const controller = useMemo(() => new ModelSetupController(rest), [rest]);
  useEffect(() => { void controller.load(); }, [controller]);
  return controller;
}

export function ModelSetupGate({ rest, children }: { rest: RestClient; children: ReactNode }): ReactElement {
  const controller = useSetup(rest);
  const state = useSyncExternalStore(controller.subscribe, controller.getSnapshot);
  if (state.status && (!state.status.enabled || !state.status.required)) return <>{children}</>;
  return <main className="identity-screen"><section className="panel identity-panel">
    <LanguageSelect />
    <h1>{t("connectAModelProvider")}</h1>
    <ModelSetupForm rest={rest} controller={controller} />
  </section></main>;
}

export function ModelSettings({ rest }: { rest: RestClient }): ReactElement | null {
  const controller = useSetup(rest);
  const state = useSyncExternalStore(controller.subscribe, controller.getSnapshot);
  if (state.status && !state.status.enabled) return null;
  return <section className="panel"><h3>{t("modelsAndApiKeys")}</h3><ModelSetupForm rest={rest} controller={controller} /></section>;
}

function ModelSetupForm({ rest, controller }: { rest: RestClient; controller: ModelSetupController }): ReactElement {
  const state = useSyncExternalStore(controller.subscribe, controller.getSnapshot);
  const [provider, setProvider] = useState("deepseek");
  const [model, setModel] = useState(DEFAULT_MODELS["deepseek"]);
  const [key, setKey] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const listId = useId();
  useEffect(() => { void rest.listLlmModels().then((items) => setModels(items.map((item) => item.model))).catch(() => {}); }, [rest]);
  if (!state.status) return <>
    <p>{state.busy ? t("loadingConfiguration") : t("couldNotLoadConfiguration")}</p>
    {state.error && <p role="alert">{formatMessage(state.error)}</p>}
    <button className="btn" disabled={state.busy} onClick={() => void controller.load()}>{t("retryLabel")}</button>
  </>;
  const initial = state.status.initial_allowed && Boolean(state.status.initial_member_ids?.length);
  return <form onSubmit={(event) => {
    event.preventDefault();
    void controller.save({ provider, model, api_key: key, scope: initial ? "initial" : "selected", agent_ids: initial ? [] : selected })
      .then((saved) => { if (saved) setKey(""); });
  }}>
    <p>{t("verificationCostHint")}</p>
    <label>{t("modelProvider")}<select className="input" value={provider} disabled={state.busy} onChange={(event) => {
      setProvider(event.target.value); setModel(DEFAULT_MODELS[event.target.value] ?? `${event.target.value}/`);
    }}>{state.status.providers?.map((name) => <option key={name} value={name}>{name}</option>)}</select></label>
    <label>{t("model")}<input className="input" list={listId} value={model} onChange={(event) => setModel(event.target.value)} required disabled={state.busy} /></label>
    <datalist id={listId}>{models.filter((name) => name.startsWith(`${provider}/`)).map((name) => <option key={name} value={name} />)}</datalist>
    <label>API Key<input className="input" type="password" value={key} onChange={(event) => setKey(event.target.value)} autoComplete="off" required maxLength={4096} disabled={state.busy} /></label>
    <p>{t("credentialStorageHint")}</p>
    {initial ? <p>{t("applyInitialModel", { count: state.status.initial_member_ids?.length })}</p> : <fieldset disabled={state.busy}>
      <legend>{t("modelMembersLegend")}</legend>
      {state.status.members?.map((member) => <label key={member.id} style={{ display: "block" }}>
        <input type="checkbox" checked={selected.includes(member.id)} onChange={(event) => setSelected(event.target.checked ? [...selected, member.id] : selected.filter((id) => id !== member.id))} />
        {member.name} · {member.model ?? t("noModelConfigured")}
      </label>)}
    </fieldset>}
    <p>{t("apiKeyEffectiveImmediately")} {state.status.initial_allowed ? t("initialModelChangeHint") : t("runningModelChangeHint")}</p>
    {state.error && <p role="alert">{formatMessage(state.error)}</p>}
    {state.saved && <p role="status">{t("modelSetupSaved")} {state.status.pending_members?.length ? t("pendingModelChanges", { count: state.status.pending_members.length }) : t("theSelectedMembersAreReady")}</p>}
    <button className="btn btn--primary" type="submit" disabled={state.busy || !key || !model || (state.status.required && state.status.initial_allowed && !initial && !selected.length)}>{state.busy ? t("modelSetupSaving") : t("verifyConnectionAndSave")}</button>
  </form>;
}

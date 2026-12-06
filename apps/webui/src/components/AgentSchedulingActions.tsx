import { t } from "../i18n";
import type { ReactElement } from "react";
import { schedulingActions, schedulingDraining } from "../lib/agentScheduling";
import type { SchedulingAction, SchedulingStatus } from "../lib/agentScheduling";

export function AgentSchedulingActions({ status, busy = false, onAction }: {
  status: SchedulingStatus;
  busy?: boolean;
  onAction: (action: SchedulingAction) => void;
}): ReactElement {
  return <>{schedulingActions(status.state).map(({ action, label }) => <button
    key={action}
    type="button"
    className={`btn ${action === "terminate" ? "btn--danger" : "btn--secondary"}`}
    title={action === "wait" ? t("waitActionHint") : action === "wake" ? t("wakeActionHint") : undefined}
    disabled={busy || schedulingDraining(status)}
    onClick={(event) => { event.stopPropagation(); onAction(action); }}
  >{label}</button>)}</>;
}

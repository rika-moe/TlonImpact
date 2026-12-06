import { t, message, InterfaceError, type Message } from "../i18n";
import type { AgentState } from "./agentState";
import type { AgentSchedulingResponse } from "../client/rest";

export type SchedulingAction = "wake" | "wait" | "sleep" | "terminate";
export type SchedulingStatus = {
  state: AgentState;
  stop_pending?: boolean;
  scheduling_pending?: string | null;
};

export function schedulingDraining(status: SchedulingStatus): boolean {
  return Boolean(status.stop_pending || (status.state === "active" && status.scheduling_pending));
}

export function pendingSchedulingLabel(status: SchedulingStatus): string | null {
  if (!schedulingDraining(status)) return null;
  const action = status.stop_pending ? "terminate" : status.scheduling_pending;
  const names: Record<string, string> = { wait: t("wait"), finish: t("wait"), sleep: t("scheduleSleepLabel"), exit: t("terminatePermanently"), terminate: t("terminatePermanently") };
  const name = names[action ?? ""] ?? t("changeState");
  return t("actionPending", { action: name });
}

export function schedulingActions(state: AgentState): { action: SchedulingAction; label: string }[] {
  switch (state) {
    case "active": return [{ action: "wait", label: t("wait") }, { action: "sleep", label: t("scheduleSleepLabel") }, { action: "terminate", label: t("terminatePermanently") }];
    case "waiting": return [{ action: "sleep", label: t("scheduleSleepLabel") }, { action: "terminate", label: t("terminatePermanently") }];
    case "sleeping": return [{ action: "wake", label: t("wake") }, { action: "sleep", label: t("adjustWakeTime") }, { action: "terminate", label: t("terminatePermanently") }];
    case "dead": return [];
  }
}

export function sleepDeadline(mode: "duration" | "time", value: string, now = Date.now()): string {
  const deadline = mode === "duration" ? now + Number(value) * 60_000 : new Date(value).getTime();
  if (!value.trim() || !Number.isFinite(deadline) || deadline <= now) {
    throw new InterfaceError(message("invalidSleepDeadline"));
  }
  return new Date(deadline).toISOString();
}

export function schedulingNotice(action: SchedulingAction, result: AgentSchedulingResponse): Message {
  if (result.status === "pending") return message("schedulingRequestAccepted");
  if (action === "wake") return message("memberAwakened");
  if (action === "wait") return message("memberWaiting");
  if (action === "sleep") return message("memberSleepScheduled");
  return message("memberTerminated");
}

import { i18n, t } from "../i18n";
export type AgentState = "active" | "waiting" | "sleeping" | "dead";
export type StateTone = "cyan" | "dim" | "magenta" | "yellow";

export function stateTone(state: AgentState): StateTone {
  return { active: "cyan", waiting: "yellow", sleeping: "dim", dead: "magenta" }[state] as StateTone;
}

export function wakeLabel(wakeAt: string | null | undefined): string {
  if (!wakeAt) return "";
  return t("wakeDeadline", { time: new Date(wakeAt).toLocaleString(i18n.language) });
}

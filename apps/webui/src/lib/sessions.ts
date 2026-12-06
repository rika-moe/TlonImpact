import type { SessionInfo } from "../client/rest";
import { i18n } from "../i18n";

export function formatConnectedAt(ts: string, now: Date = new Date()): string {
  if (!ts) return "??:??:??";
  const date = new Date(ts);
  if (Number.isNaN(date.getTime())) return ts;
  const sameDay = date.toDateString() === now.toDateString();
  return new Intl.DateTimeFormat(i18n.language, {
    ...(sameDay ? {} : { month: "2-digit", day: "2-digit" }),
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).format(date);
}

export function formatFilters(filters: Record<string, unknown>): string {
  return Object.keys(filters).length === 0 ? "—" : JSON.stringify(filters);
}

export function sortSessions(sessions: readonly SessionInfo[]): SessionInfo[] {
  return [...sessions].sort((a, b) => (a.connected_at < b.connected_at ? 1 : -1));
}

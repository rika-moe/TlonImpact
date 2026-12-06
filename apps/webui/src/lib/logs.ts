import { i18n } from "../i18n";
import type { LogEntry } from "../client/rest";

export function strField(entry: LogEntry, key: string): string | undefined {
  const value = entry[key];
  return typeof value === "string" ? value : undefined;
}

export function levelClass(level: string): string {
  switch (level) {
    case "error":
    case "critical":
      return "log-level log-level--error";
    case "warning":
      return "log-level log-level--warning";
    case "debug":
      return "log-level log-level--debug";
    default:
      return "log-level log-level--info";
  }
}

export function formatTimestamp(ts: string | undefined): string {
  if (!ts) return "??:??:??";
  const date = new Date(ts);
  return Number.isNaN(date.getTime())
    ? ts
    : date.toLocaleTimeString(i18n.language, { hour12: false });
}

export function logMessage(entry: LogEntry): string {
  return strField(entry, "event") ?? strField(entry, "message") ?? JSON.stringify(entry);
}

export function logJson(entry: LogEntry): string {
  return JSON.stringify(entry, null, 2);
}

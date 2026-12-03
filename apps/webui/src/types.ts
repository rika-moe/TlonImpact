import type { RestClient } from "./client/rest";
import type { SseClient } from "./client/sse";

export type ViewName =
  | "mail"
  | "agents"
  | "prototypes"
  | "events"
  | "traces"
  | "metrics"
  | "sessions"
  | "logs"
  | "settings";

export const VIEWS: readonly ViewName[] = [
  "mail",
  "agents",
  "prototypes",
  "events",
  "traces",
  "metrics",
  "sessions",
  "logs",
  "settings",
];

export const VIEW_TITLES: Record<ViewName, string> = {
  mail: "MAIL",
  agents: "AGENTS",
  prototypes: "PROTOTYPES",
  events: "EVENTS",
  traces: "TRACES",
  metrics: "METRICS",
  sessions: "SESSIONS",
  logs: "LOGS",
  settings: "SETTINGS",
};

export type ConnectionState =
  | "connecting"
  | "authenticating"
  | "connected"
  | "reconnecting"
  | "disconnected";

export interface ConnectionStatus {
  state: ConnectionState;
  sessionId?: string;
  attempt: number;
  nextRetryMs?: number;
  lastError?: string;
}

export interface ServerEvent {
  eventType: string;
  payload: unknown;
  source?: string;
  timestamp?: string;
  traceId?: string;
  spanId?: string;
  receivedAt: number;
}

export interface AgentInfo {
  id: string;
  name?: string;
  state?: string;
  [key: string]: unknown;
}

export interface TraceSummary {
  trace_id?: string;
  [key: string]: unknown;
}

export interface MailItem {
  id: string;
  from_address: string;
  to: string[];
  cc: string[];
  subject: string | null;
  content: string;
  in_reply_to: string | null;
  thread_id: string;
  forward_of: string | null;
  timestamp: string;
  read?: boolean;
}

export interface ThreadGroup {
  threadId: string;
  title: string;
  rootLoaded: boolean;
  unreadCount: number;
  mails: MailItem[];
  participants: string[];
  latest: MailItem;
  count: number;
  unread: boolean;
}

export interface MailPage {
  mails: MailItem[];
  has_more: boolean;
  next_before: string | null;
}

export interface MailReadResult {
  mail_ids: string[];
  read: boolean;
}

export interface ParticipantInfo {
  id: string;
  name?: string;
  type?: "human" | "agent";
  metadata?: Record<string, unknown>;
}

export interface ViewProps {
  rest: RestClient;
  sse: SseClient;
  username: string;
}

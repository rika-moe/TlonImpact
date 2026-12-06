import { valueLabel, t } from "../i18n";
import type { ServerEvent } from "../types";

export type ActivityKind =
  | "mail"
  | "llm"
  | "tool"
  | "lifecycle"
  | "config"
  | "system"
  | "unknown";

export interface ActivityEntry {
  kind: ActivityKind;
  title: string;
  detail?: string;
  agentId?: string;
  timestamp: number;
  raw: ServerEvent;
}

export function formatDurationMs(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

type Payload = Record<string, unknown>;

function payloadOf(ev: ServerEvent): Payload {
  return typeof ev.payload === "object" && ev.payload !== null
    ? (ev.payload as Payload)
    : {};
}

function str(v: unknown): string | undefined {
  return typeof v === "string" && v.length > 0 ? v : undefined;
}

function num(v: unknown): number | undefined {
  return typeof v === "number" && Number.isFinite(v) ? v : undefined;
}

function localPart(address: string): string {
  const at = address.indexOf("@");
  return at > 0 ? address.slice(0, at) : address;
}

function agentName(p: Payload): string {
  return str(p["agent_name"]) ?? str(p["name"]) ?? str(p["agent_id"]) ?? "?";
}

function entry(
  kind: ActivityKind,
  title: string,
  ev: ServerEvent,
  detail?: string,
  agentId?: string,
): ActivityEntry {
  return { kind, title, detail, agentId, timestamp: ev.receivedAt, raw: ev };
}

function mailEntry(ev: ServerEvent, p: Payload): ActivityEntry {
  const mail = (typeof p["mail"] === "object" && p["mail"] !== null
    ? p["mail"]
    : p) as Payload;
  const from = str(mail["from_address"]);
  const subject = str(mail["subject"]);
  const recipient = str(p["recipient"]);
  const fromText = from !== undefined ? t("from", { sender: localPart(from) }) : "";
  const toText =
    ev.eventType === "mail.delivered" && recipient !== undefined
      ? ` → ${recipient}`
      : "";
  return entry("mail", t("newMail", { sender: fromText, recipient: toText }), ev, subject);
}

function toolDetail(p: Payload): string | undefined {
  const parts: string[] = [];
  const args = p["arguments"];
  if (args !== undefined) {
    const text = JSON.stringify(args);
    if (text !== undefined && text !== "{}") {
      parts.push(text.length > 80 ? `${text.slice(0, 80)}…` : text);
    }
  }
  const error = str(p["error"]);
  if (error !== undefined) parts.push(error);
  return parts.length > 0 ? parts.join(" · ") : undefined;
}

export function toActivity(ev: ServerEvent): ActivityEntry {
  const p = payloadOf(ev);
  const agentId = str(p["agent_id"]);
  const name = agentName(p);

  switch (ev.eventType) {
    case "mail.new":
    case "mail.delivered":
      return mailEntry(ev, p);

    case "agent.llm_request": {
      const model = str(p["model"]);
      const messages = num(p["messages_count"]);
      const tools = num(p["tools_count"]);
      const parts: string[] = [];
      if (messages !== undefined) parts.push(t("eventMessageCount", { count: messages }));
      if (tools !== undefined) parts.push(t("eventToolCount", { count: tools }));
      return entry(
        "llm",
        t("eventModelRequest", { name: name, model: model !== undefined ? ` · ${model}` : "" }),
        ev,
        parts.length > 0 ? parts.join(" · ") : undefined,
        agentId,
      );
    }
    case "agent.llm_response": {
      const ms = num(p["duration_ms"]);
      const toolCalls = num(p["tool_call_count"]);
      const parts: string[] = [];
      if (toolCalls !== undefined && toolCalls > 0) parts.push(t("eventToolCallCount", { count: toolCalls }));
      const finish = str(p["finish_reason"]);
      if (finish !== undefined) parts.push(finish);
      const model = str(p["model"]);
      if (model !== undefined) parts.push(model);
      return entry(
        "llm",
        t("eventModelResponse", { name: name, duration: ms !== undefined ? ` ${formatDurationMs(ms)}` : "" }),
        ev,
        parts.length > 0 ? parts.join(" · ") : undefined,
        agentId,
      );
    }

    case "tool.execute_start":
      return entry("tool", t("eventToolStarted", { name: name, tool: str(p["tool_name"]) ?? "?" }), ev, toolDetail(p), agentId);
    case "tool.execute_end": {
      const ok = p["success"] !== false;
      return entry(
        "tool",
        t("eventToolCompleted", { name: name, tool: str(p["tool_name"]) ?? "?", result: ok ? valueLabel("succeeded") : t("toolFailed") }),
        ev,
        undefined,
        agentId,
      );
    }
    case "tool.error":
      return entry(
        "tool",
        t("eventToolError", { name: name, tool: str(p["tool_name"]) ?? "?" }),
        ev,
        toolDetail(p),
        agentId,
      );

    case "agent.waking":
      return entry("lifecycle", t("runtimeIsLoading", { name: name }), ev, undefined, agentId);
    case "agent.woken": {
      const secs = num(p["wake_duration_seconds"]);
      return entry(
        "lifecycle",
        t("runtimeLoaded", { name: name, duration: secs !== undefined ? ` · ${secs.toFixed(1)}s` : "" }),
        ev,
        undefined,
        agentId,
      );
    }
    case "agent.wake_failed":
      return entry("lifecycle", t("runtimeFailedToLoad", { name: name }), ev, undefined, agentId);
    case "agent.sleeping": {
      const wakeAt = str(p["wake_at"]);
      return entry("lifecycle", t("isSleeping", { name: name }), ev,
        wakeAt ? t("until", { deadline: wakeAt }) : undefined, agentId);
    }
    case "agent.waiting":
      return entry("lifecycle", t("runtimeUnloaded", { name: name }), ev, undefined, agentId);
    case "agent.state_changed":
      return entry("lifecycle", t("eventStateChanged", { name: name, state: valueLabel(str(p["state"]) ?? "waiting") }), ev,
        str(p["wake_at"]), agentId);
    case "agent.idle": {
      const idle = num(p["idle_seconds"]);
      return entry(
        "lifecycle",
        t("idle", { name: name, duration: idle !== undefined ? ` ${Math.round(idle)}s` : "" }),
        ev,
        undefined,
        agentId,
      );
    }
    case "agent.started":
      return entry("lifecycle", t("started", { name: name }), ev, undefined, agentId);
    case "agent.stopped": {
      const stoppedBy = str(p["stopped_by"]);
      return entry(
        "lifecycle",
        t("isDead", { name: name }),
        ev,
        stoppedBy !== undefined ? t("by", { actor: stoppedBy }) : undefined,
        agentId,
      );
    }
    case "agent.spawned": {
      const parts: string[] = [];
      const prototype = str(p["prototype"]);
      if (prototype !== undefined) parts.push(t("prototypeLabel", { prototype: prototype }));
      const depth = num(p["spawn_depth"]);
      if (depth !== undefined) parts.push(t("gen", { generation: depth }));
      const spawner = str(p["spawner_id"]);
      if (spawner !== undefined) parts.push(t("by", { actor: spawner }));
      return entry(
        "lifecycle",
        t("spawned", { name: name }),
        ev,
        parts.length > 0 ? parts.join(" · ") : undefined,
        agentId,
      );
    }

    case "config.updated":
      return entry("config", t("configurationUpdated", { member: agentId ?? "?" }), ev, str(p["action"]), agentId);

    case "system.startup": {
      const count = num(p["agents"]);
      return entry(
        "system",
        t("systemStarted"),
        ev,
        count !== undefined ? t("agentsLabel", { count: count }) : undefined,
      );
    }
    case "system.shutdown":
      return entry("system", t("systemShutDown"), ev);

    default:
      return entry("unknown", ev.eventType, ev);
  }
}

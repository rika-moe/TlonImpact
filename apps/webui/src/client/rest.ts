import { message, InterfaceError, type Feedback } from "../i18n";
import type { AgentState } from "../lib/agentState";
import type { MetricsSnapshot } from "../lib/snapshot";
import type { MailItem, MailPage, MailReadResult, ParticipantInfo } from "../types";

export class RestError extends InterfaceError {
  constructor(
    message: Feedback,
    readonly status?: number,
  ) {
    super(message);
    this.name = "RestError";
  }
}

export const WEBUI_HEADERS = { "X-Tlon-WebUI": "1" };

export type WebuiIdentity = { username: string | null; address: string | null };

export interface AgentPersona {
  identity: string;
  profile: string;
  behavior: string;
}

export interface AgentConfig {
  status: string;
  agent_id: string;
  persona: AgentPersona;
  llm: { model_name: string };
}

export interface MailReceipt {
  mail_id: string;
  request_id: string;
  local_recipients: string[];
  gateways: { address: string; status: string; error?: string | null }[];
  message: string;
}

export interface SendMailMessage {
  request_id?: string;
  to: string[];
  cc?: string[];
  subject?: string;
  content: string;
  in_reply_to?: string;
  thread_id?: string;
}

export class MailSendError extends InterfaceError {
  constructor(
    message: Feedback,
    readonly reason?: string,
    readonly status?: number,
    readonly requestId?: string,
  ) {
    super(message);
    this.name = "MailSendError";
  }
}

export interface LogQuery {
  level?: string;
  agent_id?: string;
  trace_id?: string;
  before?: string;
  limit?: number;
}

export type LogEntry = Record<string, unknown>;

export interface LogList {
  logs: LogEntry[];
  count: number;
}

export type AgentSummary = {
  id: string;
  name: string;
  state: AgentState;
  wake_at?: string | null;
  resident?: boolean;
  waking?: boolean;
  error?: string | null;
  stop_pending?: boolean;
  scheduling_pending?: string | null;
  prototype: string | null;
  spawned_by: string | null;
  spawn_depth: number;
};

export type AgentDetail = {
  id: string;
  name: string;
  state: AgentState;
  wake_at?: string | null;
  resident?: boolean;
  waking?: boolean;
  error?: string | null;
  stop_pending?: boolean;
  scheduling_pending?: string | null;
  config: { prototype: string | null } & Record<string, unknown>;
};

export type AgentSchedulingResponse = {
  status: "success" | "pending";
  agent_id: string;
  agent: AgentSummary;
  scheduling_pending?: string | null;
  stop_pending: boolean;
};

export type PrototypeParameter = {
  name: string;
  type: string;
  required: boolean;
};

export type PrototypeSummary = {
  name: string;
  display_name: string;
  description: string;
  trusted: boolean;
  author: string;
  parameters: PrototypeParameter[];
};

export type PrototypeDetail = PrototypeSummary & {
  behavior: string;
  modules: Record<string, string>;
  lineage: { name: string; generation: number; proposal_note: string | null; diff_from_parent: string | null; broken: boolean }[];
  execution_enabled: boolean | null;
  red_flags: string[];
  arena?: ArenaLatest | null;
};

export type ArenaRun = {
  run_id: string;
  prototype: string;
  model: string;
  params: Record<string, unknown> | null;
  status: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  corpus_limit: number;
  time_box_seconds: number;
  fed_count: number;
  completed_count: number;
  timed_out: boolean;
  error: string | null;
  fed: Record<string, unknown>[];
  report_error: string | null;
};

export type ArenaRedFlag = {
  kind: string;
  detail: string;
  evidence: string;
};

export type ArenaLatest = {
  latest_run: ArenaRun | null;
  red_flags: ArenaRedFlag[];
};

export type ArenaRunReport = {
  report: Record<string, unknown>;
  arena_md: string;
};

export type PrototypeCreate = {
  behavior: string;
  modules?: Record<string, string>;
  display_name: string;
  description?: string;
};

export type PrototypePatch = {
  modules?: Record<string, string>;
  display_name?: string;
  description?: string;
  behavior?: string;
};

export type LlmModelInfo = {
  model: string;
  provider: string;
  context_window: number | null;
  input_price: number | null;
  output_price: number | null;
  cache_read_price: number | null;
  supports_prompt_caching: boolean;
  supports_function_calling: boolean;
  deprecation_date: string | null;
};

export type ModelSetupStatus = {
  enabled: boolean;
  required?: boolean;
  providers?: string[];
  initial_allowed?: boolean;
  initial_member_ids?: string[];
  members?: Array<{ id: string; name: string; model: string | null }>;
  pending_members?: string[];
};

export type ModelSetupRequest = {
  provider: string;
  model: string;
  api_key: string;
  scope: "initial" | "selected";
  agent_ids: string[];
};

export class PrototypeError extends InterfaceError {
  constructor(
    message: Feedback,
    readonly reason?: string,
    readonly status?: number,
  ) {
    super(message);
    this.name = "PrototypeError";
  }
}

export interface ServerHealth {
  status: string;
  version: string;
}

export type SessionInfo = {
  id: string;
  client_type: string;
  connected_at: string;
  mode: string;
  filters: Record<string, unknown>;
};

export interface SessionList {
  sessions: SessionInfo[];
  count: number;
}

export interface GiteaStatus {
  webhooks?: {
    state: string;
    message: string;
    pending?: number;
    failed?: number;
    unrouted?: number;
    repositories?: number;
    last_rejection?: string;
    recent_failures?: { event_key: string; member_id: string; attempts: number; error: string }[];
  };
}

export interface GiteaProject {
  name: string;
  html_url: string;
  default_branch: string;
  protected_branches: string[];
  reviewers: string[];
  managed: boolean;
  problems: string[];
}
export interface GiteaProjectsSnapshot {
  projects: GiteaProject[];
  members: { id: string; name: string; username: string }[];
}
export interface GiteaProjectRequest {
  name: string;
  create: boolean;
  default_branch: string;
  protected_branches: string[];
}

export class RestClient {
  readonly baseUrl: string;
  constructor(baseUrl = "") {
    this.baseUrl = baseUrl;
  }

  async identity(): Promise<WebuiIdentity> {
    return this.get("/identity");
  }

  async initializeIdentity(username: string): Promise<WebuiIdentity> {
    return this.send("POST", "/identity", { username });
  }

  private async get<T>(path: string): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}${path}`, { headers: WEBUI_HEADERS });
    } catch (err) {
      throw new RestError(message("getRequestFailed", { path: path, detail: String(err) }));
    }
    if (!response.ok) {
      throw new RestError(
        message("getRequestStatus", { path: path, status: response.status }),
        response.status,
      );
    }
    return (await response.json()) as T;
  }

  private async send<T>(
    method: "POST" | "PATCH" | "PUT" | "DELETE",
    path: string,
    body?: unknown,
  ): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}${path}`, {
        method,
        headers: {
          ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
          ...WEBUI_HEADERS,
        },
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch (err) {
      throw new RestError(message("writeRequestFailed", { method: method, path: path, detail: String(err) }));
    }
    const data = (await response.json().catch(() => ({}))) as {
      error?: string;
      reason?: string;
    } & T;
    if (!response.ok) {
      throw new RestError(
        data.error ?? message("writeRequestStatus", { method: method, path: path, status: String(response.status) }),
        response.status,
      );
    }
    return data;
  }

  async giteaStatus(): Promise<GiteaStatus> {
    return this.get("/admin/gitea");
  }

  async giteaProjects(): Promise<GiteaProjectsSnapshot> {
    return this.get("/admin/gitea/projects");
  }

  async configureGiteaProject(request: GiteaProjectRequest): Promise<GiteaProject> {
    return this.send("POST", "/admin/gitea/projects", request);
  }

  async setGiteaReviewer(name: string, memberId: string, enabled: boolean): Promise<GiteaProject> {
    return this.send("PUT", `/admin/gitea/projects/${encodeURIComponent(name)}/reviewers/${encodeURIComponent(memberId)}`, { enabled });
  }

  async health(): Promise<ServerHealth> {
    return this.get("/health");
  }

  async config(): Promise<Record<string, unknown>> {
    return this.get("/config");
  }

  async listSessions(): Promise<SessionList> {
    const data = await this.get<SessionList>("/sessions");
    return { sessions: data.sessions ?? [], count: data.count ?? 0 };
  }

  async listAgents(): Promise<AgentSummary[]> {
    const data = await this.get<{ agents?: AgentSummary[] }>("/agents");
    return data.agents ?? [];
  }

  async getAgent(agentId: string): Promise<AgentDetail> {
    return this.get(`/agents/${encodeURIComponent(agentId)}`);
  }

  async listTraces(limit = 100): Promise<Record<string, unknown>[]> {
    const data = await this.get<{ traces?: Record<string, unknown>[] }>(`/traces?limit=${limit}`);
    return data.traces ?? [];
  }

  async getTrace(traceId: string): Promise<Record<string, unknown>> {
    return this.get(`/traces/${encodeURIComponent(traceId)}`);
  }

  async listAgentConfigs(): Promise<Record<string, unknown>[]> {
    const data = await this.get<{ agents?: Record<string, unknown>[] }>("/admin/config/agents");
    return data.agents ?? [];
  }

  async getInbox(limit = 100): Promise<MailItem[]> {
    const data = await this.get<{ mails?: MailItem[] }>(
      `/inbox?limit=${limit}`,
    );
    return data.mails ?? [];
  }

  async getInboxPage(
    options: { before?: string; limit?: number } = {},
  ): Promise<MailPage> {
    const query = new URLSearchParams({ limit: String(options.limit ?? 100) });
    if (options.before) query.set("before", options.before);
    return this.get(`/inbox?${query.toString()}`);
  }

  async getMemberMailPage(
    memberId: string,
    options: { before?: string; limit?: number } = {},
  ): Promise<MailPage> {
    const query = new URLSearchParams({ limit: String(options.limit ?? 100) });
    if (options.before) query.set("before", options.before);
    return this.get(`/members/${encodeURIComponent(memberId)}/mail?${query.toString()}`);
  }

  async setMailRead(
    read: boolean,
    target: { mail_id?: string; thread_id?: string },
  ): Promise<MailReadResult> {
    return this.send("POST", "/inbox/read", { read, ...target });
  }

  async getMemberMail(memberId: string, limit = 100): Promise<MailItem[]> {
    const data = await this.get<{ mails?: MailItem[] }>(
      `/members/${encodeURIComponent(memberId)}/mail?limit=${limit}`,
    );
    return data.mails ?? [];
  }

  async sendMail(msg: SendMailMessage): Promise<MailReceipt> {
    const requestId = msg.request_id ?? crypto.randomUUID();
    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...WEBUI_HEADERS },
        body: JSON.stringify({ ...msg, request_id: requestId }),
      });
    } catch (err) {
      throw new MailSendError(message("unknownDeliveryWithDetail", { requestId: requestId, detail: String(err) }), "submission_unknown", undefined, requestId);
    }
    const data = (await response.json().catch(() => ({}))) as {
      mail_id?: string;
      request_id?: string;
      local_recipients?: string[];
      gateways?: MailReceipt["gateways"];
      message?: string;
      error?: string;
      reason?: string;
    };
    if (!response.ok) {
      throw new MailSendError(
        message("requestDetail", { detail: data.error ?? message("restMessagesReturned", { status: response.status }), requestId }),
        data.reason,
        response.status,
        requestId,
      );
    }
    if (typeof data.mail_id !== "string") {
      throw new MailSendError(message("unknownDelivery", { requestId: requestId }), "submission_unknown", undefined, requestId);
    }
    if (typeof data.request_id !== "string" || typeof data.message !== "string"
        || !Array.isArray(data.local_recipients) || !Array.isArray(data.gateways)) {
      throw new MailSendError(message("unknownDelivery", { requestId: requestId }), "submission_unknown", undefined, requestId);
    }
    return data as MailReceipt;
  }

  async listParticipants(): Promise<ParticipantInfo[]> {
    const data = await this.get<{ participants?: ParticipantInfo[] }>("/participants");
    return data.participants ?? [];
  }

  private async prototypeSend<T>(
    method: "POST" | "PATCH",
    path: string,
    body: unknown,
  ): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}${path}`, {
        method,
        headers: { "Content-Type": "application/json", ...WEBUI_HEADERS },
        body: JSON.stringify(body),
      });
    } catch (err) {
      throw new PrototypeError(
        message("writeRequestFailed", { method: method, path: path, detail: String(err) }),
      );
    }
    const data = (await response.json().catch(() => ({}))) as {
      error?: string;
      reason?: string;
    } & T;
    if (!response.ok) {
      throw new PrototypeError(
        data.error ?? message("writeRequestStatus", { method: method, path: path, status: String(response.status) }),
        data.reason,
        response.status,
      );
    }
    return data;
  }

  async listPrototypes(): Promise<PrototypeSummary[]> {
    const data = await this.get<{ prototypes?: PrototypeSummary[] }>(
      "/admin/prototypes",
    );
    return data.prototypes ?? [];
  }

  async listStaging(): Promise<PrototypeSummary[]> {
    const data = await this.get<{ prototypes?: PrototypeSummary[] }>(
      "/admin/prototypes/staging",
    );
    return data.prototypes ?? [];
  }

  async getPrototype(name: string): Promise<PrototypeDetail> {
    const data = await this.get<{ prototype: PrototypeDetail }>(
      `/admin/prototypes/${encodeURIComponent(name)}`,
    );
    return data.prototype;
  }

  async getStagingPrototype(name: string): Promise<PrototypeDetail> {
    const data = await this.get<{ prototype: PrototypeDetail }>(
      `/admin/prototypes/staging/${encodeURIComponent(name)}`,
    );
    return data.prototype;
  }

  async createPrototype(body: PrototypeCreate): Promise<Record<string, unknown>> {
    return this.prototypeSend("POST", "/admin/prototypes", body);
  }

  async updatePrototype(
    name: string,
    body: PrototypePatch,
  ): Promise<Record<string, unknown>> {
    return this.prototypeSend(
      "PATCH",
      `/admin/prototypes/${encodeURIComponent(name)}`,
      body,
    );
  }

  async updateStagingPrototype(
    name: string,
    body: PrototypePatch,
  ): Promise<Record<string, unknown>> {
    return this.prototypeSend(
      "PATCH",
      `/admin/prototypes/staging/${encodeURIComponent(name)}`,
      body,
    );
  }

  async deletePrototype(name: string): Promise<Record<string, unknown>> {
    return this.send("DELETE", `/admin/prototypes/${encodeURIComponent(name)}`);
  }

  async approvePrototype(name: string): Promise<Record<string, unknown>> {
    return this.send("POST", `/admin/prototypes/staging/${encodeURIComponent(name)}/approve`);
  }

  async rejectPrototype(name: string): Promise<Record<string, unknown>> {
    return this.send("POST", `/admin/prototypes/staging/${encodeURIComponent(name)}/reject`);
  }

  async startArenaRun(name: string, opts: { model?: string } = {}): Promise<ArenaRun> {
    const data = await this.send<{ run: ArenaRun }>(
      "POST",
      `/admin/prototypes/staging/${encodeURIComponent(name)}/arena-runs`,
      opts,
    );
    return data.run;
  }

  async listArenaRuns(): Promise<ArenaRun[]> {
    const data = await this.get<{ runs?: ArenaRun[] }>("/admin/arena-runs");
    return data.runs ?? [];
  }

  async getArenaRun(runId: string): Promise<ArenaRun> {
    const data = await this.get<{ run: ArenaRun }>(
      `/admin/arena-runs/${encodeURIComponent(runId)}`,
    );
    return data.run;
  }

  async getArenaReport(name: string, runId: string): Promise<ArenaRunReport> {
    return this.get(
      `/admin/prototypes/staging/${encodeURIComponent(name)}/arena-runs/${encodeURIComponent(runId)}/report`,
    );
  }

  async getAgentConfig(agentId: string): Promise<AgentConfig> {
    return this.get(`/admin/config/agents/${encodeURIComponent(agentId)}`);
  }

  async createAgent(body: {
    prototype: string;
    name: string;
    model: string;
    params?: Record<string, unknown>;
    persona?: Partial<AgentPersona>;
  }): Promise<Record<string, unknown>> {
    return this.send("POST", "/admin/config/agents", body);
  }

  async updateAgent(
    agentId: string,
    body: {
      persona?: Partial<AgentPersona>;
      llm?: { model_name?: string };
    },
  ): Promise<Record<string, unknown>> {
    return this.send("PATCH", `/admin/config/agents/${encodeURIComponent(agentId)}`, body);
  }

  async terminateAgent(agentId: string): Promise<AgentSchedulingResponse> {
    return this.send("POST", `/admin/agents/${encodeURIComponent(agentId)}/terminate`);
  }

  async wakeAgent(agentId: string): Promise<AgentSchedulingResponse> {
    return this.send("POST", `/admin/agents/${encodeURIComponent(agentId)}/wake`);
  }

  async waitAgent(agentId: string): Promise<AgentSchedulingResponse> {
    return this.send("POST", `/admin/agents/${encodeURIComponent(agentId)}/wait`);
  }

  async sleepAgent(agentId: string, wakeAt: string): Promise<AgentSchedulingResponse> {
    return this.send("POST", `/admin/agents/${encodeURIComponent(agentId)}/sleep`, { wake_at: wakeAt });
  }

  async deleteAgent(agentId: string): Promise<Record<string, unknown>> {
    return this.send("DELETE", `/admin/config/agents/${encodeURIComponent(agentId)}`);
  }

  modelSetupStatus(): Promise<ModelSetupStatus> {
    return this.get("/admin/llm/setup");
  }

  configureModels(body: ModelSetupRequest): Promise<ModelSetupStatus> {
    return this.send("POST", "/admin/llm/setup", body);
  }

  async listLlmModels(): Promise<LlmModelInfo[]> {
    const data = await this.get<{ models?: LlmModelInfo[] }>("/admin/llm/models");
    return data.models ?? [];
  }

  async getMetrics(): Promise<MetricsSnapshot> {
    return this.get("/metrics");
  }

  async getLogs(query: LogQuery = {}): Promise<LogList> {
    const params = new URLSearchParams();
    if (query.level) params.set("level", query.level);
    if (query.agent_id) params.set("agent_id", query.agent_id);
    if (query.trace_id) params.set("trace_id", query.trace_id);
    if (query.before) params.set("before", query.before);
    if (query.limit !== undefined) params.set("limit", String(query.limit));
    const qs = params.toString();
    const data = await this.get<LogList>(`/logs${qs ? `?${qs}` : ""}`);
    return { logs: data.logs ?? [], count: data.count ?? 0 };
  }

  async getAgentLogs(
    agentId: string,
    query: Pick<LogQuery, "before" | "limit"> = {},
  ): Promise<LogList> {
    const params = new URLSearchParams();
    if (query.before) params.set("before", query.before);
    if (query.limit !== undefined) params.set("limit", String(query.limit));
    const qs = params.toString();
    const data = await this.get<LogList>(
      `/agents/${encodeURIComponent(agentId)}/logs${qs ? `?${qs}` : ""}`,
    );
    return { logs: data.logs ?? [], count: data.count ?? 0 };
  }
}

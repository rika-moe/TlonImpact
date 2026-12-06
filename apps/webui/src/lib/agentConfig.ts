import { message, InterfaceError } from "../i18n";
import type { AgentConfig, AgentPersona } from "../client/rest";

export const PERSONA_FIELDS = [
  { key: "identity", name: "IDENTITY.md", description: "identityDescription" },
  { key: "profile", name: "SOUL.md", description: "profileDescription" },
  { key: "behavior", name: "RULES.md", description: "behaviorDescription" },
] as const;

export type AgentUpdate = { persona?: Partial<AgentPersona>; llm?: { model_name: string } };

export function buildAgentUpdate(
  initial: AgentConfig | null,
  persona: AgentPersona,
  modelName: string,
): AgentUpdate {
  if (!initial) throw new InterfaceError(message("configNotLoaded"));
  const model = modelName.trim();
  if (!model && model !== initial.llm.model_name) throw new InterfaceError(message("modelIsRequired"));
  const changed: Partial<AgentPersona> = {};
  for (const { key } of PERSONA_FIELDS) {
    if (persona[key] !== initial.persona[key]) changed[key] = persona[key];
  }
  const update: AgentUpdate = {};
  if (Object.keys(changed).length > 0) update.persona = changed;
  if (model !== initial.llm.model_name) update.llm = { model_name: model };
  return update;
}

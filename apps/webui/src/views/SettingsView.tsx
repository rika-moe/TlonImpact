import { t, formatMessage, errorFeedback, type Feedback } from "../i18n";
import { useCallback, useEffect, useState } from "react";
import type { ReactElement } from "react";
import type { ServerEvent, ViewProps } from "../types";
import "../styles/settings.css";
import { GiteaProjects } from "../components/GiteaProjects";
import { ModelSettings } from "../components/ModelSetup";

function flatten(obj: Record<string, unknown>, prefix = ""): Array<[string, string]> {
  const rows: Array<[string, string]> = [];
  for (const key of Object.keys(obj).sort()) {
    const value = obj[key];
    const path = prefix ? `${prefix}.${key}` : key;
    if (value !== null && typeof value === "object" && !Array.isArray(value)) {
      rows.push(...flatten(value as Record<string, unknown>, path));
    } else {
      rows.push([path, String(value)]);
    }
  }
  return rows;
}

function formatAgentConfig(agent: Record<string, unknown>): string {
  const parts = [agent["id"], agent["name"], agent["prototype"]]
    .filter((v): v is string => typeof v === "string" && v.length > 0);
  return parts.join(" · ");
}

export function SettingsView({ rest, sse }: ViewProps): ReactElement {
  const [config, setConfig] = useState<Record<string, unknown> | null>(null);
  const [agentConfigs, setAgentConfigs] = useState<Record<string, unknown>[]>([]);
  const [configError, setConfigError] = useState<Feedback | null>(null);

  const loadConfig = useCallback(async () => {
    try {
      const [cfg, agents] = await Promise.all([rest.config(), rest.listAgentConfigs()]);
      setConfig(cfg);
      setAgentConfigs(agents);
      setConfigError(null);
    } catch (err) {
      setConfigError(errorFeedback(err));
    }
  }, [rest]);

  useEffect(() => {
    void loadConfig();
  }, [loadConfig]);

  useEffect(() => {
    const onEvent = (ev: ServerEvent): void => {
      if (ev.eventType === "config.updated") void loadConfig();
    };
    sse.on("event", onEvent);
    return () => {
      sse.off("event", onEvent);
    };
  }, [sse, loadConfig]);

  return (
    <section className="settings-view">
      <div className="settings-toolbar">
        <h2 className="tech-label settings-title">{t("settings")}</h2>
        <span className="settings-spacer" />
        <button
          type="button"
          className="btn btn--secondary"
          onClick={() => {
            void loadConfig();
          }}
        >
          {t("refresh")}
        </button>
      </div>

      <ModelSettings rest={rest} />
      <GiteaProjects rest={rest} />
      <div className="settings-grid">
        <div className="panel">
          <h3 className="tech-label settings-section-title">{t("serverConfigGetConfig")}</h3>
          {configError ? (
            <div className="tech-label settings-error">{formatMessage(configError)}</div>
          ) : config === null ? (
            <div className="tech-label settings-dim">{t("loading")}</div>
          ) : (
            flatten(config).map(([key, value]) => (
              <div className="kv-row" key={key}>
                <span className="tech-label">{key}</span>
                <span className="kv-value">{value}</span>
              </div>
            ))
          )}
        </div>
        <div className="panel">
          <h3 className="tech-label settings-section-title">
            {t("memberConfigHeading")}
          </h3>
          {agentConfigs.length === 0 ? (
            <div className="tech-label settings-dim">{t("noMembers")}</div>
          ) : (
            agentConfigs.map((agent, index) => (
              <div className="kv-row" key={String(agent["id"] ?? index)}>
                <span className="kv-value">{formatAgentConfig(agent)}</span>
              </div>
            ))
          )}
        </div>
      </div>

    </section>
  );
}

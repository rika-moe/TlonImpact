import { valueLabel, i18n, t, formatMessage, errorFeedback, type Feedback } from "../i18n";
import { useCallback, useEffect, useState } from "react";
import type { ReactElement } from "react";
import { groupMetrics, summarizeLlmUsage } from "../lib/snapshot";
import type { LlmUsageRow, MetricsSnapshot } from "../lib/snapshot";
import type { ViewProps } from "../types";
import "../styles/metrics.css";

const POLL_INTERVAL_MS = 2_000;

function formatHitRate(rate: number | null): string {
  return rate === null ? "-" : `${(rate * 100).toFixed(1)}%`;
}

function LlmUsageLine({ row, total }: { row: LlmUsageRow; total?: boolean }): ReactElement {
  return (
    <div className={total ? "llm-usage-row llm-usage-total" : "llm-usage-row"}>
      <span className="llm-usage-id">
        {total ? t("total") : `${row.agentId} · ${row.model}`}
      </span>
      <span className="llm-usage-stat">
        {t("prompt")} <b>{row.promptTokens.toLocaleString(i18n.language)}</b>
      </span>
      <span className="llm-usage-stat">
        {t("completion")} <b>{row.completionTokens.toLocaleString(i18n.language)}</b>
      </span>
      <span className="llm-usage-stat">
        {t("cached")} <b>{row.cachedTokens.toLocaleString(i18n.language)}</b>
      </span>
      <span className="llm-usage-stat">
        {t("cacheWrite")} <b>{row.cacheWriteTokens.toLocaleString(i18n.language)}</b>
      </span>
      <span className="llm-usage-stat llm-usage-hit-rate">
        {t("hitRate")} <b>{formatHitRate(row.cacheHitRate)}</b>
      </span>
    </div>
  );
}

export function MetricsView({ rest }: ViewProps): ReactElement {
  const [snapshot, setSnapshot] = useState<MetricsSnapshot | null>(null);
  const [error, setError] = useState<Feedback | null>(null);

  const load = useCallback(async () => {
    try {
      setSnapshot(await rest.getMetrics());
      setError(null);
    } catch (err) {
      setError(errorFeedback(err));
    }
  }, [rest]);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [load]);

  const groups = groupMetrics(snapshot ?? {});
  const llmUsage = summarizeLlmUsage(snapshot ?? {});

  return (
    <section className="metrics-view">
      <div className="metrics-toolbar">
        <h2 className="tech-label metrics-title">{t("metrics")}</h2>
        <span className="tech-label">{t("auto")} {POLL_INTERVAL_MS / 1000}{t("s")}</span>
        {error ? <span className="tech-label metrics-error">{formatMessage(error)}</span> : null}
      </div>
      {llmUsage.rows.length > 0 ? (
        <div className="panel llm-usage-panel">
          <h3 className="tech-label metric-group-title">{t("llmUsage")}</h3>
          <LlmUsageLine row={llmUsage.total} total />
          {llmUsage.rows.map((row) => (
            <LlmUsageLine row={row} key={`${row.agentId}:${row.model}`} />
          ))}
        </div>
      ) : null}
      <div className="metrics-grid">
        {groups.map((group) => (
          <div className="panel metric-group" key={valueLabel(group.name)}>
            <h3 className="tech-label metric-group-title">{valueLabel(group.name)}</h3>
            {group.rows.length === 0 ? (
              <div className="tech-label metric-empty">{t("noData")}</div>
            ) : (
              group.rows.map((row, index) => (
                <div className="metric-row" key={`${row.metric}:${row.attributes}:${index}`}>
                  <div className="metric-head">
                    <span className="metric-name">{row.metric}</span>
                    <span className="metric-value">{row.value}</span>
                  </div>
                  {row.description || row.unit ? (
                    <div className="metric-desc">
                      {row.description}
                      {row.unit ? ` (${row.unit})` : ""}
                    </div>
                  ) : null}
                  <div className="metric-attrs">{row.attributes}</div>
                </div>
              ))
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

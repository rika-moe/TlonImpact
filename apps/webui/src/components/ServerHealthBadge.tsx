import { t } from "../i18n";
import type { ReactElement } from "react";
import type { ServerHealth } from "../client/rest";

export type HealthState = { kind: "ok"; health: ServerHealth } | { kind: "unreachable" } | null;

export function ServerHealthBadge({ state }: { state: HealthState }): ReactElement | null {
  if (state === null) return null;
  if (state.kind === "unreachable") {
    return <span className="badge badge--down">{t("unreachable")}</span>;
  }
  const { version, status } = state.health;
  const running = status === "healthy";
  return (
    <>
      <span className="tech-label">{t("serverV")}{version}</span>
      <span className={`badge badge--${running ? "connected" : "reconnecting"}`}>
        {running ? t("runningLabel") : t("stopped")}
      </span>
    </>
  );
}

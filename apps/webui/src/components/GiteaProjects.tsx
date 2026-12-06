import { valueLabel, t, message, formatMessage, errorFeedback, type Feedback } from "../i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactElement } from "react";
import { RestError } from "../client/rest";
import type { GiteaProjectsSnapshot, GiteaStatus, RestClient } from "../client/rest";

export function GiteaProjects({ rest }: { rest: RestClient }): ReactElement {
  const [snapshot, setSnapshot] = useState<GiteaProjectsSnapshot | null>(null);
  const [status, setStatus] = useState<GiteaStatus | null>(null);
  const [statusError, setStatusError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Feedback | null>(null);
  const locked = useRef(false);
  const [selected, setSelected] = useState("");
  const [name, setName] = useState("");
  const [branch, setBranch] = useState("main");
  const [patterns, setPatterns] = useState("develop, release/**");

  const refresh = useCallback(async (write?: () => Promise<unknown>): Promise<void> => {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError(null);
    try {
      if (write) await write();
      const [projects, service] = await Promise.allSettled([rest.giteaProjects(), rest.giteaStatus()]);
      setStatus(service.status === "fulfilled" ? service.value : null);
      setStatusError(service.status === "rejected");
      if (projects.status === "rejected") throw projects.reason;
      setSnapshot(projects.value);
    } catch (err) {
      setSnapshot(null);
      setError(err instanceof RestError && err.status === 503
        ? message("giteaUnavailable")
        : err instanceof RestError && typeof err.feedback !== "string"
          ? message("projectRequestFailed")
          : errorFeedback(err));
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }, [rest]);

  useEffect(() => { void refresh(); }, [refresh]);

  const choose = (value: string): void => {
    setSelected(value);
    const project = snapshot?.projects.find((item) => item.name === value);
    setName(project?.name ?? "");
    setBranch(project?.default_branch ?? "main");
    setPatterns(project?.managed ? project.protected_branches.filter((item) => item !== project.default_branch).join(", ") : "develop, release/**");
  };

  return (
    <section className="panel gitea-projects" aria-labelledby="gitea-projects-title">
      <div className="settings-toolbar">
        <h3 id="gitea-projects-title" className="tech-label settings-section-title">{t("projectsHeading")}</h3>
        <button type="button" className="btn btn--secondary" disabled={busy} onClick={() => { void refresh(); }}>{t("refreshStatus")}</button>
      </div>
      <p>{t("reviewerPermissionsHint")}</p>
      <p>{t("upstreamProtectionHint")}</p>
      <section aria-label={t("giteaNotificationStatus")}>
        <h4>{t("discussionNotifications")}</h4>
        {statusError ? <p className="settings-error">{t("notificationStatusFailed")}</p>
          : status === null ? <p className="settings-dim">{t("loadingNotificationStatus")}</p>
            : !status.webhooks ? <p className="settings-dim">{t("bridgeUnconfigured")}</p>
              : <>
                <p>{t("status")}{valueLabel(status.webhooks.state ?? "")} · {status.webhooks.message}</p>
                <p>{t("pending")}{status.webhooks.pending ?? 0} {t("failedPendingRetry")}{status.webhooks.failed ?? 0} {t("noMatchingRecipient")}{status.webhooks.unrouted ?? 0} {t("connectedRepositories")}{status.webhooks.repositories ?? 0}</p>
                {status.webhooks.last_rejection && <p className="settings-error">{t("lastRejection")}{status.webhooks.last_rejection}</p>}
                {!!status.webhooks.recent_failures?.length && <ul className="settings-error">{status.webhooks.recent_failures.map((failure) => <li key={`${failure.event_key}/${failure.member_id}`}>{failure.member_id} {t("attempts")} {failure.attempts} {t("error")}{failure.error}</li>)}</ul>}
              </>}
        <small className="settings-dim">{t("notificationMailHint")}</small>
      </section>
      {error && <p role="alert" className="settings-error">{formatMessage(error)}</p>}
      {busy && <p role="status" className="settings-dim">{t("loadingOrSavingProjectStatus")}</p>}
      {snapshot && <>
        <form className="settings-form" onSubmit={(event) => {
          event.preventDefault();
          const request = { name: name.trim(), create: !selected, default_branch: branch.trim(), protected_branches: [...new Set([branch.trim(), ...patterns.split(/[\n,]+/).map((item) => item.trim()).filter(Boolean)])] };
          void refresh(() => rest.configureGiteaProject(request));
        }}>
          <label className="settings-field">{t("projectAction")}
            <select disabled={busy} value={selected} onChange={(event) => { choose(event.target.value); }}>
              <option value="">{t("createPrivateProject")}</option>
              {snapshot.projects.map((project) => <option key={project.name} value={project.name}>{project.name} · {project.managed ? t("updateBranchProtection") : t("enableManagement")}</option>)}
            </select>
          </label>
          <label className="settings-field">{t("projectName")}<input required disabled={busy || !!selected} value={name} onChange={(event) => { setName(event.target.value); }} /></label>
          <label className="settings-field">{t("defaultBranch")}<input required disabled={busy || !!selected} value={branch} onChange={(event) => { setBranch(event.target.value); }} /></label>
          <label className="settings-field">{t("additionalProtectedBranches")}<input disabled={busy} value={patterns} onChange={(event) => { setPatterns(event.target.value); }} placeholder="develop, release/**" /></label>
          <small className="settings-dim">{t("branchPatternsHint")}</small>
          <button type="submit" className="btn" disabled={busy}>{selected ? t("saveRules") : t("createPrivateProject")}</button>
        </form>
        {snapshot.projects.length === 0 && <p className="settings-dim">{t("noProjectsYet")}</p>}
        <div className="gitea-project-list">
          {snapshot.projects.map((project) => <article className="gitea-project" key={project.name}>
            <h4>{/^https?:\/\//.test(project.html_url) ? <a href={project.html_url} target="_blank" rel="noreferrer">{project.name}</a> : project.name} · {project.managed ? t("managed") : t("unmanaged")}</h4>
            {project.problems.length > 0 && <ul className="settings-error">{project.problems.map((problem) => <li key={problem}>{problem}</li>)}</ul>}
            {project.managed ? <>
              <p>{t("defaultBranchLabel")}{project.default_branch} {t("upstreamProtectionRules")}{project.protected_branches.join(", ")}</p>
              <p>{t("reviewers")}{project.reviewers.join(", ") || t("none")}</p>
              {snapshot.members.map((member) => <label className="gitea-reviewer" key={member.id}>
                <input type="checkbox" aria-label={t("mergePermission", { project: project.name, member: member.name })} disabled={busy || project.problems.length > 0} checked={project.reviewers.includes(member.username)} onChange={(event) => {
                  const enabled = event.target.checked;
                  void refresh(() => rest.setGiteaReviewer(project.name, member.id, enabled));
                }} />
                <span>{member.name} <small>({member.username})</small> {t("canMergePullRequests")}</span>
              </label>)}
            </> : <p className="settings-dim">{t("grantPermissionHint")}</p>}
          </article>)}
        </div>
      </>}
    </section>
  );
}

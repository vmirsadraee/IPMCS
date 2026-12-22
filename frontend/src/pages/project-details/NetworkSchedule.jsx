import { useEffect, useMemo, useState } from "react";
import { visibleRows } from "./utils";

const API = "http://127.0.0.1:8000/api";

async function readResponse(response) {
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${response.status}`);
  }
  return data;
}

async function fetchNetwork(projectId, signal) {
  return readResponse(await fetch(`${API}/projects/${projectId}/network-schedule`, { signal }));
}

function NetworkDay({ row, field }) {
  return (
    <td>
      <span dir="ltr">{row[`${field}_day`]}</span>
      {row[`${field}_date`] && <small dir="ltr">{row[`${field}_date`]}</small>}
    </td>
  );
}

export default function NetworkSchedule({ t, tasks, projectId, expandedTasks, toggleTask, onChanged }) {
  const [network, setNetwork] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ predecessor: "", successor: "", type: "FS", lag: "0" });

  useEffect(() => {
    const controller = new AbortController();
    fetchNetwork(projectId, controller.signal).then(data => {
      if (!controller.signal.aborted) setNetwork(data);
    }).catch(err => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, [projectId]);

  const allRows = useMemo(() => visibleRows(tasks), [tasks]);
  const rows = useMemo(() => visibleRows(tasks, expandedTasks), [tasks, expandedTasks]);
  const byId = useMemo(() => new Map(allRows.map(({ task }) => [task.id, task])), [allRows]);
  const projections = useMemo(() => new Map((network?.activities ?? []).map(row => [row.task_id, row])), [network]);
  const criticalLinks = new Set(network?.critical_dependency_ids ?? []);
  const links = network?.dependencies ?? [];
  const linksById = new Map(links.map(link => [link.id, link]));
  const taskName = id => {
    const task = byId.get(id);
    return task ? `${task.code} · ${task.name}` : `#${id}`;
  };
  const predecessor = byId.get(Number(form.predecessor));
  const successor = byId.get(Number(form.successor));
  const summaryRelation = form.type !== "FS" && Boolean(predecessor?.children?.length || successor?.children?.length);
  const validLag = form.lag !== "" && Number.isSafeInteger(Number(form.lag)) && Number(form.lag) >= 0;
  const canAdd = Boolean(predecessor && successor && predecessor.id !== successor.id && validLag && !summaryRelation);

  async function recalculate() {
    setBusy(true);
    setError("");
    try {
      setNetwork(await fetchNetwork(projectId));
    } catch (err) {
      setNetwork(null);
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function changeLink(path, method, body) {
    setBusy(true);
    setError("");
    let saved = false;
    try {
      await readResponse(await fetch(`${API}${path}`, {
        method, ...(body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
      }));
      saved = true;
      if (method === "POST") setForm(previous => ({ ...previous, successor: "" }));
      setNetwork(await fetchNetwork(projectId));
      if (onChanged) await onChanged();
    } catch (err) {
      if (saved) {
        setNetwork(null);
        setError(`${t("networkSavedRefreshFailed")} ${err.message}`);
      } else {
        setError(err.message);
      }
    } finally {
      setBusy(false);
    }
  }

  function addLink(event) {
    event.preventDefault();
    if (!canAdd || busy || !network) return;
    changeLink("/task-dependencies", "POST", {
      predecessor_task_id: predecessor.id,
      successor_task_id: successor.id,
      dependency_type: form.type,
      lag_days: Number(form.lag),
    });
  }

  const updateForm = event => {
    const { name, value } = event.target;
    setForm(previous => ({ ...previous, [name]: value }));
  };

  function issueText(issue) {
    const link = linksById.get(issue.dependency_id);
    const context = issue.task_id != null ? taskName(issue.task_id)
      : link ? `${taskName(link.predecessor_task_id)} → ${taskName(link.successor_task_id)} (${link.dependency_type})` : "";
    return context ? `${context}: ${t(`networkIssue_${issue.code}`)}` : t(`networkIssue_${issue.code}`);
  }

  return (
    <div className="network-schedule">
      <div className="network-toolbar">
        <p className="schedule-note">{t("networkPreviewNote")}</p>
        <button type="button" className="project-primary-button" disabled={busy} onClick={recalculate}>
          {busy ? t("saving") : t("networkCalculate")}
        </button>
      </div>
      {error && <p className="task-edit-error" role="alert">{error}</p>}
      {!network && !error && <p role="status">{t("networkLoading")}</p>}

      {network && <>
        <div className="network-summary" aria-live="polite">
          <div><small>{t("networkDuration")}</small><strong>{network.duration ?? "—"}</strong></div>
          <div><small>{t("networkFinish")}</small><strong dir="ltr">{network.finish_date ?? "—"}</strong></div>
          <div><small>{t("networkCriticalCount")}</small><strong>{network.status === "ready" ? network.activities.filter(row => row.critical === true).length : "—"}</strong></div>
          <div><small>{t("scheduleReference")}</small><strong dir="ltr">{network.reference_date ?? "—"}</strong></div>
        </div>
        {network.issues.length > 0 && (
          <section className="network-issues" role="status">
            <strong>{t("networkBlocked")}</strong>
            <ul>{network.issues.map((issue, index) => <li key={index}>{issueText(issue)}</li>)}</ul>
          </section>
        )}
        {network.warnings.length > 0 && (
          <ul className="network-notes">{network.warnings.map((issue, index) => <li key={index}>{issueText(issue)}</li>)}</ul>
        )}
        {network.status === "empty" && <div className="schedule-empty">{t("scheduleEmpty")}</div>}
        {network.status === "ready" && (
          <div className="schedule-table-scroll" role="region" aria-label={t("networkCPM")} tabIndex={0}>
            <table className="schedule-table network-result-table">
              <thead><tr>{["scheduleActivity", "scheduleDuration", "networkES", "networkEF", "networkLS", "networkLF", "networkFloat", "networkCritical"].map(key => (
                <th scope="col" key={key}>{t(key)}</th>
              ))}</tr></thead>
              <tbody>{rows.map(({ task, depth }) => {
                const row = projections.get(task.id);
                if (!row) return null;
                const summary = Boolean(task.children?.length);
                const expanded = expandedTasks.has(task.id);
                return (
                  <tr key={task.id} className={summary ? "schedule-summary-row" : row.critical ? "network-critical-row" : undefined}>
                    <th scope="row">
                      <div className="schedule-activity" style={{ paddingInlineStart: Math.min(depth, 7) * 12 }}>
                        {summary ? <button className="schedule-toggle" type="button" aria-expanded={expanded}
                          aria-label={`${t(expanded ? "scheduleCollapse" : "scheduleExpand")} ${task.name}`}
                          onClick={() => toggleTask(task.id)}>{expanded ? "−" : "+"}</button>
                          : <span className="schedule-toggle-spacer" aria-hidden="true" />}
                        <div className="schedule-activity-label">
                          <strong>{task.name}</strong>
                          <small><bdi>{task.code}</bdi>{summary && <> · {t("scheduleSummary")}</>}</small>
                          {row.critical && <small className="network-critical-text">{t("networkCritical")}</small>}
                        </div>
                      </div>
                    </th>
                    <td>{row.duration}{row.duration_source === "dates" && <small>{t("networkFromDates")}</small>}</td>
                    {["early_start", "early_finish", "late_start", "late_finish"].map(field => <NetworkDay key={field} {...{row, field}} />)}
                    <td>{row.total_float ?? "—"}</td>
                    <td>{summary ? (row.contains_critical ? t("networkContainsCritical") : "—")
                      : row.critical ? <strong className="network-critical-text">{t("networkCritical")}</strong> : "—"}</td>
                  </tr>
                );
              })}</tbody>
            </table>
          </div>
        )}
        {network.status === "ready" && <p className="schedule-note">{t("networkResultNote")}</p>}

        <div className="network-link-section">
          <h4>{t("networkDependencies")}</h4>
          <p className="schedule-note">{t("networkSummaryRule")}</p>
          <form onSubmit={addLink} className="network-link-form">
            {["predecessor", "successor"].map(field => (
              <label key={field}><span>{t(field === "predecessor" ? "networkPredecessor" : "networkSuccessor")}</span>
                <select name={field} value={form[field]} onChange={updateForm} required disabled={busy}>
                  <option value="">{t("networkSelectTask")}</option>
                  {allRows.map(({ task, depth }) => <option key={task.id} value={task.id}>
                    {"  ".repeat(Math.min(depth, 7))}{taskName(task.id)}
                  </option>)}
                </select>
              </label>
            ))}
            <label><span>{t("networkRelation")}</span><select name="type" value={form.type} onChange={updateForm} disabled={busy}>
              {["FS", "SS", "FF", "SF"].map(type => <option key={type} value={type}>{type}</option>)}
            </select></label>
            <label><span>{t("networkLag")}</span><input name="lag" type="number" min="0" step="1" value={form.lag} onChange={updateForm} disabled={busy} required /></label>
            <button type="submit" className="project-primary-button" disabled={busy || !canAdd}>{t("networkAddLink")}</button>
          </form>
          {summaryRelation && <p className="cell-progress-message">{t("networkIssue_unsupported_summary_relation")}</p>}
          {links.length > 0 ? (
            <div className="schedule-table-scroll network-link-table" tabIndex={0} role="region" aria-label={t("networkDependencies")}>
              <table className="schedule-table">
                <thead><tr>{["networkPredecessor", "networkRelation", "networkSuccessor", "networkLag", "networkCritical", "networkManage"].map(key => <th key={key} scope="col">{t(key)}</th>)}</tr></thead>
                <tbody>{links.map(link => <tr key={link.id}>
                  <th scope="row">{taskName(link.predecessor_task_id)}</th>
                  <td>{link.dependency_type}</td><td>{taskName(link.successor_task_id)}</td><td>{link.lag_days}</td>
                  <td>{criticalLinks.has(link.id) ? <strong className="network-critical-text">{t("networkDriving")}</strong> : "—"}</td>
                  <td><button type="button" className="network-remove" disabled={busy || !byId.has(link.predecessor_task_id) || !byId.has(link.successor_task_id)}
                    onClick={() => { if (window.confirm(t("networkDeleteConfirm"))) changeLink(`/task-dependencies/${link.id}`, "DELETE"); }}>{t("networkRemove")}</button></td>
                </tr>)}</tbody>
              </table>
            </div>
          ) : <p className="schedule-note">{t("networkNoLinks")}</p>}
        </div>
      </>}
    </div>
  );
}

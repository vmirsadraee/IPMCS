import { useProjectPermissions } from "../../context/projectPermissions.js";
import { apiFetch } from "../../context/authContext.js";
import { useEffect, useState } from "react";
import { readScheduleResponse, SCHEDULE_API } from "./utils";
import "./BaselineSchedule.css";

const endpoint = projectId => `${SCHEDULE_API}/projects/${projectId}/schedule-baselines`;
const sourceLabel = (t, source) => t(source === "network" ? "networkCPM" : "networkRecorded");
const display = value => value == null ? "—" : value;
const variance = value => value == null ? "—" : value > 0 ? `+${value}` : String(value);

function Issues({ t, items, names, links, blocked = false }) {
  if (!items?.length) return null;
  const byLink = new Map((links ?? []).map(link => [link.id, link]));
  return <div className={blocked ? "network-issues" : "baseline-warnings"} role={blocked ? "alert" : undefined}>
    <strong>{t(blocked ? "baselineBlocked" : "baselineWarnings")}</strong>
    <ul>{items.map((item, index) => {
      const key = `baselineIssue_${item.code}`;
      const label = t(key) === key ? t(`networkIssue_${item.code}`) : t(key);
      const link = byLink.get(item.dependency_id);
      const context = item.task_id != null ? names[item.task_id] ?? `#${item.task_id}` :
        link ? `${names[link.predecessor_task_id] ?? link.predecessor_task_id} → ${names[link.successor_task_id] ?? link.successor_task_id}` : "";
      return <li key={index}>{context ? <><bdi>{context}</bdi>: </> : null}{label}</li>;
    })}</ul>
  </div>;
}

function SnapshotTable({ t, snapshot, comparison }) {
  const [collapsed, setCollapsed] = useState(new Set());
  const byId = new Map((comparison?.rows ?? []).map(row => [row.task_id, row]));
  const names = Object.fromEntries(snapshot.activities.map(row => [row.task_id, `${row.code} · ${row.name}`]));
  const visible = [];
  let hiddenDepth = null;
  for (const row of snapshot.activities) {
    if (hiddenDepth != null && row.depth > hiddenDepth) continue;
    hiddenDepth = null;
    visible.push(row);
    if (collapsed.has(row.task_id)) hiddenDepth = row.depth;
  }
  const headers = comparison
    ? ["scheduleActivity", "baselineFinish", "baselineCurrentFinish", "baselinePlanVariance",
      "scheduleActualFinish", "baselineActualVariance", "baselineComparisonStatus",
      "baselineStart", "baselineCurrentStart", "scheduleDuration", "baselineWeight"]
    : ["scheduleActivity", "baselineWeight", "baselineStart", "baselineFinish", "scheduleDuration"];
  return <>
    <div className="baseline-summary">
      <div><small>{t("baselineSource")}</small><strong>{sourceLabel(t, snapshot.source)}</strong></div>
      <div><small>{t("scheduleReference")}</small><strong><bdi>{snapshot.reference_date}</bdi></strong></div>
      <div><small>{t("baselineStart")}</small><strong><bdi>{snapshot.planned_start}</bdi></strong></div>
      <div><small>{t("baselineFinish")}</small><strong><bdi>{snapshot.planned_finish}</bdi></strong></div>
      <div><small>{t("scheduleDuration")}</small><strong>{snapshot.duration}</strong></div>
      <div><small>{t("baselineCells")}</small><strong>{snapshot.activities.length}</strong></div>
    </div>
    <div className="baseline-actions">
      <button type="button" onClick={() => setCollapsed(new Set())}>{t("baselineExpandAll")}</button>
      <button type="button" onClick={() => setCollapsed(new Set(snapshot.activities.filter(row => row.composite).map(row => row.task_id)))}>{t("baselineCollapseAll")}</button>
    </div>
    <div className="schedule-table-scroll" tabIndex={0} role="region" aria-label={t("baselineTable")}>
      <table className="schedule-table baseline-table">
        <thead><tr>{headers.map(key => <th key={key}>{t(key)}</th>)}</tr></thead>
        <tbody>{visible.map(row => {
          const current = byId.get(row.task_id);
          return <tr key={row.task_id} className={row.composite ? "schedule-summary-row" : undefined}>
            <td><div className="baseline-cell-name" style={{paddingInlineStart: Math.min(7, row.depth) * 13}}>
              {row.composite ? <button className="schedule-toggle" type="button"
                aria-expanded={!collapsed.has(row.task_id)} aria-label={`${t(collapsed.has(row.task_id) ? "scheduleExpand" : "scheduleCollapse")} ${row.name}`}
                onClick={() => setCollapsed(old => {
                  const next = new Set(old);
                  if (next.has(row.task_id)) next.delete(row.task_id); else next.add(row.task_id);
                  return next;
                })}>{collapsed.has(row.task_id) ? "+" : "−"}</button> : <span className="schedule-toggle-spacer" />}
              <div><strong>{row.name}</strong><small><bdi>{row.code}</bdi>{row.critical ? <> · <span className="network-critical-text">{t("networkCritical")}</span></> : row.contains_critical ? <> · {t("networkContainsCritical")}</> : null}</small></div>
            </div></td>
            {comparison ? <>
              <td><bdi>{row.planned_finish}</bdi></td>
              <td><bdi>{display(current?.current_planned_finish)}</bdi></td>
              <td className={current?.planned_finish_variance > 0 ? "baseline-late" : current?.planned_finish_variance < 0 ? "baseline-early" : undefined}><bdi>{variance(current?.planned_finish_variance)}</bdi></td>
              <td><bdi>{display(current?.actual_finish)}</bdi></td>
              <td className={current?.actual_finish_variance > 0 ? "baseline-late" : current?.actual_finish_variance < 0 ? "baseline-early" : undefined}><bdi>{variance(current?.actual_finish_variance)}</bdi></td>
              <td>
                {current ? t(`baselineStatus_${current.status}`) : "—"}
                {current?.current_name && (current.current_name !== row.name || current.current_code !== row.code) && <small><bdi>{current.current_code} · {current.current_name}</bdi></small>}
                {current?.status === "matched" && current.current_plan_status !== "complete" && <small>{t("baselineCurrentIncomplete")}</small>}
                {current?.actual_status === "invalid" && <small>{t("scheduleInvalidActual")}</small>}
              </td>
              <td><bdi>{row.planned_start}</bdi><small><bdi>{t("scheduleStartDay")}: {row.start_day}</bdi></small></td>
              <td><bdi>{display(current?.current_planned_start)}</bdi></td>
              <td>{row.duration}</td>
              <td><bdi>{row.include_in_progress ? `${row.weight}%` : t("baselineExcluded")}</bdi></td>
            </> : <>
              <td><bdi>{row.include_in_progress ? `${row.weight}%` : t("baselineExcluded")}</bdi></td>
              <td><bdi>{row.planned_start}</bdi><small><bdi>{t("scheduleStartDay")}: {row.start_day}</bdi></small></td>
              <td><bdi>{row.planned_finish}</bdi><small><bdi>{t("scheduleFinishDay")}: {row.finish_day}</bdi></small></td>
              <td>{row.duration}</td>
            </>}
          </tr>;
        })}</tbody>
      </table>
    </div>
    {comparison?.new_tasks.length > 0 && <div className="baseline-warnings">
      <strong>{t("baselineNewTasks")} ({comparison.new_tasks.length})</strong>
      <ul>{comparison.new_tasks.map(row => <li key={row.task_id}><bdi>{row.code} · {row.name}</bdi></li>)}</ul>
    </div>}
    <details className="baseline-links"><summary>{t("baselineFrozenLinks")} ({snapshot.dependencies.length})</summary>
      {snapshot.dependencies.length ? <ul>{snapshot.dependencies.map(link => <li key={link.id}><bdi>{names[link.predecessor_task_id]} → {names[link.successor_task_id]} · {link.dependency_type} +{link.lag_days}</bdi></li>)}</ul> : <p>{t("networkNoLinks")}</p>}
    </details>
  </>;
}

export default function BaselineSchedule({ projectId, t }) {
  const {approve}=useProjectPermissions();
  const url = endpoint(projectId);
  const [versions, setVersions] = useState(null);
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [detailError, setDetailError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [source, setSource] = useState("recorded");
  const [review, setReview] = useState(null);
  const [title, setTitle] = useState("");
  const [reason, setReason] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const [busy, setBusy] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    apiFetch(url, { signal: controller.signal }).then(readScheduleResponse).then(rows => {
      if (!controller.signal.aborted) {
        setVersions(rows);
        setSelected(old => rows.some(row => row.version === old) ? old : rows[0]?.version ?? null);
        setLoadError("");
      }
    }).catch(error => { if (!controller.signal.aborted) setLoadError(error.message); });
    return () => controller.abort();
  }, [url, refresh]);

  useEffect(() => {
    if (selected == null) return;
    const controller = new AbortController();
    apiFetch(`${url}/${selected}`, { signal: controller.signal }).then(readScheduleResponse).then(data => {
      if (!controller.signal.aborted) { setDetail(data); setDetailError(""); }
    }).catch(error => { if (!controller.signal.aborted) setDetailError(error.message); });
    return () => controller.abort();
  }, [url, selected, refresh]);

  async function preview() {
    setBusy("preview"); setReview(null); setAcknowledged(false); setActionError(""); setNotice("");
    try {
      setReview(await readScheduleResponse(await apiFetch(`${url}/preview?source=${source}`)));
    } catch (error) {
      setActionError(error.message);
    } finally { setBusy(""); }
  }

  async function accept(event) {
    event.preventDefault();
    if (review?.status !== "ready" || !acknowledged || !title.trim() || !reason.trim() || busy) return;
    setBusy("accept"); setActionError(""); setNotice("");
    try {
      const row = await readScheduleResponse(await apiFetch(url, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({source, title: title.trim(), reason: reason.trim(),
          expected_digest: review.digest, expected_latest_version: review.latest_version}),
      }));
      setVersions(old => [row, ...(old ?? []).filter(item => item.version !== row.version)]);
      setSelected(row.version); setDetail(null); setDetailError("");
      setReview(null); setAcknowledged(false); setTitle(""); setReason("");
      setNotice(`${t("baselineSaved")} V${row.version}`);
      setRefresh(value => value + 1);
    } catch (error) {
      setActionError(error.message); setReview(null); setAcknowledged(false);
    } finally { setBusy(""); }
  }

  const saved = detail?.version === selected ? detail : null;
  const savedNames = Object.fromEntries((saved?.snapshot.activities ?? []).map(row => [row.task_id, `${row.code} · ${row.name}`]));
  return <div className="baseline-schedule">
    <p className="schedule-note">{t("baselinePurpose")}</p>
    <div className="baseline-card">
      <h3>{t("baselineHistory")}</h3>
      <div className="baseline-actions">
        <label>{t("baselineVersion")}
          <select value={selected ?? ""} onChange={event => {
            setSelected(Number(event.target.value)); setDetail(null); setDetailError("");
          }} disabled={!versions?.length || busy === "accept"}>
            {!versions?.length && <option value="">{t("baselineNone")}</option>}
            {versions?.map(row => <option key={row.version} value={row.version}>V{row.version} · {row.title}</option>)}
          </select>
        </label>
        <button type="button" onClick={() => {setDetail(null); setDetailError(""); setRefresh(value => value + 1);}}>{t("baselineRefresh")}</button>
      </div>
      {loadError && <p className="network-issues" role="alert">{loadError}</p>}
      {versions == null && !loadError && <p role="status">{t("networkLoading")}</p>}
      {versions?.length === 0 && <p className="schedule-note">{t("baselineNone")}</p>}
      {detailError && <p className="network-issues" role="alert">{detailError}</p>}
      {selected != null && !saved && !detailError && <p role="status">{t("networkLoading")}</p>}
      {saved && <>
        <div className="baseline-record">
          <strong>V{saved.version} · {saved.title}</strong>
          <small><bdi>{saved.accepted_at.slice(0, 19).replace("T", " ")} UTC</bdi></small>
          <p>{saved.reason}</p>
        </div>
        <p className="schedule-note">{t("baselineCompareNote")} {t("baselineScrollNote")}</p>
        {saved.reference_changed && <p className="baseline-warnings">{t("baselineReferenceChanged")}</p>}
        {saved.comparison.status !== "ready" && <p className="network-issues">{t("networkIssue_invalid_hierarchy")}</p>}
        <SnapshotTable key={saved.version} t={t} snapshot={saved.snapshot} comparison={saved.comparison.status === "ready" ? saved.comparison : null} />
        <Issues t={t} items={saved.snapshot.warnings} names={savedNames} links={saved.snapshot.dependencies} />
      </>}
    </div>
    <div className="baseline-card">
      <h3>{t("baselineCreate")}</h3>
      <p className="schedule-note">{t("baselineReviewNote")}</p>
      <div className="baseline-actions">
        <label>{t("baselineSource")}
          <select value={source} disabled={Boolean(busy)} onChange={event => {
            setSource(event.target.value); setReview(null); setAcknowledged(false); setActionError("");
          }}>
            <option value="recorded">{t("networkRecorded")}</option>
            <option value="network">{t("networkCPM")}</option>
          </select>
        </label>
        <button type="button" className="baseline-primary" disabled={Boolean(busy)} onClick={preview}>{t("baselinePreview")}</button>
      </div>
      {notice && <p role="status" className="baseline-success">{notice}</p>}
      {busy === "preview" && <p role="status">{t("networkLoading")}</p>}
      {actionError && <p className="network-issues" role="alert">{actionError}</p>}
      {review && <>
        <Issues t={t} items={review.issues} names={review.task_names} links={review.dependencies} blocked />
        <Issues t={t} items={review.warnings} names={review.task_names} links={review.dependencies} />
        {review.status === "ready" && <>
          <h4>{t("baselineCandidate")} · V{review.latest_version + 1}</h4>
          <SnapshotTable key={review.digest} t={t} snapshot={review.snapshot} />
          {approve?<form className="baseline-form" onSubmit={accept}>
            <label>{t("baselineTitle")}<input required maxLength={200} disabled={Boolean(busy)} value={title} onChange={event => setTitle(event.target.value)} /></label>
            <label>{t("baselineReason")}<textarea required maxLength={2000} rows={3} disabled={Boolean(busy)} value={reason} onChange={event => setReason(event.target.value)} /></label>
            <label className="baseline-confirm"><input type="checkbox" checked={acknowledged} disabled={Boolean(busy)} onChange={event => setAcknowledged(event.target.checked)} />{t("baselineAcknowledge")}</label>
            <button type="submit" className="baseline-primary" disabled={Boolean(busy) || !acknowledged || !title.trim() || !reason.trim()}>{t("baselineAccept")}</button>
          </form>:<p className="access-note">{t("accessApprovalRequired")}</p>}
        </>}
      </>}
    </div>
  </div>;
}

import { apiFetch } from "../../context/authContext.js";
import { useEffect, useMemo, useRef, useState } from "react";
import { readScheduleResponse, SCHEDULE_API } from "./utils";
import { scenarioInputs, forecastVersion } from "./workspaceModel";
import "./ForecastSchedule.css";
import "./CellularVariance.css";

const endpoint = id => `${SCHEDULE_API}/projects/${id}`;
const signed = value => value == null ? "—" : `${value > 0 ? "+" : ""}${value}`;
const estimateIssues = new Set(["remaining_required", "release_required", "missing_duration", "invalid_duration"]);
const networkIssues = new Set(["invalid_hierarchy", "empty_summary", "invalid_duration", "missing_duration",
  "invalid_dependency", "unsupported_summary_relation", "network_cycle", "stored_plan_conflict", "calendar_overflow"]);


async function preview(projectId, version, inputs, signal, projectRelease = "", analyze = false) {
  return readScheduleResponse(await apiFetch(`${endpoint(projectId)}/schedule-forecast`, {
    method: "POST", headers: { "Content-Type": "application/json" }, signal,
    body: JSON.stringify({ baseline_version: version ? Number(version) : null, project_not_before: projectRelease || null, inputs, analyze_sensitivity: analyze }),
  }));
}

function Diagnostics({ t, items, result, warning = false }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  const byId = new Map(result.activities.map(row => [row.task_id, row]));
  const links = new Map(result.dependencies.map(row => [row.id, row]));
  const name = id => byId.has(id) ? `${byId.get(id).code} · ${byId.get(id).name}` : `#${id}`;
  return <section className={warning ? "forecast-warning" : "network-issues"} role="status">
    <strong>{t(warning ? "baselineWarnings" : "forecastBlocked")} ({items.length})</strong>
    <ul>{(all ? items : items.slice(0, 12)).map((item, index) => {
      const link = links.get(item.dependency_id);
      const context = link ? `${name(link.predecessor_task_id)} → ${name(link.successor_task_id)} (${link.dependency_type} +${link.lag_days})`
        : item.task_id != null ? name(item.task_id) : "";
      const key = `${networkIssues.has(item.code) ? "networkIssue" : "forecastIssue"}_${item.code}`;
      return <li key={index}>{context && <><bdi>{context}</bdi>: </>}{t(key)}</li>;
    })}</ul>
    {items.length > 12 && <button className="forecast-secondary" type="button" onClick={() => setAll(old => !old)}>
      {t(all ? "forecastShowFewer" : "forecastShowAll")}
    </button>}
  </section>;
}

function Sensitivity({ t, result }) {
  const analysis = result.sensitivity;
  if (analysis?.status !== "ready") return null;
  const byId = new Map(result.activities.map(row => [row.task_id, row]));
  return <section className="variance-sensitivity">
    <h3>{t("varianceSensitivity")}</h3>
    <p className="schedule-note">{t("varianceSensitivityNote")}</p>
    {analysis.total_tests > analysis.rows.length && <p className="forecast-warning">
      {t("varianceSensitivityLimit")} ({analysis.rows.length} / {analysis.total_tests})
    </p>}
    {!analysis.rows.length ? <p className="schedule-note">{t("varianceSensitivityEmpty")}</p> :
      <div className="schedule-table-scroll" tabIndex={0} role="region" aria-label={t("varianceSensitivity")}>
        <table className="schedule-table">
          <thead><tr>{["scheduleActivity","varianceAssumption","varianceOriginal","varianceAlternative","forecastFinish","varianceTimeGain"].map(key => <th key={key} scope="col">{t(key)}</th>)}</tr></thead>
          <tbody>{analysis.rows.map(row => {
            const cell = byId.get(row.task_id);
            return <tr key={`${row.task_id}-${row.kind}`}>
              <th scope="row"><bdi>{cell ? `${cell.code} · ${cell.name}` : t("varianceProject")}</bdi></th>
              <td>{t(row.kind === "remaining" ? "forecastRemaining" : "forecastNotBefore")}</td>
              <td><bdi>{row.from}</bdi></td><td><bdi>{row.to}</bdi></td>
              <td><bdi>{row.finish ?? "—"}</bdi>{row.status !== "ready" && <small>{t("varianceAlternativeBlocked")}</small>}</td>
              <td className={row.gain_calendar_days > 0 ? "variance-ahead" : row.gain_calendar_days < 0 ? "variance-behind" : undefined}><bdi>{signed(row.gain_calendar_days)}</bdi></td>
            </tr>;
          })}</tbody>
        </table>
      </div>}
  </section>;
}

export default function ForecastSchedule({ projectId, t, draft, setDraft }) {
  const [versions, setVersions] = useState([]);
  const [result, setResult] = useState(null);
  const {selected,edits,projectRelease}=draft;
  const initialDraft=useRef(draft);
  // Only transient assumptions are retained in ProjectWorkspace; every result is re-read.
  const setSelected=value=>setDraft(old=>({...old,selected:value}));
  const setEdits=update=>setDraft(old=>({...old,edits:typeof update==="function"?update(old.edits):update}));
  const setProjectRelease=value=>setDraft(old=>({...old,projectRelease:value}));
  const [dirty, setDirty] = useState(false);
  const [filter, setFilter] = useState("all");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const controller = useRef(null);

  useEffect(() => {
    const abort = new AbortController();
    controller.current = abort;
    async function initial() {
      try {
        const list = await readScheduleResponse(await apiFetch(`${endpoint(projectId)}/schedule-baselines`, {signal: abort.signal}));
        if (abort.signal.aborted) return;
        const saved=initialDraft.current;
        const version=forecastVersion(saved.selected,list);
        setVersions(list);
        setDraft(old=>({...old,selected:version}));
        let data;
        try {
          data=await preview(projectId,version,scenarioInputs(saved.edits),abort.signal,saved.projectRelease);
        } catch (err) {
          if(abort.signal.aborted) return;
          // A stale estimate must remain editable. Load the empty scenario for its activity rows.
          data=await preview(projectId,version,[],abort.signal);
          if(!abort.signal.aborted){setDirty(true);setError(err.message);}
        }
        if (!abort.signal.aborted) {
          setResult(data);
          if(data.issues.some(issue=>estimateIssues.has(issue.code)))setFilter("inputs");
        }
      } catch (err) {
        if (!abort.signal.aborted) setError(err.message);
      } finally {
        if (!abort.signal.aborted) setBusy(false);
      }
    }
    initial();
    return () => controller.current?.abort();
  }, [projectId,setDraft]);

  function edit(taskId, key, value) {
    setEdits(old => ({ ...old, [taskId]: { ...old[taskId], [key]: value } }));
    setDirty(true);
    if (filter === "critical") setFilter("all");
  }

  async function calculate(reset = false, analyze = false) {
    if (busy) return;
    const abort = new AbortController();
    controller.current = abort;
    setBusy(true); setError(""); setDirty(true);
    if (reset) { setEdits({}); setProjectRelease(""); }
    try {
      const data = await preview(projectId, selected, reset ? [] : scenarioInputs(edits), abort.signal, reset ? "" : projectRelease, analyze);
      if (!abort.signal.aborted) {
        setResult(data); setDirty(false);
        if (reset || (filter === "critical" && data.status !== "ready")) setFilter(data.issues.some(issue=>estimateIssues.has(issue.code))?"inputs":"all");
        else if(filter==="inputs" && !data.issues.some(issue=>estimateIssues.has(issue.code))) setFilter("all");
      }
    } catch (err) {
      if (!abort.signal.aborted) setError(err.message);
    } finally {
      if (!abort.signal.aborted) setBusy(false);
    }
  }

  const valid = (!projectRelease || !result?.data_date || projectRelease > result.data_date) && Object.values(edits).every(fields =>
    (!fields.remaining || (Number.isSafeInteger(Number(fields.remaining)) &&
      Number(fields.remaining) >= 1 && Number(fields.remaining) <= 365000)) &&
    (!fields.release || !result?.data_date || fields.release > result.data_date));
  const ready = result?.status === "ready" && !dirty && !busy;
  const needed = useMemo(() => new Set((result?.issues ?? []).filter(i => estimateIssues.has(i.code)).map(i => i.task_id)), [result]);
  const rows = (result?.activities ?? []).filter(row =>
    filter === "all" || (filter === "inputs" && needed.has(row.task_id)) ||
    (filter === "critical" && ready && row.contains_critical));

  const metrics = [
    ["forecastFinish", ready ? result.forecast_finish : null],
    ["forecastCurrentFinish", result?.current_plan_finish],
    ["forecastBaselineFinish", dirty ? null : result?.baseline_finish],
    ["forecastVariance", ready ? signed(result.finish_variance_days) : "—"],
    ["networkCriticalCount", ready ? result.activities.filter(row => row.critical === true).length : null],
  ];
  return <div className="forecast-panel">
    <p className="schedule-note">{t("forecastMethod")}</p>
    <p className="schedule-note">{t("forecastDraftRetention")}</p>
    <form onSubmit={event => {event.preventDefault(); calculate();}}>
      <div className="forecast-controls">
        <label>{t("baselineVersion")}
          <select value={selected??""} disabled={busy} onChange={event => {setSelected(event.target.value); setDirty(true); if (filter === "critical") setFilter("all");}}>
            <option value="">{t("forecastNoBaseline")}</option>
            {versions.map(row => <option key={row.version} value={row.version}>V{row.version} · {row.title}</option>)}
          </select>
        </label>
        <label className="forecast-project-release">{t("forecastProjectRelease")}{result?.requires_project_release && " *"}
          <input type="date" dir="ltr" value={projectRelease} disabled={busy}
            onChange={event => {setProjectRelease(event.target.value); setDirty(true); if (filter === "critical") setFilter("all");}}/>
        </label>
        <button className="forecast-primary" type="submit" disabled={busy || !valid}>{busy ? t("networkLoading") : t("forecastCalculate")}</button>
        <button className="forecast-secondary" type="button" disabled={busy} onClick={() => calculate(true)}>{t("forecastReset")}</button>
        <button className="forecast-secondary" type="button" disabled={!ready || !valid} onClick={() => calculate(false, true)}>{t("varianceAnalyzeTime")}</button>
      </div>
      {error && <p className="task-edit-error" role="alert">{error}</p>}
      {!valid && <p className="task-edit-error" role="alert">{t("forecastInputInvalid")}</p>}
      {dirty && !busy && <p className="forecast-warning" role="status">{t("forecastRecalculate")}</p>}
      {result && <>
        <p className="forecast-date">{t("curveDataDate")}: <bdi>{result.data_date} UTC</bdi></p>
        <div className="network-summary forecast-metrics" aria-live="polite">
          {metrics.map(([key, value]) => <div key={key}><small>{t(key)}</small>
            <strong className={key === "forecastVariance" && ready && result.finish_variance_days > 0 ? "network-critical-text" : undefined}><bdi>{value ?? "—"}</bdi></strong>
          </div>)}
        </div>
        {!dirty && <>
          <Diagnostics {...{t, result, items:result.issues}}/>
          <Diagnostics {...{t, result, items:result.warnings}} warning/>
        </>}
        {ready && <Sensitivity t={t} result={result}/>}
        {result.status === "empty" && <div className="schedule-empty">{t("scheduleEmpty")}</div>}
        {result.activities.length > 0 && <>
          <div className="forecast-filter">
            <label>{t("forecastShow")}
              <select value={filter} onChange={event => setFilter(event.target.value)}>
                <option value="all">{t("forecastAll")}</option>
                <option value="inputs">{t("forecastNeedsInputs")} ({needed.size})</option>
                <option value="critical" disabled={!ready}>{t("networkCritical")}</option>
              </select>
            </label>
          </div>
          <div className="schedule-table-scroll forecast-table-scroll" tabIndex={0} role="region" aria-label={t("forecastTitle")}>
            <table className="schedule-table forecast-table">
              <thead><tr>{["scheduleActivity", "forecastExecution", "forecastRemaining", "forecastNotBefore", "forecastWorkStart", "forecastFinish", "varianceForecastSlip", "networkFloat"].map(key => <th scope="col" key={key}>{t(key)}</th>)}</tr></thead>
              <tbody>{rows.map(row => {
                const remaining = edits[row.task_id]?.remaining ?? "";
                const release = edits[row.task_id]?.release ?? "";
                const completed = row.state === "complete";
                return <tr key={row.task_id} className={row.composite ? "schedule-summary-row" : ready && row.critical ? "network-critical-row" : undefined}>
                  <th scope="row"><div className="schedule-activity" style={{paddingInlineStart: Math.min(7,row.depth)*12}}>
                    <div className="schedule-activity-label"><strong>{row.name}</strong><small><bdi>{row.code}</bdi>{row.composite && <> · {t("scheduleSummary")}</>}</small>
                    {ready && row.contains_critical && <small className="network-critical-text">{t(row.composite ? "networkContainsCritical" : "networkCritical")}</small>}</div>
                  </div></th>
                  <td>{t(`forecastState_${row.state}`)}
                    {row.actual_start && <small>{t("scheduleActualStart")}: <bdi>{row.actual_start}</bdi></small>}
                    {row.actual_finish && <small>{t("scheduleActualFinish")}: <bdi>{row.actual_finish}</bdi></small>}
                    {row.open_constraints > 0 && <small className="forecast-required">{t("forecastOpenConstraints")}: {row.open_constraints}</small>}
                  </td>
                  <td>{row.composite ? "—" : completed ? 0 : <>
                    <input type="number" dir="ltr" min="1" max="365000" step="1"
                      aria-label={`${row.code} · ${t("forecastRemaining")}`}
                      value={remaining} disabled={busy} onChange={event => edit(row.task_id, "remaining", event.target.value)}
                      placeholder={row.duration_source && row.duration_source !== "estimate" ? String(row.remaining_days) : "—"}/>
                    {row.state === "in_progress" && !remaining && <small className="forecast-required">{t("forecastEstimateRequired")}</small>}
                    {row.duration_source && row.duration_source !== "estimate" && <small>{t("forecastPlanDefault")}: {row.remaining_days}</small>}
                  </>}</td>
                  <td>{completed ? "—" : <>
                    <input type="date" dir="ltr" aria-label={`${row.code} · ${t("forecastNotBefore")}`}
                      value={release} disabled={busy} onChange={event => edit(row.task_id, "release", event.target.value)}/>
                    {row.requires_release && !release && <small className="forecast-required">{t("forecastReleaseRequired")}</small>}
                  </>}</td>
                  <td><bdi>{ready ? row.work_start ?? "—" : "—"}</bdi></td>
                  <td><bdi>{ready ? row.forecast_finish ?? "—" : "—"}</bdi></td>
                  <td className={ready && row.finish_vs_baseline_days > 0 ? "variance-behind" : undefined}><bdi>{ready ? signed(row.finish_vs_baseline_days) : "—"}</bdi></td>
                  <td>{ready ? row.total_float ?? "—" : "—"}</td>
                </tr>;
              })}</tbody>
            </table>
            {!rows.length && <p className="schedule-note forecast-empty">{t("forecastNoMatches")}</p>}
          </div>
        </>}
      </>}
    </form>
    <p className="schedule-note">{t("forecastLimits")}</p>
  </div>;
}

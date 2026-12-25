import { useProjectPermissions } from "../../context/projectPermissions.js";
import { apiFetch } from "../../context/authContext.js";
import { useEffect, useState } from "react";
import { readScheduleResponse, SCHEDULE_API } from "./utils";
import { calendarDay, formatGanttDay } from "./ganttModel";
import "./ProgressCurve.css";

const endpoint = id => `${SCHEDULE_API}/projects/${id}/schedule-baselines`;
const percent = value => value == null ? "—" : `${value.toFixed(2)}%`;
const difference = value => value == null ? "—" : `${value > 0 ? "+" : ""}${value.toFixed(2)}`;

function CurveIssues({ t, items, names, title }) {
  if (!items.length) return null;
  return <div className="curve-warning"><strong>{title}</strong>
    <ul>{items.map((item, index) => <li key={index}>
      {item.task_id != null ? <><bdi>{names[item.task_id] ?? `#${item.task_id}`}</bdi>: </> : null}
      {t(`curveIssue_${item.code}`)}{item.total != null ? ` (${item.total}%)` : ""}
    </li>)}</ul>
  </div>;
}

function CurveChart({ t, data }) {
  const width = 900, height = 330, left = 57, right = 27, top = 20, bottom = 45;
  const first = calendarDay(data.points[0]?.date);
  const last = calendarDay(data.points.at(-1)?.date);
  if (first == null || last == null) return null;
  const span = Math.max(last - first, 1);
  const x = value => left + (calendarDay(value) - first) / span * (width - left - right);
  const y = value => top + (100 - value) / 100 * (height - top - bottom);
  const path = (rows, key) => rows.filter(row => row[key] != null)
    .map(row => `${x(row.date)},${y(row[key])}`).join(" ");
  const ticks = [...new Set(Array.from({ length: 6 }, (_, index) => Math.round(first + (last - first) * index / 5)))];
  const todayX = x(data.as_of_date);
  return <>
    <div className="curve-legend">
      <span><i className="curve-key-baseline"/>{t("curveBaseline")}</span>
      <span><i className="curve-key-current"/>{t("curveCurrent")}</span>
      <span><i className="curve-key-observed"/>{t("curveObserved")}</span>
      <span><i className="curve-key-live"/>{t("curveLive")}</span>
    </div>
    <div className="curve-chart-scroll" role="region" tabIndex={0} aria-label={t("curveChart")}>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={t("curveChart")} direction="ltr">
        {[0, 25, 50, 75, 100].map(value => <g key={value}>
          <line x1={left} x2={width-right} y1={y(value)} y2={y(value)} stroke="#e2e8f0"/>
          <text x={left-9} y={y(value)+4} textAnchor="end" fill="#64748b" fontSize="12">{value}%</text>
        </g>)}
        {ticks.map((day, i) => <g key={day}>
          <line x1={x(formatGanttDay(day,"calendar"))} x2={x(formatGanttDay(day,"calendar"))} y1={top} y2={height-bottom} stroke="#edf2f7"/>
          <text x={x(formatGanttDay(day,"calendar"))} y={height-bottom+24} textAnchor={i===0?"start":i===ticks.length-1?"end":"middle"} fill="#64748b" fontSize="11">{formatGanttDay(day,"calendar")}</text>
        </g>)}
        <line x1={left} x2={width-right} y1={height-bottom} y2={height-bottom} stroke="#94a3b8"/>
        <line x1={todayX} x2={todayX} y1={top} y2={height-bottom} stroke="#94a3b8" strokeDasharray="3 4"><title>{data.as_of_date}</title></line>
        <polyline points={path(data.points,"baseline")} fill="none" stroke="#64748b" strokeWidth="2.6" strokeDasharray="6 4" strokeLinejoin="round"/>
        <polyline points={path(data.points,"current")} fill="none" stroke="#2563eb" strokeWidth="2.7" strokeLinejoin="round"/>
        <polyline points={path(data.observations,"progress")} fill="none" stroke="#16835f" strokeWidth="1.8" strokeDasharray="3 5"/>
        {data.observations.map(row => <circle key={row.id} cx={x(row.date)} cy={y(row.progress)} r="4" fill="#16835f" stroke="#fff" strokeWidth="1.1"><title>{row.date}: {percent(row.progress)}</title></circle>)}
        {data.actual_today != null && <circle cx={todayX} cy={y(data.actual_today)} r="7" fill="none" stroke="#16835f" strokeWidth="2.2"><title>{data.as_of_date}: {percent(data.actual_today)} · {t("curveLive")}</title></circle>}
      </svg>
    </div>
    <p className="schedule-note">{t("curveChartNote")}{data.sampled ? ` ${t("curveSampled")}` : ""}</p>
  </>;
}

export default function ProgressCurve({ projectId, t }) {
  const {edit}=useProjectPermissions();
  const url = endpoint(projectId);
  const [versions, setVersions] = useState(null);
  const [selected, setSelected] = useState(null);
  const [data, setData] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    apiFetch(url, { signal: controller.signal }).then(readScheduleResponse).then(rows => {
      if (!controller.signal.aborted) {
        setVersions(rows); setSelected(old => rows.some(row => row.version === old) ? old : rows[0]?.version ?? null);
        setLoadError("");
      }
    }).catch(err => { if (!controller.signal.aborted) setLoadError(err.message); });
    return () => controller.abort();
  }, [url, refresh]);

  useEffect(() => {
    if (selected == null) return;
    const controller = new AbortController();
    apiFetch(`${url}/${selected}/progress-curve`, { signal: controller.signal }).then(readScheduleResponse).then(result => {
      if (!controller.signal.aborted) { setData(result); setError(""); }
    }).catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [url, selected, refresh]);

  async function capture(event) {
    event.preventDefault();
    if (busy || !data?.review_digest || !note.trim()) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await readScheduleResponse(await apiFetch(`${url}/${selected}/progress-observations`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({expected_digest: data.review_digest, note: note.trim()}),
      }));
      setNote("");
      setNotice(t("curveSaved"));
      setData(null);
      setRefresh(value => value + 1);
    } catch (err) {
      setError(err.message);
      setData(null); // require a new review after any stale/failed acceptance
    } finally { setBusy(false); }
  }

  const result = data?.baseline_version === selected ? data : null;
  const metrics = result ? [
    ["curveBaseline", percent(result.baseline_today)],
    ["curveCurrent", percent(result.current_today)],
    ["curveLive", percent(result.actual_today)],
    ["curveVariance", difference(result.variance)],
  ] : [];
  return <div className="progress-curve">
    <p className="schedule-note">{t("curveMethodNote")}</p>
    <div className="curve-controls">
      <label>{t("baselineVersion")}
        <select value={selected ?? ""} disabled={!versions?.length || busy} onChange={event => {
          setSelected(Number(event.target.value)); setData(null); setError(""); setNotice(""); setShowAll(false); setNote("");
        }}>
          {!versions?.length && <option value="">{t("baselineNone")}</option>}
          {versions?.map(row => <option key={row.version} value={row.version}>V{row.version} · {row.title}</option>)}
        </select>
      </label>
      <button type="button" disabled={busy} onClick={() => {
        setData(null); setError(""); setNotice(""); setRefresh(value => value + 1);
      }}>{t("baselineRefresh")}</button>
    </div>
    {loadError && <p className="network-issues" role="alert">{loadError}</p>}
    {error && <p className="network-issues" role="alert">{error}</p>}
    {notice && <p className="curve-success" role="status">{notice}</p>}
    {versions?.length === 0 && <p className="schedule-note">{t("curveRequiresBaseline")}</p>}
    {(versions == null && !loadError || selected != null && !result && !error) && <p role="status">{t("networkLoading")}</p>}
    {result && <>
      <div className="curve-date">{t("curveDataDate")}: <bdi>{result.as_of_date} UTC</bdi></div>
      <div className="curve-metrics">
        {metrics.map(([key,value]) => <div key={key}><small>{t(key)}</small><strong className={key==="curveVariance" && result.variance!=null ? result.variance<0?"curve-negative":"curve-positive":undefined}><bdi>{value}</bdi></strong></div>)}
      </div>
      <CurveIssues {...{t, names:result.task_names, items:result.weight_issues, title:t("curveWeightsBlocked")}}/>
      <CurveIssues {...{t, names:result.task_names, items:result.current_issues, title:t("curveCurrentBlocked")}}/>
      <CurveIssues {...{t, names:result.task_names, items:result.actual_issues, title:t("curveActualBlocked")}}/>
      <CurveIssues {...{t, names:result.task_names, items:result.warnings, title:t("baselineWarnings")}}/>
      {result.points.some(row => row.baseline!=null || row.current!=null) || result.observations.length || result.actual_today!=null
        ? <CurveChart t={t} data={result}/> : null}
      {result.live_leaves.length > 0 && <details className="curve-breakdown">
        <summary>{t("curveBreakdown")}</summary>
        <div className="schedule-table-scroll" tabIndex={0} role="region" aria-label={t("curveBreakdown")}>
          <table className="schedule-table curve-breakdown-table">
            <thead><tr>{["curveCell","curveWeight","curveLive","curveContribution"].map(key => <th key={key}>{t(key)}</th>)}</tr></thead>
            <tbody>{result.live_leaves.map(row => <tr key={row.task_id}>
              <td><bdi>{result.task_names[row.task_id] ?? `#${row.task_id}`}</bdi></td>
              <td><bdi>{percent(row.weight)}</bdi></td>
              <td><bdi>{percent(row.progress)}{row.method === "quantity" && ` (${row.actual_quantity} / ${row.planned_quantity} ${row.unit ?? ""})`}</bdi></td>
              <td><bdi>{difference(row.weight * row.progress / 100)}</bdi></td>
            </tr>)}</tbody>
          </table>
        </div>
      </details>}
      {edit && result.review_digest && <form className="curve-capture" onSubmit={capture}>
        <strong>{t("curveCaptureTitle")}</strong>
        <p className="schedule-note">{t("curveCaptureNote")}</p>
        <label>{t("curveObservationNote")}<input value={note} maxLength={2000} required disabled={busy} onChange={event => setNote(event.target.value)}/></label>
        <button type="submit" className="curve-primary" disabled={busy || !note.trim()}>{t("curveCapture")}</button>
      </form>}
      <h3>{t("curveHistory")} ({result.history.length})</h3>
      {!result.history.length ? <p className="schedule-note">{t("curveNoHistory")}</p> :
        <div className="schedule-table-scroll" tabIndex={0} role="region" aria-label={t("curveHistory")}>
          <table className="schedule-table curve-history-table">
            <thead><tr>{["curveRecordedAt","curveObserved","curveObservationNote"].map(key => <th key={key}>{t(key)}</th>)}</tr></thead>
            <tbody>{(showAll ? result.history : result.history.slice(0,30)).map(row => <tr key={row.id}>
              <td><bdi>{row.observed_at.slice(0,19).replace("T"," ")} UTC</bdi></td><td><bdi>{percent(row.progress)}</bdi></td><td>{row.note}</td>
            </tr>)}</tbody>
          </table>
        </div>}
      {result.history.length>30 && <button className="curve-more" type="button" onClick={()=>setShowAll(old=>!old)}>{t(showAll?"curveShowLess":"curveShowAll")}</button>}
    </>}
  </div>;
}

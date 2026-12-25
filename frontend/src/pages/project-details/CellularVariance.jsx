import { apiFetch } from "../../context/authContext.js";
import { useEffect, useMemo, useState } from "react";
import { readScheduleResponse, SCHEDULE_API } from "./utils";
import "./ProgressCurve.css";
import "./CellularVariance.css";

const endpoint = id => `${SCHEDULE_API}/projects/${id}/schedule-baselines`;
const fixed = (value, suffix = "") => value == null ? "—" : `${value.toFixed(2)}${suffix}`;
const signed = value => value == null ? "—" : `${value >= .005 ? "+" : ""}${Math.abs(value) < .005 ? "0.00" : value.toFixed(2)}`;
const days = value => value == null ? "—" : `${value > 0 ? "+" : ""}${value}`;
const tone = value => value >= .005 ? "variance-behind" : value <= -.005 ? "variance-ahead" : undefined;

function Diagnostics({ t, data }) {
  const groups = [
    ["curveWeightsBlocked", data.weight_issues], ["curveCurrentBlocked", data.current_issues],
    ["curveActualBlocked", data.actual_issues], ["baselineWarnings", data.warnings],
  ];
  return groups.map(([key, issues]) => issues.length > 0 && <details className="curve-warning" key={key} open={key !== "baselineWarnings" || undefined}>
    <summary>{t(key)} ({issues.length})</summary>
    <ul>{issues.map((item, index) => <li key={index}>
      {item.task_id != null && <><bdi>{data.task_names[item.task_id] ?? `#${item.task_id}`}</bdi>: </>}
      {t(`curveIssue_${item.code}`)}{item.total != null && ` (${item.total}%)`}
    </li>)}</ul>
  </details>);
}

export default function CellularVariance({ projectId, t }) {
  const url = endpoint(projectId);
  const [versions, setVersions] = useState(null);
  const [selected, setSelected] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [versionError, setVersionError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [view, setView] = useState("roots");
  const [parent, setParent] = useState(null);
  const [filter, setFilter] = useState("all");
  const [sort, setSort] = useState("gap");
  useEffect(() => {
    const controller = new AbortController();
    apiFetch(url, { signal: controller.signal }).then(readScheduleResponse).then(list => {
      if (!controller.signal.aborted) {
        setVersions(list);
        setSelected(old => list.some(v => v.version === old) ? old : list[0]?.version ?? null);
        setVersionError("");
      }
    }).catch(err => { if (!controller.signal.aborted) setVersionError(err.message); });
    return () => controller.abort();
  }, [url, refresh]);
  useEffect(() => {
    if (selected == null) return;
    const controller = new AbortController();
    apiFetch(`${url}/${selected}/cellular-variance`, { signal: controller.signal })
      .then(readScheduleResponse).then(result => {
        if (!controller.signal.aborted) { setData(result); setError(""); }
      }).catch(err => { if (!controller.signal.aborted) setError(err.message); });
    return () => controller.abort();
  }, [url, selected, refresh]);

  const result = data?.baseline_version === selected ? data : null;
  const byId = useMemo(() => new Map((result?.rows ?? []).map(row => [row.task_id, row])), [result]);
  const activeParent = byId.get(parent);
  const rows = useMemo(() => {
    const field = sort === "time" ? "planned_finish_slip_days" : sort === "gross" ? "gross_behind_pp" : "net_gap_pp";
    return (result?.rows ?? []).filter(row =>
      (view === "leaves" ? !row.composite : row.parent_task_id === (activeParent?.task_id ?? null)) &&
      (filter === "all" || (filter === "behind" && row.gross_behind_pp > .00000001) ||
        (filter === "ahead" && row.gross_ahead_pp > .00000001) ||
        (filter === "late" && (row.planned_finish_slip_days > 0 || row.actual_finish_slip_days > 0)))
    ).sort((a,b) => (b[field] ?? -Infinity) - (a[field] ?? -Infinity) || a.code.localeCompare(b.code));
  }, [result, view, activeParent, filter, sort]);

  function resetView() { setParent(null); setFilter("all"); setView("roots"); }
  const metrics = result && [
    ["curveBaseline", fixed(result.summary.baseline_percent, "%")],
    ["curveCurrent", fixed(result.summary.current_percent, "%")],
    ["curveLive", fixed(result.summary.actual_percent, "%")],
    ["varianceNetGap", signed(result.summary.net_gap_pp)],
    ["varianceGrossBehind", fixed(result.summary.gross_behind_pp)],
    ["varianceGrossAhead", fixed(result.summary.gross_ahead_pp)],
  ];
  return <section className="progress-curve cellular-variance">
    <p className="schedule-note">{t("varianceMethod")}</p>
    <div className="curve-controls">
      <label>{t("baselineVersion")}<select value={selected ?? ""} disabled={!versions?.length}
        onChange={event => { setSelected(Number(event.target.value)); setData(null); setError(""); resetView(); }}>
        {!versions?.length && <option value="">{t("baselineNone")}</option>}
        {versions?.map(v => <option value={v.version} key={v.version}>V{v.version} · {v.title}</option>)}
      </select></label>
      <button type="button" onClick={() => {setData(null); setError(""); setVersionError(""); resetView(); setRefresh(n => n+1);}}>{t("baselineRefresh")}</button>
    </div>
    {versionError && <p role="alert" className="network-issues">{versionError}</p>}
    {error && <p role="alert" className="network-issues">{error}</p>}
    {versions?.length === 0 && <p className="schedule-note">{t("curveRequiresBaseline")}</p>}
    {(versions == null && !versionError || selected != null && !result && !error) && <p role="status">{t("networkLoading")}</p>}
    {result && <>
      <p className="curve-date">{t("curveDataDate")}: <bdi>{result.as_of_date} UTC</bdi></p>
      <div className="curve-metrics">{metrics.map(([key,value]) => <div key={key}><small>{t(key)}</small>
        <strong className={key === "varianceNetGap" ? tone(result.summary.net_gap_pp) : undefined}><bdi>{value}</bdi></strong>
      </div>)}</div>
      <Diagnostics t={t} data={result}/>
      <div className="variance-decomposition">
        <div><small>{t("variancePlanShift")}</small><strong className={tone(result.summary.plan_shift_pp)}><bdi>{signed(result.summary.plan_shift_pp)}</bdi></strong></div>
        <span aria-hidden="true">+</span>
        <div><small>{t("varianceExecutionGap")}</small><strong className={tone(result.summary.execution_gap_pp)}><bdi>{signed(result.summary.execution_gap_pp)}</bdi></strong></div>
        <span aria-hidden="true">=</span>
        <div><small>{t("varianceNetGap")}</small><strong className={tone(result.summary.net_gap_pp)}><bdi>{signed(result.summary.net_gap_pp)}</bdi></strong></div>
      </div>
      <p className="schedule-note">{t("varianceDecompositionNote")}</p>
      <div className="curve-controls variance-filters">
        <label>{t("varianceView")}<select value={view} onChange={event => {setView(event.target.value); setParent(null);}}>
          <option value="roots">{t("varianceHierarchy")}</option>
          <option value="leaves">{t("varianceLeaves")}</option>
        </select></label>
        <label>{t("forecastShow")}<select value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="all">{t("forecastAll")}</option>
          <option value="behind">{t("varianceBehindOnly")}</option>
          <option value="ahead">{t("varianceAheadOnly")}</option>
          <option value="late">{t("varianceLateOnly")}</option>
        </select></label>
        <label>{t("varianceSort")}<select value={sort} onChange={event => setSort(event.target.value)}>
          <option value="gap">{t("varianceNetGap")}</option>
          <option value="gross">{t("varianceGrossBehind")}</option>
          <option value="time">{t("variancePlanSlip")}</option>
        </select></label>
      </div>
      {view === "roots" && <div className="variance-breadcrumb">
        <button type="button" disabled={!activeParent} onClick={() => {setParent(null); setFilter("all");}}>{t("varianceProject")}</button>
        {activeParent && <>
          <span aria-hidden="true">/</span><button type="button" onClick={() => {setParent(activeParent.parent_task_id); setFilter("all");}}>{t("varianceUp")}</button>
          <strong><bdi>{activeParent.code} · {activeParent.name}</bdi></strong>
        </>}
      </div>}
      <div className="schedule-table-scroll variance-scroll" role="region" aria-label={t("varianceTitle")} tabIndex={0}>
        <table className="schedule-table variance-table">
          <thead><tr>{["scheduleActivity","varianceNetGap","varianceShare","curveWeight","curveBaseline","curveCurrent","curveLive",
            "variancePlanShift","varianceExecutionGap","varianceGrossBehind","varianceGrossAhead","variancePlanSlip","varianceActualSlip"].map(key => <th scope="col" key={key}>{t(key)}</th>)}</tr></thead>
          <tbody>{rows.map(row => <tr key={row.task_id} className={row.composite ? "schedule-summary-row" : undefined}>
            <th scope="row"><div className="variance-name">
              {view === "roots" && row.composite ? <button type="button" onClick={() => {setParent(row.task_id);setFilter("all");}}><bdi>{row.code} · {row.name}</bdi> <span aria-hidden="true">›</span></button>
                : <strong><bdi>{row.code} · {row.name}</bdi></strong>}
              {row.weight === 0 && <small>{t("varianceExcluded")}</small>}
              {row.scope_status !== "matched" && <small>{t("varianceScopeChanged")}</small>}
            </div></th>
            <td className={tone(row.net_gap_pp)}><bdi>{signed(row.net_gap_pp)}</bdi></td>
            <td><bdi>{fixed(row.share_of_gross_behind,"%")}</bdi>
              {row.share_of_gross_behind != null && <progress max={100} value={row.share_of_gross_behind} aria-label={t("varianceShare")}/>}
            </td>
            {[row.weight,row.baseline_percent,row.current_percent,row.actual_percent].map((v,i) => <td key={i}><bdi>{fixed(v,"%")}</bdi></td>)}
            {[row.plan_shift_pp,row.execution_gap_pp].map((v,i) => <td key={i} className={tone(v)}><bdi>{signed(v)}</bdi></td>)}
            <td className={tone(row.gross_behind_pp)}><bdi>{fixed(row.gross_behind_pp)}</bdi></td>
            <td><bdi>{fixed(row.gross_ahead_pp)}</bdi></td>
            <td className={tone(row.planned_finish_slip_days)}><bdi>{days(row.planned_finish_slip_days)}</bdi></td>
            <td className={tone(row.actual_finish_slip_days)}><bdi>{days(row.actual_finish_slip_days)}</bdi></td>
          </tr>)}</tbody>
        </table>
        {!rows.length && <p className="schedule-note">{t("forecastNoMatches")}</p>}
      </div>
      <p className="schedule-note">{t("varianceTimeNote")}</p>
    </>}
  </section>;
}

import { apiFetch } from "../../context/authContext.js";
import "./GanttSchedule.css";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { clampProgress, fetchNetworkSchedule, progressIssue, scheduleIssue, visibleRows, readScheduleResponse, SCHEDULE_API } from "./utils";
import {
  createGanttModel, formatGanttDay, plotWidth, timelineTicks, intervalPosition,
  firstFridayOffset, visibleGanttLinks, GANTT_ROW_HEIGHT, calendarDay, ganttJumpOffset,
} from "./ganttModel";

function GanttBar({ row, interval, domain, width, axis, lane, t, onSelect }) {
  const pos = intervalPosition(interval, domain, width);
  if (!pos) return null;
  const marker = interval.kind !== "span";
  const label = t(lane === "actual" ? "ganttActual" : lane === "baseline" ? "ganttBaselineOverlay" : "ganttPlanBar");
  const range = marker
    ? `${t(interval.kind === "start" ? "ganttStartOnly" : "ganttFinishOnly")}: ${formatGanttDay(interval.start, axis)}`
    : `${formatGanttDay(interval.start, axis)} – ${formatGanttDay(interval.end, axis)}`;
  const name = `${row.task.name} · ${label}: ${range}`;
  return (
    <button
      type="button" className={`gantt-bar gantt-bar--${lane}${marker ? " gantt-bar--marker" : ""}${row.task.children?.length ? " gantt-bar--summary" : ""}${lane === "planned" && row.critical ? " gantt-bar--critical" : ""}`}
      style={{ left: pos.left, ...(marker ? {} : { width: pos.width }) }}
      title={name} aria-label={name} onClick={onSelect}
    />
  );
}

function GanttDetails({ row, model, source, t }) {
  if (!row) return null;
  const task = row.task;
  const progress = clampProgress(task.progress);
  const plan = row.planned;
  const projection = source === "network" ? row.forecast : null;
  const start = plan.kind === "finish" ? null : plan.start;
  const finish = plan.kind === "start" ? null : plan.end;
  const items = [
    [t("scheduleActivity"), `${task.code} · ${task.name}`],
    [t(projection ? "networkES" : "schedulePlannedStart"), formatGanttDay(start, model.axis)],
    [t(projection ? "networkEF" : "schedulePlannedFinish"), formatGanttDay(finish, model.axis)],
    [t("scheduleDuration"), (source === "network" ? projection?.duration : task.duration) ?? "—"],
    [t("scheduleActualStart"), task.actual_start ?? "—"],
    [t("scheduleActualFinish"), task.actual_finish ?? "—"],
    [t("ganttPhysicalProgress"), progress == null ? "—" : `${progress}%`],
    ...(projection ? [[t("networkFloat"), projection.total_float ?? "—"]] : []),
    ...(row.baselineInterval?.kind === "span" ? [
      [t("baselineStart"), formatGanttDay(row.baselineInterval.start, "calendar")],
      [t("baselineFinish"), formatGanttDay(row.baselineInterval.end, "calendar")],
    ] : []),
  ];
  if (source === "recorded" && (task.planned_start_day != null || task.planned_finish_day != null)) {
    items.push([t("scheduleStartDay"), task.planned_start_day ?? "—"], [t("scheduleFinishDay"), task.planned_finish_day ?? "—"]);
  }
  return (
    <div className="gantt-details" aria-live="polite">
      <dl>{items.map(([label, value], i) => <div key={i}><dt>{label}</dt><dd><bdi>{value}</bdi></dd></div>)}</dl>
      {source === "recorded" && scheduleIssue(t, task, "planned") && <small>{scheduleIssue(t, task, "planned")}</small>}
      {scheduleIssue(t, task, "actual") && <small>{scheduleIssue(t, task, "actual")}</small>}
      {row.baselineScopeChanged && <small>{t("baselineStatus_scope_changed")}</small>}
      {progress == null && <small>{progressIssue(t, task.progress_status, task.child_weight_total) || t("cellProgressUnavailable")}</small>}
    </div>
  );
}

export default function GanttSchedule({ t, tasks, projectId, expandedTasks, toggleTask }) {
  const [source, setSource] = useState("recorded");
  const [axisPreference, setAxisPreference] = useState("calendar");
  const [zoom, setZoom] = useState("fit");
  const [showActual, setShowActual] = useState(true);
  const [showLinks, setShowLinks] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [network, setNetwork] = useState(null);
  const [error, setError] = useState("");
  const [viewport, setViewport] = useState(800);
  const [baselineVersions, setBaselineVersions] = useState([]);
  const [baselineVersion, setBaselineVersion] = useState("");
  const [baseline, setBaseline] = useState(null);
  const [baselineError, setBaselineError] = useState("");
  const baselineUrl = `${SCHEDULE_API}/projects/${projectId}/schedule-baselines`;
  const scrollRef = useRef(null);
  const arrowId = `gantt-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;

  useEffect(() => {
    if (source !== "network") return;
    const controller = new AbortController();
    fetchNetworkSchedule(projectId, controller.signal).then(result => {
      if (!controller.signal.aborted) setNetwork(result);
    }).catch(err => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, [source, projectId, refresh]);

  useEffect(() => {
    const controller = new AbortController();
    apiFetch(baselineUrl, {signal: controller.signal}).then(readScheduleResponse).then(rows => {
      if (!controller.signal.aborted) setBaselineVersions(rows);
    }).catch(err => { if (!controller.signal.aborted) setBaselineError(err.message); });
    return () => controller.abort();
  }, [baselineUrl]);

  useEffect(() => {
    if (!baselineVersion) return;
    const controller = new AbortController();
    apiFetch(`${baselineUrl}/${baselineVersion}`, {signal: controller.signal}).then(readScheduleResponse).then(row => {
      if (!controller.signal.aborted) {setBaseline(row); setBaselineError("");}
    }).catch(err => {if (!controller.signal.aborted) setBaselineError(err.message);});
    return () => controller.abort();
  }, [baselineUrl, baselineVersion]);

  const model = useMemo(() => createGanttModel(tasks, {
    source, axisPreference, network, showActual, baseline,
  }), [tasks, source, axisPreference, network, showActual, baseline]);
  const visible = useMemo(() => visibleRows(tasks, expandedTasks), [tasks, expandedTasks]);
  const visibleChart = visible.length > 0 && (source === "recorded" || network?.status === "ready");
  useEffect(() => {
    if (!visibleChart || !scrollRef.current) return;
    const observer = new ResizeObserver(entries => {
      const measured = Math.floor(entries[0].contentRect.width);
      if (measured > 0) setViewport(measured);
    });
    observer.observe(scrollRef.current);
    return () => observer.disconnect();
  }, [visibleChart]);

  const labelWidth = viewport < 500 ? 142 : 238;
  const width = plotWidth(model.domain, Math.max(100, viewport - labelWidth), zoom);
  const { ticks, step } = timelineTicks(model.domain, width);
  const unit = model.domain ? width / model.domain.span : 0;
  const friday = model.axis === "calendar" && model.domain && unit >= 3;
  const links = source === "network" && showLinks
    ? visibleGanttLinks(visible, model, network, width) : { links: [], limited: false };

  function chooseSource(value) {
    if (source === value) return;
    setSource(value);
    setError("");
    if (value === "network") setNetwork(null);
  }

  function goToEnd(end) {
    const element = scrollRef.current;
    element?.scrollTo({ left: end ? element.scrollWidth : 0 });
  }

  const axis = model.axis;
  const today = axis==="calendar" ? calendarDay(new Date().toISOString().slice(0,10)) : null;
  const todayOffset = ganttJumpOffset(model.domain,today,width,viewport-labelWidth);
  const selectedDay = visible.some(({task})=>task.id===selectedId)?model.rows.get(selectedId)?.planned?.start:null;
  const selectedOffset = ganttJumpOffset(model.domain,selectedDay,width,viewport-labelWidth);
  function jumpTo(offset){if(offset!=null)scrollRef.current?.scrollTo({left:offset});}
  const taskName = id => model.rows.get(id)?.task.name ?? `#${id}`;
  const linkById = new Map((network?.dependencies ?? []).map(link => [link.id, link]));
  const explainIssue = issue => {
    const link = linkById.get(issue.dependency_id);
    const context = issue.task_id != null ? taskName(issue.task_id)
      : link ? `${taskName(link.predecessor_task_id)} → ${taskName(link.successor_task_id)}` : "";
    return context ? `${context}: ${t(`networkIssue_${issue.code}`)}` : t(`networkIssue_${issue.code}`);
  };
  const displayActual = showActual && axis === "calendar";

  return (
    <div className="gantt-schedule">
      <div className="gantt-toolbar">
        <div className="schedule-mode" role="group" aria-label={t("ganttSource")}>
          <span className="gantt-source-label">{t("ganttSource")}</span>
          <button type="button" aria-pressed={source === "recorded"} onClick={() => chooseSource("recorded")}>{t("networkRecorded")}</button>
          <button type="button" aria-pressed={source === "network"} onClick={() => chooseSource("network")}>{t("networkCPM")}</button>
        </div>
        {source === "network" && <button className="gantt-control" type="button" disabled={!network && !error}
          onClick={() => { setNetwork(null); setError(""); setRefresh(n => n + 1); }}>{t("networkCalculate")}</button>}
      </div>
      {source === "network" && <p className="schedule-note">{t("networkPreviewNote")}</p>}
      {source === "network" && error && <p role="alert" className="network-issues">{error}</p>}
      {source === "network" && !network && !error && <p role="status">{t("networkLoading")}</p>}
      {source === "network" && network?.issues.length > 0 && <div className="network-issues" role="status">
        <strong>{t("networkBlocked")}</strong><ul>{network.issues.map((issue, i) => <li key={i}>{explainIssue(issue)}</li>)}</ul>
      </div>}
      {source === "network" && network?.warnings.length > 0 && <ul className="network-notes">{network.warnings.map((issue, i) => <li key={i}>{explainIssue(issue)}</li>)}</ul>}
      {!visible.length && <div className="schedule-empty">{t("scheduleEmpty")}</div>}

      {visibleChart && <>
        <div className="gantt-controls">
          {source === "network" && <div className="schedule-mode" role="group" aria-label={t("ganttAxis")}>
            <button type="button" aria-pressed={axis === "calendar"} disabled={!model.calendarAvailable}
              onClick={() => setAxisPreference("calendar")}>{t("ganttCalendar")}</button>
            <button type="button" aria-pressed={axis === "working"} onClick={() => setAxisPreference("working")}>{t("ganttWorking")}</button>
          </div>}
          <div className="schedule-mode" role="group" aria-label={t("ganttZoom")}>
            {["fit", "week", "day"].map(value => <button key={value} type="button" aria-pressed={zoom === value}
              onClick={() => setZoom(value)}>{t(`ganttZoom_${value}`)}</button>)}
          </div>
          <label><input type="checkbox" checked={displayActual} disabled={axis !== "calendar"} onChange={event => setShowActual(event.target.checked)} />{t("ganttShowActual")}</label>
          {source === "network" && <label><input type="checkbox" checked={showLinks} onChange={event => setShowLinks(event.target.checked)} />{t("ganttShowLinks")}</label>}
          {baselineVersions.length > 0 && <label className="gantt-baseline-select">{t("ganttBaselineOverlay")}
            <select value={baselineVersion} onChange={event => {
              setBaselineVersion(event.target.value); setBaseline(null); setBaselineError("");
            }}>
              <option value="">{t("ganttNoBaseline")}</option>
              {baselineVersions.map(row => <option key={row.version} value={row.version}>V{row.version} · {row.title}</option>)}
            </select>
          </label>}
        </div>
        {baselineError && <p className="network-issues" role="alert">{baselineError}</p>}
        {baselineVersion && !baseline && !baselineError && <p role="status">{t("networkLoading")}</p>}
        {baseline && axis !== "calendar" && <p className="schedule-note">{t("ganttBaselineCalendarOnly")}</p>}
        {baseline && axis === "calendar" && (model.baselineOmitted > 0 || model.baselineNew > 0) &&
          <p className="cell-progress-message">{t("ganttBaselineOmitted")}: {model.baselineOmitted} · {t("baselineNewTasks")}: {model.baselineNew}</p>}
        <div className="gantt-legend">
          <span><i className="gantt-key-plan" />{t(source === "network" ? "ganttEarlyPlan" : "ganttRecordedPlan")}</span>
          <span><i className="gantt-key-summary" />{t("scheduleSummary")}</span>
          {source === "network" && <span><i className="gantt-key-critical" />{t("networkCritical")}</span>}
          {baseline && axis === "calendar" && <span><i className="gantt-key-baseline" />{t("ganttBaselineOverlay")} V{baseline.version}</span>}
          {displayActual && <span><i className="gantt-key-actual" />{t("ganttActual")}</span>}
          {friday && <span><i className="gantt-key-friday" />{t("ganttFriday")}</span>}
          {todayOffset!=null&&<span><i className="gantt-key-today"/>{t("workspaceGanttToday")}</span>}
          <span><i className="gantt-key-marker" />{t("ganttSingleBoundary")}</span>
        </div>
        <p className="schedule-note">{t(axis === "calendar" ? "ganttCalendarNote" : "ganttWorkingNote")} {t("ganttProgressNote")}</p>
        {links.limited && <p className="cell-progress-message">{t("ganttTooManyLinks")}</p>}
        {showLinks && source === "network" && !links.limited && <p className="schedule-note">{t("ganttVisibleLinksNote")}</p>}
        {model.plannedMissing > 0 && <p className="cell-progress-message">{t("ganttMissingPlan")}: {model.plannedMissing}</p>}
        {model.relativeOnly > 0 && <p className="cell-progress-message">{t("ganttRelativeOnly")}: {model.relativeOnly}</p>}
        {displayActual && model.actualInvalid > 0 && <p className="cell-progress-message">{t("scheduleInvalidActual")}: {model.actualInvalid}</p>}
        <div className="gantt-range">
          <strong dir="ltr">{model.domain ? `${formatGanttDay(model.domain.start, axis)} — ${formatGanttDay(model.domain.end, axis)}` : t("ganttNoDates")}</strong>
          <div>
            <button className="gantt-control" type="button" disabled={width <= viewport - labelWidth} onClick={() => goToEnd(false)}>{t("ganttChartStart")}</button>
            <button className="gantt-control" type="button" disabled={width <= viewport - labelWidth} onClick={() => goToEnd(true)}>{t("ganttChartEnd")}</button>
            {axis==="calendar"&&<button className="gantt-control" type="button" disabled={todayOffset==null} onClick={()=>jumpTo(todayOffset)}>{t("workspaceGanttToday")}</button>}
            <button className="gantt-control" type="button" disabled={selectedOffset==null} onClick={()=>jumpTo(selectedOffset)}>{t("workspaceGanttSelected")}</button>
          </div>
        </div>
        {selectedId != null && <GanttDetails {...{row: model.rows.get(selectedId), model, source, t}} />}
        <div className="gantt-scroll" ref={scrollRef} dir="ltr" role="region" aria-label={t("ganttScroll")} tabIndex={0}>
          <div className="gantt-chart" role="table" aria-label={t("ganttTitle")} style={{
            "--gantt-label-width": `${labelWidth}px`, "--gantt-plot-width": `${width}px`,
            "--gantt-row-height": `${GANTT_ROW_HEIGHT}px`,
            "--gantt-grid-step": `${Math.max(1, model.domain ? step * unit : width)}px`,
            "--gantt-day-width": `${unit}px`, "--gantt-friday-cycle": `${7 * unit}px`,
            "--gantt-friday-offset": `${model.domain ? firstFridayOffset(model.domain.start) * unit : 0}px`,
          }}>
            <div className="gantt-header" role="row">
              <div className="gantt-label gantt-heading" role="columnheader" dir="auto">{t("scheduleActivity")} / {t("ganttPhysicalProgress")}</div>
              <div className="gantt-axis" role="columnheader" aria-label={t(axis === "calendar" ? "ganttCalendar" : "ganttWorking")}>
                {todayOffset!=null&&<span className="gantt-today-marker gantt-today-label" style={{left:(today-model.domain.start)*unit}} title={`${t("workspaceGanttToday")}: ${formatGanttDay(today,axis)}`}/>}
                {ticks.map(({ day, left }) => <span className="gantt-tick" key={day} style={{ left }}>{formatGanttDay(day, axis)}</span>)}
              </div>
            </div>
            <div className="gantt-body" role="rowgroup">
              {visible.map(({ task, depth }) => {
                const row = model.rows.get(task.id);
                if (!row) return null;
                const summary = Boolean(task.children?.length);
                const expanded = expandedTasks.has(task.id);
                const progress = clampProgress(task.progress);
                const select = () => setSelectedId(task.id);
                const noBar = !["span","start","finish"].includes(row.planned.kind);
                return (
                  <div className={`gantt-row${summary ? " gantt-row--summary" : ""}${selectedId === task.id ? " gantt-row--selected" : ""}`} role="row" key={task.id}>
                    <div className="gantt-label" role="rowheader">
                      <div className="gantt-task" style={{ paddingInlineStart: Math.min(depth, 7) * (labelWidth < 160 ? 5 : 10) }}>
                        {summary ? <button className="schedule-toggle" type="button" aria-expanded={expanded}
                          aria-label={`${t(expanded ? "scheduleCollapse" : "scheduleExpand")} ${task.name}`} onClick={() => toggleTask(task.id)}>{expanded ? "−" : "+"}</button>
                          : <span className="gantt-toggle-space" />}
                        <button className="gantt-task-name" type="button" dir="auto" title={`${task.code} · ${task.name}`} aria-pressed={selectedId === task.id} onClick={select}>
                          <strong>{task.name}</strong><small><bdi>{task.code}</bdi>{row.critical ? <> · <span className="network-critical-text">{t("networkCritical")}</span></> : row.containsCritical ? <> · {t("networkContainsCritical")}</> : null}</small>
                        </button>
                      </div>
                      <div className="gantt-progress" aria-label={`${t("ganttPhysicalProgress")}: ${progress == null ? t("cellProgressUnavailable") : progress + "%"}`}>
                        <div className="gantt-progress-track"><i style={{ width: `${progress ?? 0}%` }} /></div>
                        <small>{progress == null ? "—" : `${progress}%`}</small>
                      </div>
                    </div>
                    <div className={`gantt-track${friday ? " gantt-track--friday" : ""}`} role="cell">
                      {todayOffset!=null&&<span className="gantt-today-marker" style={{left:(today-model.domain.start)*unit}} aria-hidden="true"/>}
                      {noBar && <small className="gantt-unavailable">{row.planned.kind === "invalid" ? t("ganttInvalidRange") : t("ganttNoRange")}</small>}
                      {row.baselineInterval?.kind === "span" && <GanttBar {...{row, interval: row.baselineInterval, domain: model.domain, width, axis, lane: "baseline", t, onSelect: select}} />}
                      <GanttBar {...{row, interval: row.planned, domain: model.domain, width, axis, lane: "planned", t, onSelect: select}} />
                      {displayActual && <GanttBar {...{row, interval: row.actual, domain: model.domain, width, axis, lane: "actual", t, onSelect: select}} />}
                    </div>
                  </div>
                );
              })}
              {links.links.length > 0 && (
                <svg className="gantt-links" width={width} height={visible.length * GANTT_ROW_HEIGHT} aria-hidden="true">
                  <defs>
                    {["normal", "critical"].map(kind => <marker key={kind} id={`${arrowId}-${kind}`} markerWidth="6" markerHeight="6"
                      refX="5" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0 0 L6 3 L0 6 Z" fill={kind === "critical" ? "#b42318" : "#64748b"} /></marker>)}
                  </defs>
                  {links.links.map(link => <path key={link.id} d={link.path} fill="none" stroke={link.critical ? "#b42318" : "#64748b"}
                    strokeWidth={link.critical ? 1.8 : 1.2} markerEnd={`url(#${arrowId}-${link.critical ? "critical" : "normal"})`} />)}
                </svg>
              )}
            </div>
          </div>
        </div>
      </>}
    </div>
  );
}

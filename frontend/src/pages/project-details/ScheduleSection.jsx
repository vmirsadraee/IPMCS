import { useMemo } from "react";
import { progressIssue, scheduleIssue, visibleRows } from "./utils";
import NetworkSchedule from "./NetworkSchedule";
import GanttSchedule from "./GanttSchedule";
import BaselineSchedule from "./BaselineSchedule";
import ProgressCurve from "./ProgressCurve";
import ForecastSchedule from "./ForecastSchedule";
import CellularVariance from "./CellularVariance";

// The API owns the day calculation. Never replace a stored value with
// a projection, and never write either value back when displaying it.
function ScheduleDay({ stored, calculated, plannedDate, referenceDate, t }) {
  const mismatch = stored != null && calculated != null && stored !== calculated;
  const noOffset = referenceDate && plannedDate && calculated == null;

  return (
    <td className={mismatch || noOffset ? "schedule-day-warning" : undefined}>
      <span dir="ltr">
        {stored ?? calculated ?? "—"}
        {stored == null && calculated != null ? "*" : ""}
      </span>
      {mismatch && (
        <small>{t("scheduleFromDate")}: <bdi>{calculated}</bdi></small>
      )}
      {noOffset && <small>{t("scheduleNoOffset")}</small>}
    </td>
  );
}

export default function ScheduleSection({
  t, tasks, referenceDate, expandedTasks, toggleTask, projectId, onChanged, mode, setMode, forecastDraft, setForecastDraft,
}) {
  const rows = useMemo(
    () => visibleRows(tasks, expandedTasks),
    [tasks, expandedTasks],
  );
  const columns = [
    "scheduleActivity", "scheduleDuration", "scheduleStartDay",
    "scheduleFinishDay", "schedulePlannedStart", "schedulePlannedFinish",
    "scheduleActualStart", "scheduleActualFinish", "scheduleProgress",
  ];

  return (
    <section className="schedule-section" aria-label={t("schedule")}>
      <div className="schedule-mode" role="group" aria-label={t("schedule")}>
        <button type="button" aria-pressed={mode === "recorded"} onClick={() => setMode("recorded")}>
          {t("networkRecorded")}
        </button>
        <button type="button" aria-pressed={mode === "network"} onClick={() => setMode("network")}>
          {t("networkCPM")}
        </button>
        <button type="button" aria-pressed={mode === "gantt"} onClick={() => setMode("gantt")}>
          {t("ganttTitle")}
        </button>
        <button type="button" aria-pressed={mode === "baseline"} onClick={() => setMode("baseline")}>
          {t("baselineTitleTab")}
        </button>
        <button type="button" aria-pressed={mode === "curve"} onClick={() => setMode("curve")}>
          {t("curveTitle")}
        </button>
        <button type="button" aria-pressed={mode === "forecast"} onClick={() => setMode("forecast")}>
          {t("forecastTitle")}
        </button>
        <button type="button" aria-pressed={mode === "variance"} onClick={() => setMode("variance")}>
          {t("varianceTitle")}
        </button>
      </div>
      {mode === "network" ? (
        <NetworkSchedule key={projectId} {...{t, tasks, projectId, expandedTasks, toggleTask, onChanged}} />
      ) : mode === "gantt" ? (
        <GanttSchedule key={projectId} {...{t, tasks, projectId, expandedTasks, toggleTask}} />
      ) : mode === "baseline" ? (
        <BaselineSchedule key={projectId} {...{t, projectId}} />
      ) : mode === "curve" ? (
        <ProgressCurve key={projectId} {...{t, projectId}} />
      ) : mode === "forecast" ? (
        <ForecastSchedule key={projectId} {...{t, projectId}} draft={forecastDraft} setDraft={setForecastDraft}/>
      ) : mode === "variance" ? (
        <CellularVariance key={projectId} {...{t, projectId}} />
      ) : <>
      <div className="schedule-reference">
        <strong>{t("scheduleReference")}</strong>
        <span dir={referenceDate ? "ltr" : undefined}>
          {referenceDate || t("scheduleNoReference")}
        </span>
      </div>
      <p className="schedule-note">{t("scheduleCalendarNote")}</p>
      {rows.length ? (
        <>
          <div
            className="schedule-table-scroll"
            role="region"
            aria-label={t("scheduleScroll")}
            tabIndex={0}
          >
            <table className="schedule-table" aria-label={t("schedule")}>
              <thead>
                <tr>
                  {columns.map((key) => <th key={key} scope="col">{t(key)}</th>)}
                </tr>
              </thead>
              <tbody>
                {rows.map(({ task, depth }) => {
                  const summary = Boolean(task.children?.length);
                  const expanded = expandedTasks.has(task.id);
                  const planIssue = scheduleIssue(t, task, "planned");
                  const actualIssue = scheduleIssue(t, task, "actual");
                  return (
                    <tr key={task.id} className={summary ? "schedule-summary-row" : undefined}>
                      <th scope="row">
                        <div
                          className="schedule-activity"
                          style={{ paddingInlineStart: Math.min(depth, 7) * 12 }}
                        >
                          {summary ? (
                            <button
                              className="schedule-toggle"
                              type="button"
                              aria-expanded={expanded}
                              aria-label={`${t(expanded ? "scheduleCollapse" : "scheduleExpand")} ${task.name}`}
                              onClick={() => toggleTask(task.id)}
                            >
                              <span aria-hidden="true">{expanded ? "−" : "+"}</span>
                            </button>
                          ) : <span className="schedule-toggle-spacer" aria-hidden="true" />}
                          <div className="schedule-activity-label">
                            <strong>{task.name}</strong>
                            <small>
                              <bdi>{task.code}</bdi>
                              {summary && <> · {t("scheduleSummary")}</>}
                            </small>
                            {task.stored_schedule && <small>{t("scheduleStoredValues")}</small>}
                          </div>
                        </div>
                      </th>
                      <td className={planIssue ? "schedule-day-warning" : undefined}>
                        <span dir="ltr">{task.duration ?? "—"}</span>
                        {planIssue && <small>{planIssue}</small>}
                      </td>
                      <ScheduleDay
                        stored={task.planned_start_day}
                        calculated={task.planned_start_day_from_date}
                        plannedDate={task.planned_start}
                        referenceDate={referenceDate}
                        t={t}
                      />
                      <ScheduleDay
                        stored={task.planned_finish_day}
                        calculated={task.planned_finish_day_from_date}
                        plannedDate={task.planned_finish}
                        referenceDate={referenceDate}
                        t={t}
                      />
                      <td><span dir="ltr">{task.planned_start ?? "—"}</span></td>
                      <td><span dir="ltr">{task.planned_finish ?? "—"}</span></td>
                      <td><span dir="ltr">{task.actual_start ?? "—"}</span></td>
                      <td className={actualIssue ? "schedule-day-warning" : undefined}>
                        <span dir="ltr">{task.actual_finish ?? "—"}</span>
                        {actualIssue && <small>{actualIssue}</small>}
                      </td>
                      <td>
                        <span dir="ltr">{task.progress != null ? `${task.progress}%` : "—"}</span>
                        {task.progress == null && (
                          <small className="cell-progress-message">
                            {progressIssue(t, task.progress_status, task.child_weight_total) || t("cellProgressUnavailable")}
                          </small>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="schedule-note schedule-legend">{t("scheduleDataNote")}</p>
        </>
      ) : <div className="schedule-empty">{t("scheduleEmpty")}</div>}
      </>}
    </section>
  );
}

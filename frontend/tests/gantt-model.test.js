import test from "node:test";
import assert from "node:assert/strict";
import {
  calendarDay, formatGanttDay, ganttInterval, createGanttModel, plotWidth,
  timelineTicks, intervalPosition, firstFridayOffset, visibleGanttLinks,
  MAX_PLOT_WIDTH,
} from "../src/pages/project-details/ganttModel.js";
import { visibleRows } from "../src/pages/project-details/utils.js";

const day = calendarDay;

const recorded = (tasks, showActual = true) => createGanttModel(tasks, {
  source: "recorded", showActual,
});

const tasks = [{
  id: 1, name: "Foundation", progress: 50, children: [
    { id: 2, name: "Excavation", planned_start: "2026-12-17", planned_finish: "2026-12-20",
      actual_start: "2026-12-15", actual_finish: "2026-12-19", progress: 50 },
    { id: 3, name: "Concrete", planned_start: "2026-12-21", planned_finish: "2026-12-23",
      actual_start: "2026-12-21", progress: 0 },
    { id: 4, planned_start_day: 15, planned_finish_day: 20 },
    { id: 5, planned_start: "2026-12-28", planned_finish: "2026-12-01",
      actual_schedule_status: "invalid", actual_start: "2025-01-01" },
  ],
}];

test("Calendar day round trips, leap years, year boundaries and Fridays", () => {
  for (const date of ["0001-01-01", "1970-01-01", "2024-02-29", "2026-12-17", "9999-12-31"]) {
    assert.equal(formatGanttDay(day(date), "calendar"), date);
  }
  for (const date of ["0000-01-01", "2026-02-29", "2026-04-31", "2026-1-01", "", null, 0]) {
    assert.equal(day(date), null);
  }
  assert.equal(firstFridayOffset(day("2026-12-17")), 1);
  assert.equal(firstFridayOffset(day("2026-12-18")), 0);
  assert.equal(firstFridayOffset(day("1969-12-26")), 0);
  assert.equal(day("2026-12-20") - day("2026-12-17"), 3);
});

test("Inclusive full bars, single-boundary markers and invalid ranges", () => {
  const domain = { start: 10, end: 14, span: 5 };
  assert.deepEqual(intervalPosition(ganttInterval(10, 10), domain, 100), { left: 0, width: 20 });
  assert.deepEqual(intervalPosition(ganttInterval(12, 14), domain, 100), { left: 40, width: 60 });
  assert.deepEqual(intervalPosition(ganttInterval(14, null), domain, 100), { left: 90, width: 0 });
  assert.equal(ganttInterval(null, 14).kind, "finish");
  assert.equal(ganttInterval(14, 12).kind, "invalid");
  assert.equal(ganttInterval(10, 14, "incomplete").kind, "incomplete");
  assert.equal(ganttInterval(null, null).kind, "none");
  assert.equal(intervalPosition(ganttInterval(12, 10), domain, 100), null);
});

test("Recorded plan preserves hierarchy, dates, progress and independent actual lane", () => {
  const before = JSON.stringify(tasks);
  const model = recorded(tasks);
  assert.equal(model.rows.size, 5);
  assert.equal(model.domain.start, day("2026-12-15"));
  assert.equal(model.domain.end, day("2026-12-23"));
  assert.equal(recorded(tasks, false).domain.start, day("2026-12-17"));
  assert.equal(model.relativeOnly, 1);
  assert.equal(model.plannedMissing, 3);
  assert.equal(model.actualInvalid, 1);
  assert.equal(model.rows.get(3).actual.kind, "start");
  assert.equal(model.rows.get(3).task.progress, 0);
  assert.equal(model.rows.get(4).planned.kind, "none");
  assert.deepEqual(visibleRows(tasks, new Set()).map(row => row.task.id), [1]);
  assert.equal(JSON.stringify(tasks), before);
  assert.equal(recorded([{ id: 10 }]).domain, null);
});

const activities = [
  { task_id: 1, early_start_day: 0, early_finish_day: 6, early_start_date: "2026-12-17", early_finish_date: "2026-12-24", contains_critical: true },
  { task_id: 2, early_start_day: 0, early_finish_day: 2, early_start_date: "2026-12-17", early_finish_date: "2026-12-20", critical: true },
  { task_id: 3, early_start_day: 4, early_finish_day: 6, early_start_date: "2026-12-22", early_finish_date: "2026-12-24", critical: true },
];
const network = { status: "ready", activities, dependencies: [], critical_dependency_ids: [] };
const cpm = (axisPreference, result = network) => createGanttModel(tasks, {
  source: "network", axisPreference, network: result, showActual: true,
});

test("CPM projection uses early dates, switches axes and never invents calendar dates", () => {
  const absolute = cpm("calendar");
  assert.equal(absolute.axis, "calendar");
  assert.equal(absolute.domain.start, day("2026-12-15"));
  assert.equal(absolute.domain.end, day("2026-12-24"));
  assert.equal(absolute.rows.get(1).containsCritical, true);
  assert.equal(absolute.rows.get(2).critical, true);
  const relative = cpm("working");
  assert.deepEqual(relative.domain, { start: 0, end: 6, span: 7 });
  const undated = cpm("calendar", { ...network, activities: activities.map(row => ({ ...row, early_start_date: null })) });
  assert.equal(undated.axis, "working");
  assert.deepEqual(undated.domain, relative.domain);
  assert.equal(undated.calendarAvailable, false);
  assert.equal(cpm("calendar", { status: "blocked" }).rows.get(2).planned.kind, "none");
});

test("Fit, week and day zoom stay bounded even over extreme spans", () => {
  const domain = { start: 0, end: 3652058, span: 3652059 };
  assert.equal(plotWidth(domain, 600, "fit"), 600);
  assert.equal(plotWidth(domain, 600, "day"), MAX_PLOT_WIDTH);
  assert.equal(plotWidth(domain, 600, "week"), MAX_PLOT_WIDTH);
  const { ticks, step } = timelineTicks(domain, MAX_PLOT_WIDTH);
  assert.ok(ticks.length <= 80);
  assert.ok(step > 1);
  assert.equal(ticks[0].day, 0);
  assert.ok(ticks.every(tick => tick.left >= 0 && tick.left < MAX_PLOT_WIDTH));
  assert.equal(plotWidth(null, 40, "day"), 100);
});

test("FS, SS, FF and SF arrows use exclusive finish; hidden links and link caps are respected", () => {
  const visible = [{ task: { id: 2 } }, { task: { id: 3 } }];
  const linkNetwork = { ...network, dependencies: ["FS", "SS", "FF", "SF"].map((dependency_type, id) => ({
    id, dependency_type, predecessor_task_id: 2, successor_task_id: 3,
  })), critical_dependency_ids: [0] };
  const result = visibleGanttLinks(visible, cpm("working"), linkNetwork, 700);
  assert.deepEqual(result.links.map(link => [Number(link.path.match(/^M (\d+)/)[1]), Number(link.path.match(/H (\d+)$/)[1])]),
    [[300, 400], [0, 400], [300, 700], [0, 700]]);
  assert.equal(result.links[0].critical, true);
  assert.equal(result.links[1].critical, false);
  assert.equal(visibleGanttLinks(visible.slice(0, 1), cpm("working"), linkNetwork, 700).links.length, 0);
  assert.deepEqual(visibleGanttLinks(visible, cpm("working"), linkNetwork, 700, 3), { links: [], limited: true });
});

test("Model builds large WBS without enumerating the calendar days", () => {
  const many = Array.from({ length: 2000 }, (_, i) => ({ id: i+1, planned_start: "0001-01-01", planned_finish: "9999-12-31" }));
  const model = recorded(many);
  assert.equal(model.rows.size, 2000);
  assert.equal(model.domain.span, 3652059);
  assert.ok(timelineTicks(model.domain, 800).ticks.length <= 8);
});

test("Baseline overlay extends calendar domain only for matched cells and never changes current dates", () => {
  const snapshot = {activities:[
    {task_id:2, planned_start:"2026-12-10", planned_finish:"2026-12-12"},
    {task_id:3, planned_start:"2027-01-01", planned_finish:"2027-01-04"},
    {task_id:99, planned_start:"2026-01-01", planned_finish:"2026-01-05"},
  ]};
  const baseline = {snapshot, comparison:{rows:[
    {task_id:2,status:"matched"},{task_id:3,status:"scope_changed"},{task_id:99,status:"missing"},
  ]}};
  const model = createGanttModel(tasks,{source:"recorded",showActual:true,baseline});
  assert.equal(model.domain.start, day("2026-12-10"));
  assert.equal(model.rows.get(2).baselineInterval.kind, "span");
  assert.equal(model.rows.get(2).planned.start, day("2026-12-17"));
  assert.equal(model.rows.get(3).baselineInterval.kind, "none");
  assert.equal(model.rows.get(3).baselineScopeChanged, true);
  assert.equal(model.baselineOmitted, 2);
  assert.equal(model.baselinePlotted, 1);
  const relative = createGanttModel(tasks,{source:"network",axisPreference:"working",network,showActual:true,baseline});
  assert.equal(relative.rows.get(2).baselineInterval.kind,"none");
  assert.equal(relative.domain.start,0);
});


test("Gantt date and selected-cell jumps center inside the real domain and never extend it",async()=>{
  const {ganttJumpOffset}=await import("../src/pages/project-details/ganttModel.js");
  const domain={start:100,end:199,span:100};
  assert.equal(ganttJumpOffset(domain,100,1000,200),0);
  assert.equal(ganttJumpOffset(domain,150,1000,200),405);
  assert.equal(ganttJumpOffset(domain,199,1000,200),800);
  assert.equal(ganttJumpOffset(domain,150,100,200),0);
  assert.equal(ganttJumpOffset(domain,200,1000,200),null);
  assert.equal(ganttJumpOffset(domain,null,1000,200),null);
  assert.equal(ganttJumpOffset(null,150,1000,200),null);
});

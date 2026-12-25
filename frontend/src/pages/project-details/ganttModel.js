import { visibleRows } from "./utils.js";

const DAY_MS = 86400000;
export const GANTT_ROW_HEIGHT = 64;
export const MAX_PLOT_WIDTH = 24000;
const MAX_TICKS = 80;

// UTC calendar ordinals avoid DST and timezone shifts. Check the round-trip
// because JS Date otherwise normalizes some invalid Gregorian strings.
export function calendarDay(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return null;
  const time = Date.parse(`${value}T00:00:00Z`);
  if (!Number.isFinite(time) || new Date(time).toISOString().slice(0, 10) !== value) return null;
  return time / DAY_MS;
}

export function formatGanttDay(value, axis) {
  if (value == null) return "—";
  return axis === "calendar" ? new Date(value * DAY_MS).toISOString().slice(0, 10) : String(value);
}

function relativeDay(value) {
  return Number.isSafeInteger(value) && value >= 0 ? value : null;
}

// A lone boundary is a marker, never a one-day bar. Invalid and partial
// ranges are never stretched to a guessed date, duration, or current day.
export function ganttInterval(start, end, status = "complete") {
  if (status === "invalid" || (start != null && end != null && end < start)) return { kind: "invalid" };
  if (start != null && end != null) {
    return status === "complete" ? { kind: "span", start, end } : { kind: "incomplete" };
  }
  if (start != null) return { kind: "start", start, end: start };
  if (end != null) return { kind: "finish", start: end, end };
  return { kind: "none" };
}

export function createGanttModel(tasks, { source, axisPreference, network, showActual, baseline }) {
  const projection = new Map((network?.status === "ready" ? network.activities : []).map(row => [row.task_id, row]));
  const calendarAvailable = projection.size > 0 && [...projection.values()].every(row =>
    calendarDay(row.early_start_date) != null && calendarDay(row.early_finish_date) != null);
  const axis = source === "network" && (!calendarAvailable || axisPreference === "working") ? "working" : "calendar";
  const overlay = axis === "calendar" && baseline?.snapshot ? baseline : null;
  const baselineRows = new Map((overlay?.snapshot.activities ?? []).map(row => [row.task_id, row]));
  const matched = new Set((overlay?.comparison.rows ?? []).filter(row => row.status === "matched").map(row => row.task_id));
  let baselinePlotted = 0;
  let baselineNew = 0;
  const rows = new Map();
  let first = Infinity;
  let last = -Infinity;
  let plannedMissing = 0;
  let relativeOnly = 0;
  let actualInvalid = 0;

  const include = interval => {
    if (interval.start != null && interval.end != null) {
      first = Math.min(first, interval.start);
      last = Math.max(last, interval.end);
    }
  };

  for (const { task } of visibleRows(tasks)) {
    const forecast = projection.get(task.id);
    let planned;
    if (source === "network") {
      const parse = axis === "calendar" ? calendarDay : relativeDay;
      const suffix = axis === "calendar" ? "date" : "day";
      planned = forecast ? ganttInterval(
        parse(forecast[`early_start_${suffix}`]), parse(forecast[`early_finish_${suffix}`])
      ) : { kind: "none" };
    } else {
      planned = ganttInterval(calendarDay(task.planned_start), calendarDay(task.planned_finish), task.planned_schedule_status);
      if (planned.kind === "none" && (task.planned_start_day != null || task.planned_finish_day != null)) {
        relativeOnly++;
      }
    }
    const actual = ganttInterval(calendarDay(task.actual_start), calendarDay(task.actual_finish), task.actual_schedule_status);
    const critical = source === "network" && forecast?.critical === true;
    const containsCritical = source === "network" && forecast?.contains_critical === true && !critical;
    if (planned.kind !== "span") plannedMissing++;
    if (actual.kind === "invalid") actualInvalid++;
    include(planned);
    if (axis === "calendar" && showActual) include(actual);
    const frozen = baselineRows.get(task.id);
    const baselineInterval = frozen && matched.has(task.id)
      ? ganttInterval(calendarDay(frozen.planned_start), calendarDay(frozen.planned_finish))
      : {kind: "none"};
    if (baselineInterval.kind === "span") { include(baselineInterval); baselinePlotted++; }
    if (overlay && !frozen) baselineNew++;
    rows.set(task.id, { task, forecast, planned, actual, critical, containsCritical,
      baselineInterval, baselineScopeChanged: Boolean(frozen && !matched.has(task.id)) });
  }

  return {
    axis, calendarAvailable, rows, plannedMissing, actualInvalid, relativeOnly,
    baselineOmitted: baselineRows.size - baselinePlotted, baselineNew, baselinePlotted,
    domain: Number.isFinite(first) ? { start: first, end: last, span: last - first + 1 } : null,
  };
}

export function plotWidth(domain, viewportWidth, zoom) {
  const room = Math.max(100, viewportWidth);
  if (!domain || zoom === "fit") return room;
  const pixelsPerDay = zoom === "day" ? 36 : 8;
  return Math.max(room, Math.min(MAX_PLOT_WIDTH, domain.span * pixelsPerDay));
}

export function timelineTicks(domain, width) {
  if (!domain) return { ticks: [], step: 1 };
  const maxTicks = Math.max(1, Math.min(MAX_TICKS, Math.floor(width / 100)));
  const target = Math.ceil(domain.span / maxTicks);
  const candidates = [1, 2, 3, 7, 14, 30, 60, 90, 180, 365, 730, 1825, 3650, 7300, 18250, 36500];
  const step = candidates.find(value => value >= target) ?? Math.ceil(target / 365) * 365;
  const ticks = [];
  for (let day = domain.start; day <= domain.end; day += step) {
    const left = (day - domain.start) / domain.span * width;
    // Keep the entire date label inside the plot, avoiding overflow.
    if (day === domain.start || width - left >= 92) ticks.push({ day, left });
  }
  return { ticks, step };
}

export function intervalPosition(interval, domain, width) {
  if (!domain || interval.start == null) return null;
  const unit = width / domain.span;
  const left = (interval.start - domain.start) * unit;
  return interval.kind === "span"
    ? { left, width: (interval.end - interval.start + 1) * unit }
    : { left: left + unit / 2, width: 0 };
}

// 1970-01-01 was Thursday. The first Friday offset is always in [0,6].
export function firstFridayOffset(start) {
  const weekday = ((start + 4) % 7 + 7) % 7;
  return (5 - weekday + 7) % 7;
}

// Arrow anchors use the finish boundary AFTER the last occupied day,
// rather than the beginning of that date. Do not invent links to hidden
// rows when a composite is collapsed.
export function visibleGanttLinks(visible, model, network, width, maxLinks = 300) {
  if (!model.domain || network?.status !== "ready") return { links: [], limited: false };
  const critical = new Set(network.critical_dependency_ids);
  const indices = new Map(visible.map(({ task }, index) => [task.id, index]));
  const unit = width / model.domain.span;
  const links = [];
  for (const link of network.dependencies) {
    const p = indices.get(link.predecessor_task_id);
    const s = indices.get(link.successor_task_id);
    if (p == null || s == null) continue;
    const pi = model.rows.get(link.predecessor_task_id)?.planned;
    const si = model.rows.get(link.successor_task_id)?.planned;
    if (pi?.kind !== "span" || si?.kind !== "span") continue;
    if (links.length >= maxLinks) return { links: [], limited: true };
    const x = (range, finish) => (finish ? range.end + 1 - model.domain.start : range.start - model.domain.start) * unit;
    const x1 = x(pi, link.dependency_type[0] === "F");
    const x2 = x(si, link.dependency_type[1] === "F");
    const y1 = p * GANTT_ROW_HEIGHT + 22;
    const y2 = s * GANTT_ROW_HEIGHT + 22;
    const mid = Math.abs(x2 - x1) >= 12 ? (x1 + x2) / 2
      : x1 + 12 <= width ? x1 + 12 : Math.max(0, x1 - 12);
    links.push({ id: link.id, path: `M ${x1} ${y1} H ${mid} V ${y2} H ${x2}`, critical: critical.has(link.id) });
  }
  return { links, limited: false };
}

// Locate a real day in the chart without expanding its plotted domain.
// The chart scroll area includes a sticky task-label column.
export function ganttJumpOffset(domain, day, plot, available) {
  if (!domain || day == null || !Number.isFinite(day) || day < domain.start || day > domain.end || !Number.isFinite(plot) || !Number.isFinite(available) || plot <= 0 || available <= 0) return null;
  const center=(day-domain.start+.5)*plot/domain.span;
  return Math.max(0,Math.min(plot-available,center-available/2));
}

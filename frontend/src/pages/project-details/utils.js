import { apiFetch } from "../../context/authContext.js";
export function getTranslation(t, key, fallback) {
  const translated = t(key);

  return translated === key ? fallback : translated;
}


export function clampProgress(value) {
  if (value == null) return null;
  const number = Number(value);

  if (Number.isNaN(number)) {
    return null;
  }

  return Math.min(Math.max(number, 0), 100);
}


export function progressIssue(t, status, totalWeight) {
  switch (status) {
    case "weights_incomplete":
      return `${t("cellWeightsIncomplete")} (${totalWeight ?? 0}% / 100%)`;
    case "child_unavailable":
      return t("cellChildUnavailable");
    case "awaiting_children":
      return t("cellAwaitingChildren");
    case "invalid_hierarchy":
    case "unsupported_method":
      return t("cellProgressUnavailable");
    default:
      return "";
  }
}


export function scheduleIssue(t, task, phase) {
  if (phase === "planned") {
    if (task.planned_schedule_status === "invalid") return t("scheduleInvalidPlan");
    if (task.cell_type === "composite" && task.planned_schedule_status === "incomplete") {
      return t("scheduleIncompletePlan");
    }
  } else {
    if (task.actual_schedule_status === "invalid") return t("scheduleInvalidActual");
    if (task.actual_schedule_status === "incomplete") return t("scheduleIncompleteActual");
    if (task.cell_type === "composite" && task.actual_schedule_status === "in_progress") {
      return t("scheduleAwaitingFinish");
    }
  }
  return "";
}


// Preserve the exact WBS order and the expansion state shared with WBS.
// An iterative traversal avoids recursion in the table renderer.
export function visibleRows(tasks, expandedTasks = null) {
  const rows = [];
  const stack = tasks.map((task) => ({ task, depth: 0 })).reverse();

  while (stack.length) {
    const row = stack.pop();
    rows.push(row);
    if (expandedTasks == null || expandedTasks.has(row.task.id)) {
      const children = row.task.children ?? [];
      for (let i = children.length - 1; i >= 0; i--) {
        stack.push({ task: children[i], depth: row.depth + 1 });
      }
    }
  }

  return rows;
}


export const SCHEDULE_API = "/api";

export async function readScheduleResponse(response) {
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${response.status}`);
  }
  return data;
}

export async function fetchNetworkSchedule(projectId, signal) {
  return readScheduleResponse(await apiFetch(`${SCHEDULE_API}/projects/${projectId}/network-schedule`, { signal }));
}

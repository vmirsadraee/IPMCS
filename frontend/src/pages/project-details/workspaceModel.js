// Presentation-only helpers. All schedule/progress/cost calculations stay in the API.
export const PROJECT_TABS = ["overview", "wbs", "schedule", "resources", "costs", "reports"];
export const SCHEDULE_VIEWS = ["recorded", "network", "gantt", "baseline", "curve", "forecast", "variance"];
export const COST_VIEWS = ["live", "budget"];

export function workspaceSelection(params) {
  const tab = PROJECT_TABS.includes(params.get("tab")) ? params.get("tab") : "overview";
  const views = tab === "schedule" ? SCHEDULE_VIEWS : tab === "costs" ? COST_VIEWS : [];
  const view = views.includes(params.get("view")) ? params.get("view") : views[0] ?? null;
  return { tab, view };
}

export function workspaceSearch(tab, view) {
  const params = new URLSearchParams();
  if (tab !== "overview" && PROJECT_TABS.includes(tab)) params.set("tab", tab);
  const views = tab === "schedule" ? SCHEDULE_VIEWS : tab === "costs" ? COST_VIEWS : [];
  if (views.includes(view) && view !== views[0]) params.set("view", view);
  return params.toString();
}

// Never convert server monetary decimal strings to binary floats.
export function formatDecimal(value) {
  if (value == null || value === "") return "—";
  const [whole, fraction] = String(value).split(".");
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (fraction ? "." + fraction : "");
}

// Iterative index retaining WBS order, stable parent identity and all descendants.
export function indexCells(tasks) {
  const rows = [], byId = new Map(), expandable = new Set();
  const stack = tasks.slice().reverse().map(task => ({task, parentId:null, depth:0}));
  while (stack.length) {
    const row = stack.pop();
    const { task, depth } = row;
    rows.push(row);
    byId.set(task.id,row);
    const children = task.children ?? [];
    if (children.length) expandable.add(task.id);
    for (let i=children.length-1;i>=0;i--) {
      stack.push({task:children[i],parentId:task.id,depth:depth+1});
    }
  }
  return { rows, byId, expandable };
}

export function ancestorIds(index, taskId) {
  const result = [];
  let row = index.byId.get(taskId);
  while (row?.parentId != null) {
    result.push(row.parentId);
    row = index.byId.get(row.parentId);
  }
  return result;
}

export function findCells(index, query) {
  const normalize = value => String(value ?? "").normalize("NFKC").toLowerCase()
    .replace(/[يى]/g,"ی").replace(/ك/g,"ک").replace(/\u200c/g," ");
  const tokens = normalize(query).trim().split(/\s+/).filter(Boolean);
  return tokens.length ? index.rows.filter(({task}) =>
    tokens.every(token => normalize(`${task.code} ${task.name}`).includes(token))) : [];
}

// Transient forecast inputs only: dates and calculations remain backend-owned.
export function scenarioInputs(edits) {
  return Object.entries(edits).flatMap(([id, fields]) => {
    const input = { task_id: Number(id) };
    if (fields.remaining !== "" && fields.remaining != null) input.remaining_days = Number(fields.remaining);
    if (fields.release) input.not_before = fields.release;
    return Object.keys(input).length > 1 ? [input] : [];
  });
}

export function forecastVersion(selected, versions) {
  if(selected===""||versions.some(row=>String(row.version)===selected))return selected;
  return versions[0]?.version?String(versions[0].version):"";
}

// Presentation filters never change the tree or the server's rollups.
// One reverse-preorder pass preserves ancestor context, even for deep trees.
export function filterCellTree(index, query, filter = "all", pinned = []) {
  const active = Boolean(query.trim()) || filter !== "all";
  if (!active) return { active, visibleIds:null, matchIds:null, count:index.rows.length };
  const searchIds = query.trim() ? new Set(findCells(index, query).map(row => row.task.id)) : null;
  const matchIds = new Set(index.rows.filter(({task}) => {
    if (searchIds && !searchIds.has(task.id)) return false;
    if (filter === "execution") return task.cell_type === "leaf" && task.progress_type !== "weighted" && !task.children?.length;
    if (filter === "review") return (
      (task.progress_status != null && !["valid","empty"].includes(task.progress_status)) ||
      ["invalid","incomplete"].includes(task.planned_schedule_status) ||
      ["invalid","incomplete"].includes(task.actual_schedule_status)
    );
    return filter === "all" || task.status === filter;
  }).map(({task}) => task.id));
  const visibleIds = new Set([...matchIds,...pinned.filter(id=>index.byId.has(id))]);
  for(let i=index.rows.length-1;i>=0;i--){
    const {task,parentId}=index.rows[i];
    if(visibleIds.has(task.id)&&parentId!=null)visibleIds.add(parentId);
  }
  return {active,visibleIds,matchIds,count:matchIds.size};
}

export function visibleProjects(projects, query, status) {
  const matches = query.trim() ? new Set(findCells(indexCells(projects),query).map(({task})=>task.id)) : null;
  return projects.filter(row=>(status==="all"||row.status===status)&&(!matches||matches.has(row.id)))
    .sort((a,b)=>String(a.code??"").localeCompare(String(b.code??"")));
}

export function selectedProject(projects, requested) {
  return projects.find(row=>String(row.id)===String(requested)) ?? projects[0] ?? null;
}

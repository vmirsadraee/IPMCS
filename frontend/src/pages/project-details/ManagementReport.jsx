import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../../context/authContext.js";
import { useLanguage } from "../../context/LanguageContext.jsx";
import { progressIssue, readScheduleResponse } from "./utils.js";
import "./ManagementReport.css";

const words = {
  title: ["Management report", "گزارش مدیریتی پروژه"],
  refresh: ["Refresh report", "به‌روزرسانی گزارش"],
  excel: ["Export Excel", "خروجی اکسل"],
  print: ["Print / Save PDF", "چاپ / ذخیره PDF"],
  basis: ["Latest accepted schedule and budget versions; live recorded data.", "آخرین نسخه‌های مصوب برنامه و بودجه؛ اطلاعات ثبت‌شده جاری."],
  liveProgress: ["Physical progress (live weights)", "پیشرفت فیزیکی (وزن جاری)"],
  plannedFinish: ["Recorded planned finish", "پایان برنامه جاری"],
  baselineFinish: ["Baseline finish", "پایان برنامه مبنا"],
  slip: ["Finish difference (calendar days)", "اختلاف پایان (روز تقویمی)"],
  comparison: ["Physical progress comparison", "مقایسه پیشرفت فیزیکی"],
  baseline: ["Schedule baseline", "برنامه مبنا"],
  budget: ["Approved budget", "بودجه مصوب"],
  noBaseline: ["No accepted schedule baseline", "برنامه مبنای مصوب موجود نیست"],
  noBudget: ["No approved cost budget", "بودجه مصوب موجود نیست"],
  frozen: ["All comparison percentages use frozen baseline weights and uniform working-day loading.", "تمام درصدهای مقایسه بر اساس وزن ثابت مبنا و توزیع یکنواخت در روزهای کاری است."],
  actual: ["Recorded actual cost", "هزینه واقعی ثبت‌شده"],
  plan: ["Current planned cost", "هزینه برنامه جاری"],
  planChange: ["Matched plan − budget", "برنامه هم‌دامنه منهای بودجه"],
  outsidePlan: ["Plan outside budget scope", "برنامه خارج از دامنه بودجه"],
  outsideActual: ["Actual outside budget scope", "هزینه واقعی خارج از دامنه بودجه"],
  remaining: ["Budget − matched actual", "بودجه منهای هزینه واقعی هم‌دامنه"],
  costNote: ["Recorded resource allocations and active usage only. Budget minus actual is not savings or earned-value cost variance.", "فقط تخصیص منابع و مصرف فعال ثبت‌شده. بودجه منهای هزینه واقعی به معنای صرفه‌جویی یا انحراف ارزش کسب‌شده نیست."],
  noCost: ["No currency or resource cost ledger has been set up.", "واحد پول یا دفتر هزینه منابع تعریف نشده است."],
  partial: ["Incomplete allocation coverage; unallocated execution cells are not assumed free.", "پوشش تخصیص ناقص است؛ سلول‌های بدون تخصیص رایگان فرض نمی‌شوند."],
  budgetPartial: ["Accepted budget covers partial scope.", "بودجه مصوب تنها بخشی از دامنه را پوشش می‌دهد."],
  budgetScope: ["The live hierarchy or allocation scope differs from the accepted budget; see the budget comparison.", "ساختار جاری یا دامنه تخصیص با بودجه مصوب متفاوت است؛ مقایسه بودجه را بررسی کنید."],
  scheduleIssue: ["The recorded schedule is incomplete or invalid; finish comparison may be unavailable.", "برنامه ثبت‌شده ناقص یا نامعتبر است؛ ممکن است مقایسه پایان ممکن نباشد."],
  allocations: ["Cells with allocations", "سلول‌های دارای تخصیص"],
  usage: ["Cells with active usage", "سلول‌های دارای مصرف فعال"],
  details: ["Current cellular WBS", "ساختار سلولی جاری"],
  all: ["All levels", "همه سطوح"],
  roots: ["Top-level cells", "سلول‌های سطح اول"],
  leaves: ["Execution cells", "سلول‌های اجرایی"],
  rollup: ["Summary rows include descendants; do not sum them with individual activities.", "ردیف‌های تجمیعی شامل زیرسلول‌ها هستند؛ آن‌ها را با فعالیت‌های منفرد جمع نکنید."],
  forecast: ["Forecast scenarios are not included because their estimates are temporary.", "سناریوهای پیش‌بینی به دلیل موقت بودن فرضیات در گزارش ثبت نشده‌اند."],
  stale: ["Report changed. Refresh it before exporting.", "اطلاعات گزارش تغییر کرده است. پیش از خروجی آن را به‌روزرسانی کنید."],
  loading: ["Loading management report…", "در حال بارگذاری گزارش مدیریتی…"],
  failure: ["Could not load or export the report.", "بارگذاری یا خروجی گزارش ناموفق بود."],
  issues: ["Data checks", "کنترل‌های اطلاعات"],
  empty: ["No cells recorded.", "سلولی ثبت نشده است."],
  reportDate: ["Data date (UTC)", "تاریخ داده‌ها (UTC)"],
  level: ["Level", "سطح"],
  cell: ["WBS / Activity", "سلول / فعالیت"],
  progress: ["Progress", "پیشرفت"],
  dates: ["Planned dates", "تاریخ برنامه"],
  actualDates: ["Actual dates", "تاریخ واقعی"],
  costs: ["Resource costs", "هزینه منابع"],
  code: ["Code", "کد"],
  resource: ["Resource / unit", "منبع / واحد"],
  quantity: ["Planned / actual quantity", "مقدار برنامه / واقعی"],
  resourceTotals: ["Resource totals", "جمع منابع"],
};

function decimal(value) {
  if (value == null) return "—";
  // Preserve the server's decimal currency string, including values above
  // Number.MAX_SAFE_INTEGER; only insert grouping separators.
  return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}
const percent = value => value == null ? "—" : `${Number(value).toFixed(2)}%`;
const signed = value => value == null ? "—" : `${value > 0 ? "+" : ""}${Number(value).toFixed(2)}`;
const date = value => value ?? "—";

export default function ManagementReport({ projectId, t, switchTab }) {
  const { language } = useLanguage();
  const l = key => words[key][language === "fa" ? 1 : 0];
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [level, setLevel] = useState("roots");
  const [exporting, setExporting] = useState(false);
  const exportController = useRef(null);
  const url = `/api/projects/${projectId}/management-report`;

  useEffect(() => {
    const controller = new AbortController();
    apiFetch(url, { signal: controller.signal }).then(readScheduleResponse)
      .then(data => { if (!controller.signal.aborted) setReport(data); })
      .catch(() => { if (!controller.signal.aborted) setError("failure"); });
    return () => { controller.abort(); exportController.current?.abort(); };
  }, [url, refresh]);

  function reload() {
    setReport(null); setError(""); setExporting(false); setRefresh(value => value + 1);
  }

  async function excel() {
    const controller = new AbortController();
    exportController.current = controller;
    setExporting(true); setError("");
    try {
      const response = await apiFetch(`${url}/excel?expected_digest=${encodeURIComponent(report.digest)}`,
        { signal: controller.signal });
      if (response.status === 409) { setReport(null); setError("stale"); return; }
      if (!response.ok) throw new Error("Export failed");
      const blob = await response.blob();
      if (controller.signal.aborted) return;
      const link = document.createElement("a");
      const href = URL.createObjectURL(blob);
      link.href = href; link.download = `IPMCS-project-${projectId}-report.xlsx`;
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(href), 1000);
    } catch { if (!controller.signal.aborted) setError("failure"); }
    finally { if (!controller.signal.aborted) setExporting(false); }
  }

  const metrics = items => <dl className="management-metrics">{items.map(([label, value, tone]) =>
    <div key={label}><dt>{label}</dt><dd className={tone ? "management-deficit" : undefined}><bdi>{value}</bdi></dd></div>)}</dl>;
  const v = report?.variance?.summary;
  const c = report?.cost;
  const b = report?.budget_comparison?.summary;
  const issues = report ? [...new Set([
    ...(report.progress.status !== "valid" && report.progress.status !== "empty" ?
      [progressIssue(t, report.progress.status, report.progress.root_weight) || report.progress.status] : []),
    ...(report.schedule.status !== "complete" ? [l("scheduleIssue")] : []),
    ...(!report.baseline ? [l("noBaseline")] : []),
    ...(!report.budget ? [l("noBudget")] : []),
    ...(!c.currency ? [l("noCost")] : []),
    ...(c.assigned_leaf_count < c.leaf_count ? [l("partial")] : []),
    ...(report.budget?.partial ? [l("budgetPartial")] : []),
    ...(report.budget_comparison && (report.budget_comparison.changed_cell_count ||
        report.budget_comparison.new_cell_count || report.budget_comparison.removed_allocation_count ||
        b.outside_budget_plan !== "0.00" || b.outside_budget_actual !== "0.00") ? [l("budgetScope")] : []),
    ...["weight_issues", "current_issues", "actual_issues", "warnings"].flatMap(kind =>
      (report.variance?.[kind] ?? []).map(i => `${t("curveIssue_" + i.code)}${i.task_id == null ? "" :
        " · " + (report.variance.task_names[i.task_id] ?? i.task_id)}`)),
  ])] : [];
  const rows = report?.wbs.filter(row => level === "all" ||
    (level === "roots" ? row.parent_task_id == null : row.execution_leaf)) ?? [];
  const money = value => c?.currency ? decimal(value) : "—";

  return <section className="management-report">
    <div className="management-heading">
      <div><h2>{l("title")}</h2><p>{l("basis")}</p></div>
      <div className="management-controls">
        <button type="button" className="secondary-button" disabled={exporting} onClick={reload}>{l("refresh")}</button>
        <button type="button" className="primary-button" disabled={!report || exporting} onClick={excel}>{l("excel")}</button>
        <button type="button" className="secondary-button" disabled={!report || exporting} onClick={() => window.print()}>{l("print")}</button>
      </div>
    </div>
    {error && <p role="alert" className="network-issues">{l(error)}</p>}
    {!report && !error && <p role="status">{l("loading")}</p>}
    {report && <>
      <div className="management-identity"><strong dir="auto">{report.project.name}</strong>
        <span><bdi>{report.project.code}</bdi> · {l("reportDate")}: <bdi>{report.data_date}</bdi></span>
      </div>
      {metrics([[l("liveProgress"), percent(report.progress.percent)], [l("plannedFinish"), date(report.schedule.planned_finish)],
        [l("baselineFinish"), date(report.baseline?.planned_finish)], [l("slip"), signed(report.schedule.finish_slip_days), report.schedule.finish_slip_days > 0]])}
      {issues.length > 0 && <div className="management-issues"><strong>{l("issues")} ({issues.length})</strong>
        <ul>{issues.map(issue => <li key={issue}>{issue}</li>)}</ul></div>}

      <h3>{l("comparison")}</h3>
      {report.baseline ? <>
        <p>{l("baseline")}: <bdi>V{report.baseline.version} · {report.baseline.title}</bdi></p>
        {metrics([[t("curveBaseline"), percent(v.baseline_percent)], [t("curveCurrent"), percent(v.current_percent)],
          [t("curveLive"), percent(v.actual_percent)], [t("varianceNetGap"), signed(v.net_gap_pp), v.net_gap_pp > 0],
          [t("variancePlanShift"), signed(v.plan_shift_pp)], [t("varianceExecutionGap"), signed(v.execution_gap_pp)]])}
        <p className="management-note">{l("frozen")}</p>
      </> : <p>{l("noBaseline")}</p>}
      <h3>{l("costs")}{c.currency && <> · <bdi>{c.currency}</bdi></>}</h3>
      {metrics([[l("plan"), money(c.planned_cost)], [l("actual"), money(c.actual_cost)],
        [l("allocations"), `${c.assigned_leaf_count} / ${c.leaf_count}`], [l("usage"), `${c.recorded_leaf_count} / ${c.leaf_count}`]])}
      {b && <>
        <p>{l("budget")}: <bdi>V{report.budget.version} · {report.budget.title}</bdi></p>
        {metrics([[l("budget"), money(b.budget_cost)], [l("planChange"), money(b.plan_change), b.plan_change > 0],
          [l("remaining"), money(b.unspent_budget)], [l("outsidePlan"), money(b.outside_budget_plan)],
          [l("outsideActual"), money(b.outside_budget_actual)]])}
      </>}
      <p className="management-note">{l("costNote")}</p>
      <div className="management-heading"><h3>{l("details")}</h3>
        <label className="management-controls">{l("level")} <select value={level} onChange={e => setLevel(e.target.value)}>
          {["roots", "all", "leaves"].map(key => <option value={key} key={key}>{l(key)}</option>)}
        </select></label>
      </div>
      <p className="management-note">{l("rollup")}</p>
      <div className="management-table"><table>
        <thead><tr>{["cell", "progress", "dates", "actualDates", "plan", "actual"].map(key => <th key={key}>{l(key)}</th>)}</tr></thead>
        <tbody>{rows.map(row => <tr key={row.task_id} className={row.composite ? "management-summary-row" : undefined}>
          <td style={{ paddingInlineStart: `${8 + (level === "all" ? Math.min(row.depth, 12) * 12 : 0)}px` }}><bdi>{row.code} · {row.name}</bdi></td>
          <td><bdi>{percent(row.progress)}</bdi></td>
          <td><bdi>{date(row.planned_start)} — {date(row.planned_finish)}</bdi></td>
          <td><bdi>{date(row.actual_start)} — {date(row.actual_finish)}</bdi></td>
          <td><bdi>{money(row.planned_cost)}</bdi></td><td><bdi>{money(row.actual_cost)}</bdi></td>
        </tr>)}</tbody>
      </table>{!rows.length && <p>{l("empty")}</p>}</div>
      {report.resources.length > 0 && <>
        <h3>{l("resourceTotals")}</h3>
        <div className="management-table"><table>
          <thead><tr>{["code","resource","quantity","plan","actual"].map(key => <th key={key}>{l(key)}</th>)}</tr></thead>
          <tbody>{report.resources.map(row => <tr key={row.id}><td><bdi>{row.code}</bdi></td><td><bdi>{row.name} · {row.unit}</bdi></td>
            <td><bdi>{decimal(row.planned_quantity)} / {decimal(row.actual_quantity)}</bdi></td>
            <td><bdi>{money(row.planned_cost)}</bdi></td><td><bdi>{money(row.actual_cost)}</bdi></td></tr>)}</tbody>
        </table></div>
      </>}
      <p className="management-note">{l("forecast")}</p>
      <div className="management-controls management-links">
        <button className="secondary-button" onClick={() => switchTab("schedule", "variance")}>{t("varianceTitle")}</button>
        <button className="secondary-button" onClick={() => switchTab("schedule", "curve")}>{t("curveTitle")}</button>
        <button className="secondary-button" onClick={() => switchTab("schedule", "gantt")}>{t("ganttTitle")}</button>
        <button className="secondary-button" onClick={() => switchTab("schedule", "forecast")}>{t("forecastTitle")}</button>
        <button className="secondary-button" onClick={() => switchTab("costs", "budget")}>{t("budgetVersion")}</button>
        <button className="secondary-button" onClick={() => switchTab("costs", "live")}>{t("budgetLiveCosts")}</button>
      </div>
    </>}
  </section>;
}

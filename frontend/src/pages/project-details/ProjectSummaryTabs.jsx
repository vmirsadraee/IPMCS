import { apiFetch } from "../../context/authContext.js";
import { useEffect, useState } from "react";
import { clampProgress, progressIssue, SCHEDULE_API, readScheduleResponse } from "./utils";
import { formatDecimal } from "./workspaceModel";

const get = (url,signal) => apiFetch(url,{signal}).then(readScheduleResponse);
const percent = value => value == null ? "—" : `${value.toFixed(2)}%`;
const signed = value => value == null ? "—" : `${value >= .005 ? "+" : ""}${Math.abs(value)<.005?"0.00":value.toFixed(2)}`;

function Metric({label,value,tone}){
  return <div className="workspace-metric">
    <span>{label}</span><strong className={tone}><bdi>{value}</bdi></strong>
  </div>;
}

function SectionHeading({title,action,onAction}){
  return <div className="workspace-section-heading"><h2>{title}</h2>
    {action&&<button type="button" className="workspace-link" onClick={onAction}>{action} <span aria-hidden="true">›</span></button>}</div>;
}

function Overview({project,overallProgress,totalWeight,progressStatus,topLevelTaskCount,t,wbsTasks,cellIndex,openTask,switchTab}){
  const [schedule,setSchedule]=useState(null);
  const [costs,setCosts]=useState(null);
  const [revision,setRevision]=useState(0);
  const base=`${SCHEDULE_API}/projects/${project.id}`;
  useEffect(()=>{
    const controller=new AbortController();
    const signal=controller.signal;
    // Use the latest accepted versions only. These requests never accept or apply a baseline.
    async function scheduleData(){
      const versions=await get(base+"/schedule-baselines",signal);
      if(!versions.length)return {status:"empty"};
      const version=versions[0];
      const result=await get(`${base}/schedule-baselines/${version.version}/cellular-variance`,signal);
      return {status:"ready",version,result};
    }
    async function costData(){
      const versions=await get(base+"/cost-budgets",signal);
      if(versions.length){
        const version=versions[0];
        const detail=await get(`${base}/cost-budgets/${version.version}`,signal);
        return {status:"ready",version,detail,coverage:detail.comparison.current_coverage,currency:detail.snapshot.currency};
      }
      const resource=await get(base+"/resources",signal);
      return {status:"ready",coverage:resource.summary,currency:resource.currency};
    }
    scheduleData().then(result=>{if(!signal.aborted)setSchedule(result);})
      .catch(error=>{if(!signal.aborted)setSchedule({status:"error",message:error.message});});
    costData().then(result=>{if(!signal.aborted)setCosts(result);})
      .catch(error=>{if(!signal.aborted)setCosts({status:"error",message:error.message});});
    return ()=>controller.abort();
  },[base,revision]);
  function refresh(){setSchedule(null);setCosts(null);setRevision(n=>n+1);}
  const leaves=cellIndex.rows.filter(({task})=>!task.children?.length&&task.progress_type!=="weighted"&&task.cell_type!=="composite");
  const completed=leaves.filter(({task})=>task.status==="completed").length;
  const s=schedule?.result?.summary;
  const c=costs?.detail?.comparison?.summary;
  const coverage=costs?.coverage;
  const blockedSchedule=schedule?.status==="ready"&&[schedule.result.weight_issues,schedule.result.current_issues,schedule.result.actual_issues,schedule.result.warnings].some(group=>group?.length);
  return <div className="workspace-overview">
    <div className="workspace-section-heading workspace-overview-heading">
      <h2>{t("projectOverview")}</h2>
      <button type="button" className="secondary-button" onClick={refresh}>{t("workspaceRefresh")}</button>
    </div>
    <section className="workspace-hero">
      <div className="workspace-progress-main">
        <p>{t("ganttPhysicalProgress")}</p>
        <div className="workspace-progress-number"><bdi>{percent(overallProgress)}</bdi></div>
        {overallProgress!=null?<div className="workspace-progress-track" role="progressbar" aria-label={t("ganttPhysicalProgress")}
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={overallProgress}><span style={{width:`${overallProgress}%`}}/></div>:
          <p className="workspace-note">{progressIssue(t,progressStatus,totalWeight)||t("cellProgressUnavailable")}</p>}
        <button type="button" className="workspace-hero-link" onClick={()=>switchTab("wbs")}>{t("workspaceOpenWbs")} <span aria-hidden="true">›</span></button>
      </div>
      <div className="workspace-hero-metrics">
        <Metric label={t("workspaceExecutionCells")} value={leaves.length}/>
        <Metric label={t("workspaceCompletedCells")} value={`${completed} / ${leaves.length}`}/>
        <Metric label={t("topLevelTasks")} value={topLevelTaskCount}/>
        <Metric label={t("totalWeight")} value={Number.isFinite(totalWeight)?`${totalWeight.toFixed(1)}%`:"—"}/>
      </div>
    </section>
    <div className="workspace-analysis-grid">
      <section className="workspace-panel">
        <SectionHeading title={t("workspaceScheduleControl")} action={t("varianceTitle")} onAction={()=>switchTab("schedule","variance")}/>
        {!schedule?<p role="status" className="workspace-muted">{t("networkLoading")}</p>:
          schedule.status==="error"?<p role="alert" className="workspace-warning">{t("workspaceDataUnavailable")}: {schedule.message}</p>:
          schedule.status==="empty"?<><p className="workspace-note">{t("curveRequiresBaseline")}</p><button className="secondary-button" type="button" onClick={()=>switchTab("schedule","baseline")}>{t("baselineTitleTab")}</button></>:
          <>
            <p className="workspace-muted"><bdi>V{schedule.version.version}</bdi> · {t("curveDataDate")}: <bdi>{schedule.result.as_of_date} UTC</bdi></p>
            <div className="workspace-progress-comparison">
              {[["curveBaseline",s.baseline_percent,"baseline"],["curveCurrent",s.current_percent,"current"],["curveLive",s.actual_percent,"actual"]].map(([label,value,kind])=><div key={label}>
                <div><span>{t(label)}</span><strong><bdi>{percent(value)}</bdi></strong></div>
                <div className="workspace-comparison-track"><span className={kind} style={{width:`${clampProgress(value)??0}%`}}/></div>
              </div>)}
            </div>
            <div className="workspace-metric-grid compact">
              <Metric label={t("varianceNetGap")} value={signed(s.net_gap_pp)} tone={s.net_gap_pp>=.005?"workspace-negative":s.net_gap_pp<=-.005?"workspace-positive":undefined}/>
              <Metric label={t("workspaceBaselineFinish")} value={schedule.version.planned_finish??"—"}/>
            </div>
            {blockedSchedule&&<p className="workspace-warning">{t("workspaceReviewDiagnostics")}</p>}
            <p className="workspace-muted">{t("workspaceFrozenWeights")}</p>
          </>}
        <div className="workspace-shortcuts">
          <button type="button" onClick={()=>switchTab("schedule","gantt")}>{t("ganttTitle")}</button>
          <button type="button" onClick={()=>switchTab("schedule","curve")}>{t("curveTitle")}</button>
          <button type="button" onClick={()=>switchTab("schedule","forecast")}>{t("forecastTitle")}</button>
        </div>
      </section>
      <section className="workspace-panel">
        <SectionHeading title={t("workspaceCostControl")} action={t("budgetVersion")} onAction={()=>switchTab("costs","budget")}/>
        {!costs?<p role="status" className="workspace-muted">{t("networkLoading")}</p>:
          costs.status==="error"?<p role="alert" className="workspace-warning">{t("workspaceDataUnavailable")}: {costs.message}</p>:
          !costs.currency?<p className="workspace-note">{t("resourceCurrencyRequired")}</p>:
          <>
            <p className="workspace-muted"><bdi>{costs.currency}</bdi>{costs.version&&<> · <bdi>V{costs.version.version}</bdi></>} · {t("resourceAssignedCoverage")}: <bdi>{coverage.assigned_leaf_count} / {coverage.leaf_count}</bdi></p>
            <div className="workspace-metric-grid money-grid">
              <Metric label={t("workspaceApprovedBudget")} value={formatDecimal(c?.budget_cost)}/>
              <Metric label={t("resourcePlanCost")} value={formatDecimal(c?.current_plan_cost??coverage.planned_cost)}/>
              <Metric label={t("resourceActualCost")} value={formatDecimal(c?.actual_cost??coverage.actual_cost)}/>
              {c&&<Metric label={t("budgetPlanChange")} value={formatDecimal(c.plan_change)}/>}
            </div>
            {costs.detail?.snapshot.partial&&<p className="workspace-warning">{t("budgetPartial")}</p>}
            {coverage.assigned_leaf_count<coverage.leaf_count&&!costs.detail?.snapshot.partial&&<p className="workspace-warning">{t("resourcePartialCoverage")}</p>}
            {c&&costs.detail.comparison.outside_budget.length>0&&<p className="workspace-warning">{t("budgetOutsideAllocations")}: {costs.detail.comparison.outside_budget.length}</p>}
            {!c&&<p className="workspace-muted">{t("budgetNoVersion")}</p>}
          </>}
        <div className="workspace-shortcuts">
          <button type="button" onClick={()=>switchTab("resources")}>{t("resources")}</button>
          <button type="button" onClick={()=>switchTab("costs","live")}>{t("budgetLiveCosts")}</button>
        </div>
      </section>
    </div>

    <section className="workspace-panel workspace-cell-panel">
      <SectionHeading title={t("workspaceMainCells")} action={t("workspaceOpenWbs")} onAction={()=>switchTab("wbs")}/>
      {!wbsTasks.length?<p className="workspace-note">{t("noTasks")}</p>:
        <div className="workspace-cell-list">{wbsTasks.map(task=>{
          const p=clampProgress(task.progress);
          return <button type="button" className="workspace-cell-row" key={task.id} onClick={()=>openTask(task)}>
            <span className="workspace-cell-identity"><small><bdi>{task.code}</bdi></small><strong dir="auto">{task.name}</strong></span>
            <span className="workspace-cell-progress"><span className="workspace-comparison-track"><span className="current" style={{width:`${p??0}%`}}/></span><bdi>{percent(p)}</bdi></span>
            <span className="workspace-cell-weight"><bdi>{task.weight??"—"}%</bdi><small>{t("weight")}</small></span>
            <span className={`status-badge status-${task.status}`}>{t(task.status)}</span><span className="workspace-arrow" aria-hidden="true">›</span>
          </button>;
        })}</div>}
    </section>
    <details className="workspace-panel workspace-project-information">
      <summary>{t("projectInformation")}</summary>
      <div className="workspace-metric-grid compact">
        <Metric label={t("code")} value={project.code??"—"}/>
        <Metric label={t("projectStartDate")} value={project.start_date??"—"}/>
        <Metric label={t("status")} value={t(project.status)}/>
      </div>
      <p dir="auto">{project.description||t("noDescription")}</p>
    </details>
  </div>;
}

const reportLinks = [
  ["varianceTitle","workspaceReportVariance","schedule","variance"],
  ["curveTitle","workspaceReportCurve","schedule","curve"],
  ["ganttTitle","workspaceReportGantt","schedule","gantt"],
  ["forecastTitle","workspaceReportForecast","schedule","forecast"],
  ["budgetVersion","workspaceReportBudget","costs","budget"],
  ["budgetLiveCosts","workspaceReportCost","costs","live"],
];

export default function ProjectSummaryTabs(props){
  const {activeTab,t,switchTab}=props;
  if(activeTab==="overview")return <Overview {...props}/>;
  if(activeTab==="reports")return <section className="workspace-reports">
    <h2>{t("workspaceReports")}</h2>
    <div className="workspace-report-grid">{reportLinks.map(([label,description,tab,view])=><button type="button" key={label} className="workspace-report-card" onClick={()=>switchTab(tab,view)}>
      <strong>{t(label)} <span aria-hidden="true">›</span></strong><span>{t(description)}</span>
    </button>)}</div>
  </section>;
  return null;
}

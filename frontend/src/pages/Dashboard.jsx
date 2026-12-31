import { apiFetch } from "../context/authContext.js";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext";
import PersonalDemo from "../components/PersonalDemo";
import { SCHEDULE_API, readScheduleResponse, progressIssue } from "./project-details/utils";
import { formatDecimal, selectedProject, visibleProjects } from "./project-details/workspaceModel";

const get = (path,signal) => apiFetch(SCHEDULE_API+path,{signal}).then(readScheduleResponse);
const percent = value => value == null ? "—" : `${Number(value).toFixed(2)}%`;
const signed = value => value == null ? "—" : `${value>0?"+":""}${Number(value).toFixed(2)}`;
const categories = [
  ["active","activeProjects","active_projects"],
  ["planning","planningProjects","planning_projects"],
  ["completed","completedProjects","completed_projects"],
  ["on_hold","onHoldProjects","on_hold_projects"],
];

function Metric({label,value,alert=false}){
  return <div className="workspace-metric"><span>{label}</span><strong className={alert?"workspace-negative":undefined}><bdi>{value??"—"}</bdi></strong></div>;
}

function ProjectPreview({project,t}){
  const [report,setReport]=useState(null);
  const [error,setError]=useState("");
  useEffect(()=>{
    const controller=new AbortController();
    get(`/projects/${project.id}/management-report`,controller.signal).then(result=>{
      if(!controller.signal.aborted)setReport(result);
    }).catch(err=>{if(!controller.signal.aborted)setError(err.message);});
    return ()=>controller.abort();
  },[project.id]);
  const path=`/projects/${project.id}`;
  const v=report?.variance?.summary,c=report?.cost,b=report?.budget_comparison?.summary;
  const money=value=>c?.currency?formatDecimal(value):"—";
  const progress=report?.progress;
  return <section className="workspace-panel workspace-dashboard-preview">
    <div className="workspace-section-heading">
      <div className="workspace-cell-identity"><small><bdi>{project.code}</bdi> · {t("workspaceSelectedProject")}</small><h2 dir="auto">{project.name}</h2></div>
      <Link to={path} className="primary-button">{t("viewDetails")} <span aria-hidden="true">›</span></Link>
    </div>
    {error?<p className="workspace-warning" role="alert">{t("workspaceDataUnavailable")}: {error}</p>:
      !report?<p role="status" className="workspace-muted">{t("loadingProject")}</p>:<>
      <p className="workspace-muted">{t("curveDataDate")}: <bdi>{report.data_date} UTC</bdi></p>
      <div className="workspace-metric-grid compact">
        <Metric label={t("workspaceLiveProgress")} value={progress.status==="empty"?"—":percent(progress.percent)}/>
        <Metric label={t("schedulePlannedFinish")} value={report.schedule.status==="complete"?report.schedule.planned_finish:null}/>
        <Metric label={t("workspaceBaselineFinish")} value={report.baseline?.planned_finish}/>
        <Metric label={t("workspaceFinishDifference")} value={signed(report.schedule.finish_slip_days)} alert={report.schedule.finish_slip_days>0}/>
      </div>
      {progress.status!=="valid"&&progress.status!=="empty"&&<p className="workspace-warning">{progressIssue(t,progress.status,progress.root_weight)||t("cellProgressUnavailable")}</p>}
      {report.schedule.status!=="complete"&&<p className="workspace-note">{t("workspaceIncompleteSchedule")}</p>}
      <h3>{t("workspaceScheduleControl")}</h3>
      {report.baseline&&v?<>
        <p className="workspace-muted"><bdi>V{report.baseline.version}</bdi> · {t("workspaceFrozenWeights")}</p>
        <div className="workspace-progress-comparison">
          {[["curveBaseline",v.baseline_percent,"baseline"],["curveCurrent",v.current_percent,"current"],["curveLive",v.actual_percent,"actual"]].map(([label,value,kind])=><div key={label}>
            <div><span>{t(label)}</span><strong><bdi>{percent(value)}</bdi></strong></div>
            {value!=null&&<div className="workspace-comparison-track"><span className={kind} style={{width:`${Math.min(100,Math.max(0,Number(value)))}%`}}/></div>}
          </div>)}
        </div>
        <Metric label={t("varianceNetGap")} value={signed(v.net_gap_pp)} alert={v.net_gap_pp>0}/>
        {["weight_issues","actual_issues","current_issues","warnings"].some(key=>report.variance[key]?.length>0)&&<p className="workspace-warning">{t("workspaceReviewDiagnostics")}</p>}
      </>:<p className="workspace-note">{t("curveRequiresBaseline")}</p>}
      <h3>{t("workspaceCostControl")}{c?.currency&&<> · <bdi>{c.currency}</bdi></>}</h3>
      {c?.currency?<><div className="workspace-metric-grid money-grid">
        <Metric label={t("workspaceApprovedBudget")} value={money(b?.budget_cost)}/>
        <Metric label={t("resourcePlanCost")} value={money(c.planned_cost)}/>
        <Metric label={t("resourceActualCost")} value={money(c.actual_cost)}/>
        <Metric label={t("resourceAssignedCoverage")} value={`${c.assigned_leaf_count} / ${c.leaf_count}`}/>
      </div>
      {report.budget?.partial&&<p className="workspace-warning">{t("budgetPartial")}</p>}
      {c.assigned_leaf_count<c.leaf_count&&<p className="workspace-warning">{t("resourcePartialCoverage")}</p>}
      </>:<p className="workspace-note">{t("resourceCurrencyRequired")}</p>}
      <div className="workspace-shortcuts workspace-dashboard-links">
        <Link to={path+"?tab=wbs"}>{t("workspaceOpenWbs")}</Link>
        <Link to={path+"?tab=schedule&view=gantt"}>{t("ganttTitle")}</Link>
        <Link to={path+"?tab=costs&view=budget"}>{t("workspaceApprovedBudget")}</Link>
        <Link to={path+"?tab=reports"}>{t("reports")}</Link>
      </div>
    </>}
  </section>;
}

export default function Dashboard(){
  const {t}=useLanguage();
  const [data,setData]=useState(null);
  const [error,setError]=useState("");
  const [refresh,setRefresh]=useState(0);
  const [status,setStatus]=useState("all");
  const [query,setQuery]=useState("");
  const [requested,setRequested]=useState(null);
  function reload(){setData(null);setError("");setRefresh(n=>n+1);}
  useEffect(()=>{
    const controller=new AbortController();
    const signal=controller.signal;
    Promise.all([get("/dashboard/summary",signal),get("/projects",signal)]).then(([summary,projects])=>{
      if(!signal.aborted)setData({summary,projects});
    }).catch(err=>{if(!signal.aborted)setError(err.message);});
    return ()=>controller.abort();
  },[refresh]);
  // Recheck the visible project list before displaying a report again after
  // switching windows. A revoked project must not leave a stale preview.
  useEffect(()=>{
    const check=()=>{setData(null);setError("");setRefresh(n=>n+1);};
    window.addEventListener("focus",check);
    return ()=>window.removeEventListener("focus",check);
  },[]);
  const summary=data?.summary;
  const filtered=useMemo(()=>visibleProjects(data?.projects??[],query,status),[data,query,status]);
  const project=selectedProject(filtered,requested);
  return <div className="dashboard-page workspace-dashboard">
    <div className="page-header"><div><h1>{t("dashboard")}</h1><p>{t("dashboardDescription")}</p></div>
      <div className="project-details-actions"><button type="button" className="secondary-button" onClick={reload}>{t("workspaceRefreshDashboard")}</button>
      <Link to="/projects" className="primary-button">{t("workspaceAllProjects")} <span aria-hidden="true">›</span></Link></div>
    </div>
    <PersonalDemo onChange={reload}/>
    {error?<div className="workspace-panel"><p role="alert" className="workspace-warning">{t("backendError")}: {error}</p>
      <button className="secondary-button" type="button" onClick={reload}>{t("workspaceRetry")}</button></div>:
      !data?<p role="status" className="projects-message">{t("loadingProjects")}</p>:<>
      <section className="workspace-portfolio-cards" aria-label={t("projectOverview")}>
        <button type="button" className="workspace-portfolio-total workspace-portfolio-choice" aria-pressed={status==="all"} onClick={()=>setStatus("all")}><span>{t("totalProjects")}</span><strong>{summary.total_projects}</strong></button>
        {categories.map(([kind,label,key])=><button type="button" className="workspace-portfolio-stat workspace-portfolio-choice" aria-pressed={status===kind} onClick={()=>setStatus(kind)} key={kind}><span><i className={`workspace-status-dot ${kind}`}/>{t(label)}</span><strong>{summary[key]}</strong></button>)}
      </section>
      <section className="workspace-panel workspace-portfolio-status">
        <h2>{t("projectStatusDistribution")}</h2>
        <div className="workspace-distribution" role="img" aria-label={categories.map(([,label,key])=>`${t(label)}: ${summary[key]}`).join("; ")}>
          {categories.map(([kind,,key])=><span key={kind} className={kind} style={{width:`${summary.total_projects?summary[key]/summary.total_projects*100:0}%`}}/>)}
        </div>
        <div className="workspace-distribution-labels">{categories.map(([kind,label,key])=><span key={kind}><i className={`workspace-status-dot ${kind}`}/>{t(label)} <bdi>{summary[key]}</bdi></span>)}</div>
      </section>
      <div className="workspace-dashboard-grid">
        <section className="workspace-panel workspace-dashboard-projects">
          <div className="workspace-section-heading"><h2>{t("projects")}</h2><small role="status"><bdi>{filtered.length} / {data.projects.length}</bdi></small></div>
          <label className="workspace-dashboard-search">{t("searchProjects")}<input type="search" value={query} onChange={event=>setQuery(event.target.value)} placeholder={t("workspaceFindCellHint")}/></label>
          {!filtered.length?<p className="workspace-note">{t(data.projects.length?"workspaceNoMatches":"noProjects")}</p>:
            <div className="workspace-project-list">{filtered.map(item=><button type="button" className="workspace-project-row workspace-dashboard-row" aria-pressed={project?.id===item.id} key={item.id} onClick={()=>setRequested(item.id)}>
              <span className="workspace-project-monogram" aria-hidden="true">{String(item.code||"P").slice(0,2).toUpperCase()}</span>
              <span className="workspace-cell-identity"><small><bdi>{item.code}</bdi></small><strong dir="auto">{item.name}</strong></span>
              <span className={`status-badge status-${item.status}`}>{t(item.status)}</span>
            </button>)}</div>}
        </section>
        {project&&<ProjectPreview key={`${project.id}:${refresh}`} project={project} t={t}/>}
      </div>
    </>}
  </div>;
}

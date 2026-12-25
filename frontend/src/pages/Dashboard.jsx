import { apiFetch } from "../context/authContext.js";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext";
import { SCHEDULE_API, readScheduleResponse } from "./project-details/utils";

export default function Dashboard(){
  const {t}=useLanguage();
  const [data,setData]=useState(null);
  const [error,setError]=useState("");
  const [refresh,setRefresh]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    const signal=controller.signal;
    const get=path=>apiFetch(SCHEDULE_API+path,{signal}).then(readScheduleResponse);
    Promise.all([get("/dashboard/summary"),get("/projects")]).then(([summary,projects])=>{
      if(!signal.aborted)setData({summary,projects});
    }).catch(err=>{if(!signal.aborted)setError(err.message);});
    return ()=>controller.abort();
  },[refresh]);
  const summary=data?.summary;
  const categories=[
    ["active","activeProjects","active_projects"],
    ["planning","planningProjects","planning_projects"],
    ["completed","completedProjects","completed_projects"],
    ["on_hold","onHoldProjects","on_hold_projects"],
  ];
  return <div className="dashboard-page workspace-dashboard">
    <div className="page-header"><div><h1>{t("dashboard")}</h1><p>{t("dashboardDescription")}</p></div>
      <Link to="/projects" className="primary-button">{t("projects")} <span aria-hidden="true">›</span></Link>
    </div>
    {error?<div className="workspace-panel"><p role="alert" className="workspace-warning">{t("backendError")}: {error}</p>
      <button className="secondary-button" type="button" onClick={()=>{setError("");setData(null);setRefresh(n=>n+1);}}>{t("workspaceRetry")}</button></div>:
      !data?<p role="status" className="projects-message">{t("loadingProjects")}</p>:<>
      <section className="workspace-portfolio-cards" aria-label={t("projectOverview")}>
        <div className="workspace-portfolio-total"><span>{t("totalProjects")}</span><strong>{summary.total_projects}</strong></div>
        {categories.map(([kind,label,key])=><div className="workspace-portfolio-stat" key={kind}><span><i className={`workspace-status-dot ${kind}`}/>{t(label)}</span><strong>{summary[key]}</strong></div>)}
      </section>
      <section className="workspace-panel workspace-portfolio-status">
        <h2>{t("projectStatusDistribution")}</h2>
        <div className="workspace-distribution" role="img" aria-label={categories.map(([,label,key])=>`${t(label)}: ${summary[key]}`).join("; ")}>
          {categories.map(([kind,,key])=><span key={kind} className={kind} style={{width:`${summary.total_projects?summary[key]/summary.total_projects*100:0}%`}}/>)}
        </div>
        <div className="workspace-distribution-labels">{categories.map(([kind,label,key])=><span key={kind}><i className={`workspace-status-dot ${kind}`}/>{t(label)} <bdi>{summary[key]}</bdi></span>)}</div>
      </section>
      <section className="workspace-panel">
        <div className="workspace-section-heading"><h2>{t("projects")}</h2><Link className="workspace-link" to="/projects">{t("workspaceAllProjects")} <span aria-hidden="true">›</span></Link></div>
        {!data.projects.length?<p className="workspace-note">{t("noProjects")}</p>:<div className="workspace-project-list">
          {data.projects.slice().sort((a,b)=>a.code.localeCompare(b.code)).map(project=><Link className="workspace-project-row" key={project.id} to={`/projects/${project.id}`}>
            <span className="workspace-project-monogram" aria-hidden="true">{String(project.code||"P").slice(0,2).toUpperCase()}</span>
            <span className="workspace-cell-identity"><small><bdi>{project.code}</bdi></small><strong dir="auto">{project.name}</strong></span>
            <span className={`status-badge status-${project.status}`}>{t(project.status)}</span><span className="workspace-arrow" aria-hidden="true">›</span>
          </Link>)}
        </div>}
      </section>
    </>}
  </div>;
}

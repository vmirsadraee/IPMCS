import { ProjectPermissionsContext, projectPermissions } from "../context/projectPermissions.js";
import { ProjectAccessPanel } from "./UserManagement";
import { apiFetch } from "../context/authContext.js";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext";
import "./ProjectDetails.css";
import { clampProgress, readScheduleResponse, SCHEDULE_API } from "./project-details/utils";
import { PROJECT_TABS, workspaceSelection, workspaceSearch, indexCells, ancestorIds } from "./project-details/workspaceModel";
import ProjectForm from "../components/ProjectForm";
import WBSSection from "./project-details/WBSSection";
import ProjectSummaryTabs from "./project-details/ProjectSummaryTabs";
import ResourceCostSection from "./project-details/ResourceCostSection";
import ScheduleSection from "./project-details/ScheduleSection";
import ManagementReport from "./project-details/ManagementReport";

const projectLabels = {overview:"overview",wbs:"wbs",schedule:"schedule",resources:"resources",costs:"costs",reports:"reports"};
const read = (path,signal) => apiFetch(SCHEDULE_API+path,{signal}).then(readScheduleResponse);

export default function ProjectDetails() {
  const {id} = useParams();
  // Reset project-specific drafts and selections on any project navigation.
  return <ProjectWorkspace key={id} id={id}/>;
}

function ProjectWorkspace({ id }) {
  const {t} = useLanguage();
  const [params,setParams] = useSearchParams();
  const {tab:activeTab,view} = workspaceSelection(params);
  const [project,setProject] = useState(null);
  const [editingProject,setEditingProject] = useState(false);
  const [showAccess,setShowAccess] = useState(false);
  const permissions=projectPermissions(project?.access_level);
  const [wbs,setWbs] = useState(null);
  const [projectProgress,setProjectProgress] = useState(null);
  const [expandedTasks,setExpandedTasks] = useState(new Set());
  const [selectedId,setSelectedId] = useState(null);
  const [addChildTaskId,setAddChildTaskId] = useState(null);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState("");
  const [refresh,setRefresh] = useState(0);
  const [focusRequest,setFocusRequest] = useState(null);
  const [forecastDraft,setForecastDraft] = useState({selected:null,edits:{},projectRelease:""});
  const wbsTasks = useMemo(()=>Array.isArray(wbs?.tasks)?wbs.tasks:[],[wbs]);
  const cellIndex = useMemo(()=>indexCells(wbsTasks),[wbsTasks]);

  function switchTab(tab, nextView) {
    setParams(workspaceSearch(tab,nextView));
  }

  useEffect(()=>{
    const controller = new AbortController();
    const signal = controller.signal;
    Promise.all([
      read("/projects",signal),
      read(`/projects/${id}/wbs`,signal),
      read(`/projects/${id}/progress`,signal),
    ]).then(([projects,tree,progress])=>{
      if(signal.aborted)return;
      const item=projects.find(row=>String(row.id)===String(id));
      if(!item){setError("projectNotFound");return;}
      setProject(item);setWbs(tree);setProjectProgress(progress);
      // Start with first-level branches expanded, not every descendant.
      setExpandedTasks(new Set((tree.tasks??[]).filter(task=>task.children?.length).map(task=>task.id)));
    }).catch(err=>{if(!signal.aborted){console.error(err);setError("backendError");}})
      .finally(()=>{if(!signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[id,refresh]);

  useEffect(()=>{
    const controller=new AbortController();
    const check=()=>{
      read("/projects",controller.signal).then(rows=>{
        if(controller.signal.aborted)return;
        const item=rows.find(row=>String(row.id)===String(id));
        if(!item){setProject(null);setWbs(null);setProjectProgress(null);setError("projectNotFound");return;}
        setProject(item);
      }).catch(()=>{});
    };
    window.addEventListener("focus",check);
    return ()=>{controller.abort();window.removeEventListener("focus",check);};
  },[id]);

  useEffect(()=>{
    if(activeTab!=="wbs" || !focusRequest)return;
    const frame=requestAnimationFrame(()=>{
      const row=document.getElementById(`wbs-cell-${focusRequest.id}`);
      row?.scrollIntoView({block:"start",behavior:"instant"});
      row?.querySelector(".wbs-task-name-button")?.focus({preventScroll:true});
    });
    return ()=>cancelAnimationFrame(frame);
  },[activeTab,focusRequest]);

  function toggleTask(taskId) {
    setExpandedTasks(current=>{
      const next=new Set(current);
      if(next.has(taskId))next.delete(taskId);else next.add(taskId);
      return next;
    });
  }
  function selectTask(task) {
    setSelectedId(current=>current===task.id?null:task.id);
    setExpandedTasks(current=>new Set([...current,...ancestorIds(cellIndex,task.id)]));
    setAddChildTaskId(null);
  }
  function openTask(task) {
    setExpandedTasks(current=>new Set([...current,...ancestorIds(cellIndex,task.id)]));
    setAddChildTaskId(null);setSelectedId(task.id);
    setFocusRequest({id:task.id});
    if(activeTab!=="wbs")switchTab("wbs");
  }
  function startAddChild(taskId) {
    setSelectedId(null);setAddChildTaskId(taskId);
    setExpandedTasks(current=>new Set([...current,...ancestorIds(cellIndex,taskId),taskId]));
  }
  async function refreshExecutionState() {
    const [tree,progress]=await Promise.all([
      read(`/projects/${id}/wbs`),read(`/projects/${id}/progress`),
    ]);
    setWbs(tree);setProjectProgress(progress);
    return tree;
  }
  async function handleChildCreated() {
    const parent=addChildTaskId;
    setAddChildTaskId(null);
    try {
      await refreshExecutionState();
      if(parent!=null)setExpandedTasks(current=>new Set([...current,parent]));
    } catch(err){console.error(err);setError("backendError");}
  }
  function retry(){
    setError("");setLoading(true);setRefresh(n=>n+1);
  }
  if(loading) return <div className="project-details-page"><p className="projects-message" role="status">{t("loadingProject")}</p></div>;
  if(error||!project) return <div className="project-details-page">
    <div className="page-header"><div><h1>{t("projectDetails")}</h1><p role="alert">{t(error||"projectNotFound")}</p></div>
      <div className="project-details-actions"><Link className="secondary-button" to="/projects">{t("backToProjects")}</Link>
        <button type="button" className="primary-button" onClick={retry}>{t("workspaceRetry")}</button></div></div>
  </div>;

  const overallProgress=clampProgress(projectProgress?.progress);
  const totalWeight=Number(projectProgress?.total_weight??0);
  const topLevelTaskCount=projectProgress?.children?.length??wbsTasks.length;
  const selectedTask=cellIndex.byId.get(selectedId)?.task??null;

  return <ProjectPermissionsContext.Provider value={permissions}><div className="project-details-page">
    <div className="page-header workspace-project-header">
      <div>
        <div className="workspace-project-meta"><bdi className="project-details-code">{project.code}</bdi>
          <span className={`status-badge status-${project.status}`}>{t(project.status)}</span></div>
        <h1 dir="auto">{project.name}</h1>
      </div>
      <div className="project-details-actions">
        <Link className="secondary-button" to="/projects">{t("backToProjects")}</Link>
        {permissions.edit&&<button className="secondary-button" type="button" onClick={()=>setEditingProject(value=>!value)} aria-expanded={editingProject}>{t("editProject")}</button>}
        {permissions.manage&&<button className="secondary-button" type="button" onClick={()=>setShowAccess(value=>!value)} aria-expanded={showAccess}>{t("accessProjectMembers")}</button>}
      </div>
    </div>

    {!permissions.edit&&<p className="access-note">{t("accessReadOnly")}</p>}
    {showAccess&&permissions.manage&&<ProjectAccessPanel key={id} projectId={id}/>}
    {permissions.edit&&editingProject&&<ProjectForm project={project} onCancel={()=>setEditingProject(false)}
      onProjectUpdated={updated=>{setProject(updated);setEditingProject(false);retry();}}/>}
    <div className="project-details-card workspace-project-card">
      <nav className="project-control-tabs" aria-label={t("projectControlCenter")}>
        {PROJECT_TABS.map(tab=><button key={tab} type="button" className={`project-control-tab${activeTab===tab?" active":""}`}
          onClick={()=>switchTab(tab)} aria-current={activeTab===tab?"page":undefined}>{t(projectLabels[tab])}</button>)}
      </nav>
      {activeTab!=="overview"&&<div className="workspace-project-strip">
        <span>{t("workspaceLiveProgress")} <strong><bdi>{overallProgress==null||!wbsTasks.length?"—":`${overallProgress.toFixed(2)}%`}</bdi></strong></span>
        <span>{t("workspaceExecutionCells")} <strong><bdi>{cellIndex.rows.filter(({task})=>task.cell_type==="leaf"&&task.progress_type!=="weighted").length}</bdi></strong></span>
        <span>{t("totalWeight")} <strong><bdi>{totalWeight}%</bdi></strong></span>
      </div>}
      <ProjectSummaryTabs key={activeTab} {...{activeTab,project,overallProgress,totalWeight,topLevelTaskCount,t,wbsTasks,cellIndex,openTask,switchTab}}
        progressStatus={projectProgress?.progress_status}/>
      {activeTab==="reports"&&<ManagementReport projectId={id} t={t} switchTab={switchTab}/>}
      {(activeTab==="resources"||activeTab==="costs")&&
        <ResourceCostSection key={activeTab} projectId={id} mode={activeTab} t={t} costTab={activeTab==="costs"?view:"live"} setCostTab={v=>switchTab("costs",v)}/>}
      {activeTab==="schedule"&&<ScheduleSection t={t} tasks={wbsTasks} referenceDate={wbs?.schedule_reference_date??null}
        projectId={id} onChanged={refreshExecutionState} expandedTasks={expandedTasks} toggleTask={toggleTask} mode={view} setMode={v=>switchTab("schedule",v)} forecastDraft={forecastDraft} setForecastDraft={setForecastDraft}/>}
      {activeTab==="wbs"&&<WBSSection {...{t,wbsTasks,topLevelTaskCount,totalWeight,expandedTasks,toggleTask,selectedTask,selectTask,addChildTaskId,startAddChild,handleChildCreated,refreshExecutionState,cellIndex}}
        closeTaskDetails={()=>setSelectedId(null)} cancelAddChild={()=>setAddChildTaskId(null)}
        expandAll={()=>setExpandedTasks(new Set(cellIndex.expandable))}
        collapseAll={()=>{setExpandedTasks(new Set());setSelectedId(null);setAddChildTaskId(null);}}/>}
    </div>
  </div></ProjectPermissionsContext.Provider>;
}

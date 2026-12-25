import { useProjectPermissions } from "../../context/projectPermissions.js";
import { apiFetch } from "../../context/authContext.js";
import { useEffect, useRef, useState } from "react";
import { SCHEDULE_API } from "./utils";
import { formatDecimal } from "./workspaceModel";
import "./ResourceCostSection.css";

const emptyResource = { code: "", name: "", category: "labor", unit: "" };
const emptyPlan = { resource_id: "", quantity: "", rate: "" };
const emptyUsage = { reference: "", usage_date: "", quantity: "", rate: "", note: "" };
const categories = ["labor", "equipment", "material", "subcontract", "other"];

const number = value => <bdi>{formatDecimal(value)}</bdi>;
const name = row => row ? `${row.code} · ${row.name}` : "—";

async function readResourceResponse(response) {
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(typeof detail === "string" ? detail : Array.isArray(detail)
      ? detail.map(issue => `${issue.loc?.at(-1) ?? ""}: ${issue.msg}`).join("; ")
      : `HTTP ${response.status}`);
  }
  return data;
}

function Table({ columns, rows, label }) {
  return <div className="resource-table-scroll" role="region" aria-label={label} tabIndex={0}>
    <table className="resource-table"><thead><tr>{columns.map((col,i) => <th scope="col" key={i}>{col}</th>)}</tr></thead>
      <tbody>{rows.map((row,i) => <tr key={row.id ?? i}>{row.cells.map((cell,j) => <td key={j}>{cell}</td>)}</tr>)}</tbody>
    </table>
  </div>;
}

function CostView({ data, t }) {
  const [level, setLevel] = useState("roots");
  const [parent, setParent] = useState(null);
  const selected = data.cells.find(c => c.task_id === parent);
  const rows = data.cells.filter(c => level === "leaves" ? c.execution_leaf : c.parent_task_id === (selected?.task_id ?? null));
  const summary = data.summary;
  return <>
    <p className="schedule-note">{t("resourceCostNote")}</p>
    <div className="resource-metrics">
      {[
        [t("resourcePlanCost"), number(summary.planned_cost)],
        [t("resourceActualCost"), number(summary.actual_cost)],
        [t("resourceCostGap"), number(summary.cost_gap)],
        [t("resourceAssignedCoverage"), <bdi key="assigned">{summary.assigned_leaf_count} / {summary.leaf_count}</bdi>],
        [t("resourceActualCoverage"), <bdi key="recorded">{summary.recorded_leaf_count} / {summary.leaf_count}</bdi>],
      ].map(([label, value]) => <div key={label}><small>{label}</small><strong>{value}</strong></div>)}
    </div>
    {summary.assigned_leaf_count < summary.leaf_count && <p className="resource-warning" role="status">{t("resourcePartialCoverage")}</p>}
    <div className="resource-controls">
      <label>{t("varianceView")}<select value={level} onChange={e => {setLevel(e.target.value); setParent(null);}}>
        <option value="roots">{t("varianceHierarchy")}</option><option value="leaves">{t("varianceLeaves")}</option>
      </select></label>
      {level==="roots" && selected && <>
        <button type="button" onClick={()=>setParent(null)}>{t("varianceProject")}</button>
        <button type="button" onClick={()=>setParent(selected.parent_task_id)}>{t("varianceUp")}</button>
        <strong><bdi>{name(selected)}</bdi></strong>
      </>}
    </div>
    <Table label={t("costs")} columns={["scheduleActivity","resourceAssignedCoverage","resourceActualCoverage","resourcePlanCost","resourceActualCost","resourceCostGap"].map(t)}
      rows={rows.map(c=>({id:c.task_id,cells:[
        level==="roots" && c.composite ? <button key="cell" className="resource-link" type="button" onClick={()=>setParent(c.task_id)}><bdi>{name(c)}</bdi> ›</button> : <bdi key="cell">{name(c)}</bdi>,
        <bdi key="assigned">{c.assigned_leaf_count} / {c.leaf_count}</bdi>, <bdi key="recorded">{c.recorded_leaf_count} / {c.leaf_count}</bdi>,
        number(c.planned_cost), number(c.actual_cost), number(c.cost_gap),
      ]}))}/>
    <h3>{t("resourceByResource")}</h3>
    <Table label={t("resourceByResource")} columns={["resourceName","resourceUnit","resourcePlanQuantity","resourceActualQuantity","resourcePlanCost","resourceActualCost","resourceCostGap"].map(t)}
      rows={data.resources.map(r=>({id:r.id,cells:[<bdi key="resource">{name(r)}</bdi>,r.unit,number(r.planned_quantity),number(r.actual_quantity),
        number(r.planned_cost),number(r.actual_cost),number(r.cost_gap)]}))}/>
  </>;
}

function CostBudgetView({ projectId, t }) {
  const {approve}=useProjectPermissions();
  const url = `${SCHEDULE_API}/projects/${projectId}/cost-budgets`;
  const [versions,setVersions] = useState(null);
  const [version,setVersion] = useState("");
  const [detail,setDetail] = useState(null);
  const [preview,setPreview] = useState(null);
  const [title,setTitle] = useState("");
  const [reason,setReason] = useState("");
  const [partial,setPartial] = useState(false);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const [refresh,setRefresh] = useState(0);
  const [parent,setParent] = useState(null);
  const [level,setLevel] = useState("roots");
  const [leaf,setLeaf] = useState(null);
  useEffect(()=>{
    const abort = new AbortController();
    apiFetch(url,{signal:abort.signal}).then(readResourceResponse).then(rows=>{
      if(!abort.signal.aborted){setVersions(rows);setVersion(v=>rows.some(r=>String(r.version)===v)?v:String(rows[0]?.version??""));}
    }).catch(err=>{if(!abort.signal.aborted)setError(err.message);});
    return ()=>abort.abort();
  },[url,refresh]);
  useEffect(()=>{
    if(!version)return;
    const abort = new AbortController();
    apiFetch(`${url}/${version}`,{signal:abort.signal}).then(readResourceResponse).then(row=>{
      if(!abort.signal.aborted)setDetail(row);
    }).catch(err=>{if(!abort.signal.aborted)setError(err.message);});
    return ()=>abort.abort();
  },[url,version,refresh]);
  async function review(){
    setBusy(true);setError("");setPreview(null);setPartial(false);
    try {setPreview(await readResourceResponse(await apiFetch(url+"/preview")));}
    catch(err){setError(err.message);}
    finally{setBusy(false);}
  }
  async function accept(event){
    event.preventDefault();
    if(busy||!preview?.digest||!window.confirm(t("budgetConfirm")))return;
    setBusy(true);setError("");
    try {
      const row=await readResourceResponse(await apiFetch(url,{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({title,reason,allow_partial:partial,expected_digest:preview.digest,expected_latest_version:preview.latest_version})}));
      setPreview(null);setTitle("");setReason("");setPartial(false);setDetail(null);
      setVersion(String(row.version));setParent(null);setLeaf(null);setRefresh(n=>n+1);
    } catch(err){setError(err.message);setPreview(null);}
    finally{setBusy(false);}
  }
  const view=detail&&String(detail.version)===version?detail:null;
  const c=view?.comparison;
  const selected=c?.cells.find(row=>row.task_id===parent);
  const selectedLeaf=c?.cells.find(row=>row.task_id===leaf);
  const rows=(c?.cells??[]).filter(row=>level==="leaves"?row.execution_leaf:row.parent_task_id===(selected?.task_id??null));
  const previewNames=new Map((preview?.snapshot.cells??[]).map(row=>[row.task_id,row]));
  const money=(label,value)=><div key={label}><small>{t(label)}</small><strong>{number(value)}</strong></div>;
  const coverage=snap=><bdi>{snap.covered_leaf_count} / {snap.leaf_count}</bdi>;
  return <>
    <p className="schedule-note">{t("budgetMethod")}</p>
    {error&&<p role="alert" className="task-edit-error">{error}</p>}
    <div className="resource-controls">
      <label>{t("budgetVersion")}<select value={version} disabled={busy} onChange={e=>{setVersion(e.target.value);setParent(null);setLeaf(null);setError("");}}>
        <option value="">{t("budgetNoVersion")}</option>
        {(versions??[]).map(v=><option key={v.version} value={v.version}>V{v.version} · {v.title}</option>)}
      </select></label>
      <button type="button" className="resource-primary" disabled={busy} onClick={review}>{t("budgetReview")}</button>
      <button type="button" disabled={busy} onClick={()=>{setPreview(null);setDetail(null);setError("");setRefresh(n=>n+1);}}>{t("baselineRefresh")}</button>
    </div>
    {preview&&<section className="resource-budget-preview">
      <h3>{t("budgetPreview")}</h3>
      <div className="resource-metrics">
        {money("budgetCost",preview.snapshot.budget_cost)}
        <div><small>{t("resourceAssignedCoverage")}</small><strong>{coverage(preview.snapshot)}</strong></div>
        <div><small>{t("budgetAllocations")}</small><strong>{preview.snapshot.plans.length}</strong></div>
      </div>
      {preview.status==="blocked"&&<p className="resource-warning">{t("budgetEmpty")}</p>}
      {preview.snapshot.partial&&<p className="resource-warning">{t("budgetPartial")} · {t("budgetMissingCells")}: {preview.snapshot.missing_task_ids.length} · {t("budgetPlaceholders")}: {preview.snapshot.placeholder_task_ids.length}</p>}
      <Table label={t("budgetPreview")} columns={["scheduleActivity","resourceName","resourceUnit","resourcePlanQuantity","resourcePlanRate","budgetCost"].map(t)}
        rows={preview.snapshot.plans.map(p=>({id:`${p.task_id}-${p.resource_id}`,cells:[<bdi key="cell">{name(previewNames.get(p.task_id))}</bdi>,name(p.resource),p.resource.unit,number(p.quantity),number(p.rate),number(p.planned_cost)]}))}/>
      {preview.snapshot.partial&&<details><summary>{t("budgetIncompleteList")}</summary><ul>
        {[...preview.snapshot.missing_task_ids,...preview.snapshot.placeholder_task_ids].map(id=><li key={id}><bdi>{name(previewNames.get(id))}</bdi></li>)}
      </ul></details>}
      {approve?<form className="resource-form" onSubmit={accept}><fieldset disabled={busy}>
        <label>{t("budgetTitle")}<input required maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/></label>
        <label>{t("budgetReason")}<input required maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></label>
        {preview.snapshot.partial&&<label className="resource-budget-check"><input type="checkbox" checked={partial} onChange={e=>setPartial(e.target.checked)}/>{t("budgetAllowPartial")}</label>}
        <button type="submit" className="resource-primary" disabled={preview.status!=="ready"||(preview.snapshot.partial&&!partial)}>{t("budgetAccept")}</button>
        <button type="button" onClick={()=>setPreview(null)}>{t("cancel")}</button>
      </fieldset></form>:<p className="access-note">{t("accessApprovalRequired")}</p>}
    </section>}
    {(!versions&&!error||version&&!view&&!error)?<p role="status">{t("networkLoading")}</p>:null}
    {view&&<>
      <h3>V{view.version} · {view.title}</h3>
      <p className="schedule-note">{t("budgetAcceptedAt")}: <bdi>{view.accepted_at}</bdi> · {view.reason} · {view.snapshot.currency} · {t("resourceAssignedCoverage")}: {coverage(view.snapshot)}</p>
      {view.snapshot.partial&&<p className="resource-warning">{t("budgetPartial")}</p>}
      <div className="resource-metrics">
        {money("budgetCost",c.summary.budget_cost)}
        {money("resourcePlanCost",c.summary.current_plan_cost)}
        {money("resourceActualCost",c.summary.actual_cost)}
        {money("budgetPlanChange",c.summary.plan_change)}
        {money("budgetMatchedActual",c.summary.matched_actual_cost)}
        {money("budgetUnspent",c.summary.unspent_budget)}
        {money("budgetOutsidePlan",c.summary.outside_budget_plan)}
        {money("budgetOutsideActual",c.summary.outside_budget_actual)}
      </div>
      <p className="schedule-note">{t("budgetComparisonNote")}</p>
      {(c.changed_cell_count>0||c.new_cell_count>0||c.removed_allocation_count>0)&&<p className="resource-warning">
        {t("budgetScopeChanged")} · {t("budgetChangedCells")}: {c.changed_cell_count} · {t("budgetNewCells")}: {c.new_cell_count} · {t("budgetRemovedAllocations")}: {c.removed_allocation_count}
      </p>}
      {c.current_coverage.assigned_leaf_count<c.current_coverage.leaf_count&&<p className="resource-warning">{t("resourcePartialCoverage")}</p>}
      <div className="resource-controls">
        <label>{t("varianceView")}<select value={level} onChange={e=>{setLevel(e.target.value);setParent(null);setLeaf(null);}}>
          <option value="roots">{t("varianceHierarchy")}</option><option value="leaves">{t("varianceLeaves")}</option></select></label>
        {level==="roots"&&selected&&<><button type="button" onClick={()=>{setParent(null);setLeaf(null);}}>{t("varianceProject")}</button>
          <button type="button" onClick={()=>{setParent(selected.parent_task_id);setLeaf(null);}}>{t("varianceUp")}</button><strong><bdi>{name(selected)}</bdi></strong></>}
      </div>
      <Table label={t("budgetFrozenHierarchy")} columns={["scheduleActivity","budgetCost","budgetMatchedPlan","budgetMatchedActual","budgetPlanChange","budgetUnspent"].map(t)}
        rows={rows.map(row=>({id:row.task_id,cells:[
          (row.composite&&level==="roots")||row.execution_leaf?
            <button key="cell" type="button" className="resource-link" onClick={()=>{if(row.composite){setParent(row.task_id);setLeaf(null);}else setLeaf(row.task_id);}}><bdi>{name(row)}</bdi> ›</button>:<bdi key="cell">{name(row)}</bdi>,
          number(row.budget_cost),number(row.matched_plan_cost),number(row.matched_actual_cost),number(row.plan_change),number(row.unspent_budget)]}))}/>
      {selectedLeaf&&<>
        <h3>{t("budgetAllocations")} · <bdi>{name(selectedLeaf)}</bdi></h3>
        <Table label={t("budgetAllocations")} columns={["resourceName","resourceUnit","budgetQuantity","budgetRate","resourcePlanQuantity","resourcePlanRate","resourceActualQuantity","budgetCost","budgetMatchedPlan","budgetMatchedActual","status"].map(t)}
          rows={c.allocations.filter(p=>p.task_id===leaf).map(p=>({id:p.resource_id,cells:[name(p.resource),p.resource.unit,number(p.quantity),number(p.rate),number(p.current_quantity),number(p.current_rate),number(p.actual_quantity),number(p.budget_cost),number(p.matched_plan_cost),number(p.matched_actual_cost),t(p.allocation_removed?"budgetRemoved":"resourceActive")]}))}/>
        {!c.allocations.some(p=>p.task_id===leaf)&&<p className="schedule-note">{t("budgetNoAllocations")}</p>}
      </>}
      <h3>{t("budgetOutsideAllocations")} ({c.outside_budget.length})</h3>
      {c.outside_budget.length?<Table label={t("budgetOutsideAllocations")} columns={["scheduleActivity","resourceName","resourceUnit","resourcePlanCost","resourceActualCost"].map(t)}
        rows={c.outside_budget.map(p=>({id:p.id,cells:[name(p.cell),name(p.resource),p.resource.unit,number(p.planned_cost),number(p.actual_cost)]}))}/>:<p className="schedule-note">{t("budgetNoOutside")}</p>}
    </>}
  </>;
}

export default function ResourceCostSection({ projectId, mode, t, costTab, setCostTab }) {
  const {edit}=useProjectPermissions();
  const url = `${SCHEDULE_API}/projects/${projectId}/resources`;
  const [data,setData] = useState(null);
  const [error,setError] = useState("");
  const [notice,setNotice] = useState("");
  const [busy,setBusy] = useState(false);
  const [refresh,setRefresh] = useState(0);
  const [currency,setCurrency] = useState(null);
  const [catalogDraft,setCatalogDraft] = useState(emptyResource);
  const [editingResource,setEditingResource] = useState(null);
  const [taskId,setTaskId] = useState("");
  const [planDraft,setPlanDraft] = useState(emptyPlan);
  const [editingPlan,setEditingPlan] = useState(null);
  const [usagePlan,setUsagePlan] = useState(null);
  const usageAnchor=useRef(null);
  const allocationAnchor=useRef(null);
  const focusAnchor=useRef(null);
  const [focusRequest,setFocusRequest]=useState(0);
  const [usageDraft,setUsageDraft] = useState(emptyUsage);
  const [voidId,setVoidId] = useState(null);
  const [history,setHistory] = useState(null);
  const [historyOffset,setHistoryOffset] = useState(0);
  const [historyError,setHistoryError] = useState("");
  const [voidReason,setVoidReason] = useState("");
  useEffect(()=>{
    const abort = new AbortController();
    apiFetch(url,{signal:abort.signal}).then(readResourceResponse).then(result=>{
      if(!abort.signal.aborted) {setData(result);setError("");}
    }).catch(err=>{if(!abort.signal.aborted)setError(err.message);});
    return ()=>abort.abort();
  },[url,refresh]);
  useEffect(()=>{
    if(usagePlan==null || mode!=="resources") return;
    const abort = new AbortController();
    apiFetch(`${url}/plans/${usagePlan}/usage?offset=${historyOffset}&limit=50`,{signal:abort.signal})
      .then(readResourceResponse).then(result=>{
        if(!abort.signal.aborted){setHistory({...result,planId:usagePlan});setHistoryError("");}
      }).catch(err=>{if(!abort.signal.aborted)setHistoryError(err.message);});
    return ()=>abort.abort();
  },[url,usagePlan,historyOffset,refresh,mode]);
  useEffect(()=>{
    if(!focusRequest)return;
    const node=focusAnchor.current?.current;
    if(!node)return;
    const frame=requestAnimationFrame(()=>{
      node.scrollIntoView({block:"start",behavior:"instant"});
      node.focus({preventScroll:true});
    });
    return ()=>cancelAnimationFrame(frame);
  },[focusRequest]);
  function reveal(anchor){
    focusAnchor.current=anchor;
    setFocusRequest(n=>n+1);
  }
  async function write(method,path,body,after) {
    if(busy)return;
    setBusy(true);setError("");setNotice("");
    try {
      await readResourceResponse(await apiFetch(url+path,{method,headers:{"Content-Type":"application/json"},
        body:body==null?undefined:JSON.stringify(body)}));
      after?.();
      setNotice(t("resourceSaved"));
      setData(null);
      setRefresh(n=>n+1);
    } catch(err){setError(err.message);}
    finally{setBusy(false);}
  }
  function changeTask(id) {
    setTaskId(id);setEditingPlan(null);setPlanDraft(emptyPlan);setUsagePlan(null);setVoidId(null);setHistory(null);setHistoryOffset(0);setHistoryError("");
  }
  function selectUsage(p) {
    if(usagePlan!==p.id || historyOffset!==0) setHistory(null);
    setUsagePlan(p.id);setHistoryOffset(0);setHistoryError("");setUsageDraft({...emptyUsage,usage_date:data.data_date,rate:p.rate});setVoidId(null);reveal(usageAnchor);
  }
  const chosenTask = data?.cells.find(c=>String(c.task_id)===taskId && c.execution_leaf);
  const resourceById = new Map((data?.resources??[]).map(r=>[r.id,r]));
  const plans = (data?.plans??[]).filter(p=>p.task_id===chosenTask?.task_id);
  const activePlan = plans.find(p=>p.id===usagePlan);
  const assignedResource = resourceById.get(activePlan?.resource_id);
  const activeHistory = history?.planId===usagePlan && history?.offset===historyOffset ? history : null;
  const resourceIsAssigned = id => data.resources.some(r=>r.id===id&&r.identity_locked);
  const qtyInput = (draft, setter, key="quantity", actual=false) =>
    <input required type="number" dir="ltr" step=".001" min={actual?".001":"0"} value={draft[key]} onChange={e=>setter({...draft,[key]:e.target.value})}/>;
  const rateInput = (draft,setter) =>
    <input required type="number" step=".01" min="0" dir="ltr" value={draft.rate} onChange={e=>setter({...draft,rate:e.target.value})}/>;
  const remove = (path,after) => {if(window.confirm(t("resourceDeleteConfirm")))write("DELETE",path,null,after);};
  return <section className="resource-cost-section">
    {error && <p role="alert" className="task-edit-error">{error}</p>}
    {notice && <p role="status" className="resource-success">{notice}</p>}
    {!data && !error && <p role="status">{t("networkLoading")}</p>}
    {data && <>
      <div className="resource-currency">
        <form className="resource-controls" onSubmit={e=>{e.preventDefault();write("PUT","/settings",{currency:currency??data.currency??"IRR"},()=>setCurrency(null));}}>
          <label>{t("resourceCurrency")}<input dir="ltr" required pattern="[A-Z]{3}" maxLength={3}
            value={currency??data.currency??"IRR"} disabled={!edit||busy||data.currency_locked}
            onChange={e=>setCurrency(e.target.value.toUpperCase())}/></label>
          {edit&&!data.currency_locked && <button className="resource-primary" disabled={busy} type="submit">{t("resourceSaveCurrency")}</button>}
          {(mode!=="costs"||costTab!=="budget")&&<button type="button" disabled={busy} onClick={()=>{setData(null);setError("");setNotice("");setRefresh(n=>n+1);}}>{t("baselineRefresh")}</button>}
          {data.currency_locked && <small>{t("resourceCurrencyLocked")}</small>}
        </form>
      </div>
      {!data.currency ? <p className="resource-warning">{t("resourceCurrencyRequired")}</p> : mode==="costs" ?
        <>
        <div className="resource-controls resource-cost-mode" role="group" aria-label={t("costs")}>
          <button type="button" aria-pressed={costTab==="live"} className={costTab==="live"?"resource-primary":""} onClick={()=>setCostTab("live")}>{t("budgetLiveCosts")}</button>
          <button type="button" aria-pressed={costTab==="budget"} className={costTab==="budget"?"resource-primary":""} onClick={()=>setCostTab("budget")}>{t("budgetVersion")}</button>
        </div>
        {costTab==="live"?<CostView data={data} t={t}/>:<CostBudgetView projectId={projectId} t={t}/>}
        </> : <>
      <p className="schedule-note">{t("resourceMethod")}</p>
      <h3>{t("resourceCatalog")}</h3>
      {edit&&<form className="resource-form" onSubmit={e=>{
        e.preventDefault();write(editingResource?"PUT":"POST",editingResource?`/catalog/${editingResource}`:"/catalog",catalogDraft,
          ()=>{setEditingResource(null);setCatalogDraft(emptyResource);});
      }}>
        <fieldset disabled={busy}>
          <label>{t("resourceCode")}<input required maxLength={50} value={catalogDraft.code}
            disabled={editingResource!=null&&resourceIsAssigned(editingResource)} onChange={e=>setCatalogDraft({...catalogDraft,code:e.target.value})}/></label>
          <label>{t("resourceName")}<input required maxLength={200} value={catalogDraft.name} onChange={e=>setCatalogDraft({...catalogDraft,name:e.target.value})}/></label>
          <label>{t("resourceCategory")}<select value={catalogDraft.category}
            disabled={editingResource!=null&&resourceIsAssigned(editingResource)} onChange={e=>setCatalogDraft({...catalogDraft,category:e.target.value})}>
            {categories.map(c=><option value={c} key={c}>{t(`resourceType_${c}`)}</option>)}</select></label>
          <label>{t("resourceUnit")}<input required maxLength={30} placeholder="h / m³ / t" value={catalogDraft.unit}
            disabled={editingResource!=null&&resourceIsAssigned(editingResource)} onChange={e=>setCatalogDraft({...catalogDraft,unit:e.target.value})}/></label>
          <button className="resource-primary" type="submit">{t(editingResource?"resourceSave":"resourceAdd")}</button>
          {editingResource&&<button type="button" onClick={()=>{setEditingResource(null);setCatalogDraft(emptyResource);}}>{t("cancel")}</button>}
        </fieldset>
      </form>}
      <Table label={t("resourceCatalog")} columns={["resourceCode","resourceName","resourceCategory","resourceUnit","resourcePlanQuantity","resourceActualQuantity","resourceActions"].map(t)}
        rows={data.resources.map(r=>({id:r.id,cells:[r.code,r.name,t(`resourceType_${r.category}`),r.unit,number(r.planned_quantity),number(r.actual_quantity),
          edit&&<div key="actions" className="resource-actions"><button type="button" disabled={busy} onClick={()=>{setEditingResource(r.id);setCatalogDraft({code:r.code,name:r.name,category:r.category,unit:r.unit});}}>{t("edit")}</button>
          <button type="button" disabled={busy||resourceIsAssigned(r.id)} onClick={()=>remove(`/catalog/${r.id}`,()=>{setEditingResource(null);setCatalogDraft(emptyResource);})}>{t("delete")}</button></div>
        ]}))}/>
      <h3 ref={allocationAnchor} tabIndex={-1}>{t("resourceAllocation")}</h3>
      <div className="resource-controls"><label>{t("scheduleActivity")}<select value={chosenTask?taskId:""} onChange={e=>changeTask(e.target.value)}>
        <option value="">{t("resourceSelectCell")}</option>
        {data.cells.filter(c=>c.execution_leaf).map(c=><option key={c.task_id} value={c.task_id}>{name(c)}</option>)}
      </select></label></div>
      {chosenTask && <>
        {edit&&<form className="resource-form" onSubmit={e=>{
          e.preventDefault();const payload={quantity:planDraft.quantity,rate:planDraft.rate};
          if(!editingPlan){payload.task_id=chosenTask.task_id;payload.resource_id=Number(planDraft.resource_id);}
          write(editingPlan?"PUT":"POST",editingPlan?`/plans/${editingPlan}`:"/plans",payload,()=>{setEditingPlan(null);setPlanDraft(emptyPlan);});
        }}><fieldset disabled={busy||!data.resources.length}>
          <label>{t("resourceName")}<select required disabled={!!editingPlan} value={planDraft.resource_id}
            onChange={e=>setPlanDraft({...planDraft,resource_id:e.target.value})}>
            <option value="">{t("resourceSelectResource")}</option>
            {data.resources.filter(r=>editingPlan||!plans.some(p=>p.resource_id===r.id)).map(r=><option key={r.id} value={r.id}>{name(r)} ({r.unit})</option>)}
          </select></label>
          <label>{t("resourcePlanQuantity")}{qtyInput(planDraft,setPlanDraft)}</label>
          <label>{t("resourcePlanRate")}{rateInput(planDraft,setPlanDraft)}</label>
          <button type="submit" className="resource-primary">{t(editingPlan?"resourceSave":"resourceAllocate")}</button>
          {editingPlan&&<button type="button" onClick={()=>{setEditingPlan(null);setPlanDraft(emptyPlan);}}>{t("cancel")}</button>}
        </fieldset></form>}
        <Table label={t("resourceAllocation")} columns={["resourceName","resourceUnit","resourcePlanQuantity","resourcePlanRate","resourceActualQuantity","resourcePlanCost","resourceActualCost","resourceActions"].map(t)}
          rows={plans.map(p=>({id:p.id,cells:[
            <bdi key="resource">{name(resourceById.get(p.resource_id))}</bdi>,resourceById.get(p.resource_id)?.unit,number(p.quantity),number(p.rate),number(p.actual_quantity),number(p.planned_cost),number(p.actual_cost),
            <div key="actions" className="resource-actions">{edit&&<button type="button" disabled={busy} onClick={()=>{setEditingPlan(p.id);setPlanDraft({resource_id:String(p.resource_id),quantity:p.quantity,rate:p.rate});reveal(allocationAnchor);}}>{t("edit")}</button>}
              <button type="button" disabled={busy} onClick={()=>selectUsage(p)}>{t("resourceUsage")}</button>
              {edit&&<button type="button" disabled={busy||p.usage_count>0} onClick={()=>remove(`/plans/${p.id}`,()=>{setEditingPlan(null);setPlanDraft(emptyPlan);setUsagePlan(null);})}>{t("delete")}</button>}</div>,
          ]}))}/>
      </>}
      {activePlan && <>
        <h3 ref={usageAnchor} tabIndex={-1}>{t("resourceUsage")} · <bdi>{name(assignedResource)}</bdi></h3>
        {edit&&<form className="resource-form" onSubmit={e=>{
          e.preventDefault();write("POST",`/plans/${activePlan.id}/usage`,usageDraft,()=>{setHistory(null);setHistoryOffset(0);setUsageDraft({...emptyUsage,usage_date:data.data_date,rate:activePlan.rate});});
        }}><fieldset disabled={busy}>
          <label>{t("resourceUsageDate")}<input required type="date" dir="ltr" max={data.data_date} value={usageDraft.usage_date} onChange={e=>setUsageDraft({...usageDraft,usage_date:e.target.value})}/></label>
          <label>{t("resourceReference")}<input required maxLength={100} value={usageDraft.reference} onChange={e=>setUsageDraft({...usageDraft,reference:e.target.value})}/></label>
          <label>{t("resourceActualQuantity")} ({assignedResource?.unit}){qtyInput(usageDraft,setUsageDraft,"quantity",true)}</label>
          <label>{t("resourceActualRate")}{rateInput(usageDraft,setUsageDraft)}</label>
          <label>{t("resourceNote")}<input maxLength={2000} value={usageDraft.note} onChange={e=>setUsageDraft({...usageDraft,note:e.target.value})}/></label>
          <button type="submit" className="resource-primary">{t("resourceRecord")}</button>
        </fieldset></form>}
        {historyError&&<p role="alert" className="task-edit-error">{historyError}</p>}
        {!activeHistory&&!historyError&&<p role="status">{t("networkLoading")}</p>}
        <Table label={t("resourceUsage")} columns={["resourceUsageDate","resourceReference","resourceActualQuantity","resourceActualRate","resourceActualCost","resourceNote","status","resourceActions"].map(t)}
          rows={(activeHistory?.rows??[]).map(u=>({id:u.id,cells:[
            <bdi key="date">{u.usage_date}</bdi>,u.reference,number(u.quantity),number(u.rate),number(u.cost),u.note||"—",
            u.voided_at?<span key="status" className="resource-voided">{t("resourceVoided")} · {u.void_reason}</span>:t("resourceActive"),
            edit&&!u.voided_at&&<button key="void" type="button" disabled={busy} onClick={()=>{setVoidId(u.id);setVoidReason("");}}>{t("resourceVoid")}</button>,
          ]}))}/>
        {activeHistory&&<div className="resource-controls">
          <button type="button" disabled={busy||historyOffset===0} onClick={()=>setHistoryOffset(n=>Math.max(0,n-50))}>{t("resourcePrevious")}</button>
          <bdi>{activeHistory.total===0?0:historyOffset+1}–{Math.min(historyOffset+50,activeHistory.total)} / {activeHistory.total}</bdi>
          <button type="button" disabled={busy||historyOffset+50>=activeHistory.total} onClick={()=>setHistoryOffset(n=>n+50)}>{t("resourceNext")}</button>
        </div>}
        {edit&&voidId!=null&&<form className="resource-form" onSubmit={e=>{e.preventDefault();write("POST",`/usage/${voidId}/void`,{reason:voidReason},()=>{setVoidId(null);setVoidReason("");setHistory(null);});}}>
          <fieldset disabled={busy}><label>{t("resourceVoidReason")}<input required maxLength={2000} value={voidReason} onChange={e=>setVoidReason(e.target.value)}/></label>
            <button type="submit" className="resource-primary">{t("resourceVoid")}</button><button type="button" onClick={()=>setVoidId(null)}>{t("cancel")}</button></fieldset>
        </form>}
      </>}
      </>}
    </>}
  </section>;
}

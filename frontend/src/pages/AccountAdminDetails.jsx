import { useEffect, useState } from "react";
import { useLanguage } from "../context/LanguageContext.jsx";

const roles=["viewer","editor","member","manager"];
const roleKey=level=>"accessRole_"+level;

export function AccountAdminDetails({userId, projects, request, onChanged, onClose}) {
  const {t}=useLanguage();
  const [data,setData]=useState(null), [name,setName]=useState(""), [error,setError]=useState("");
  const [project,setProject]=useState(""), [level,setLevel]=useState("viewer"), [busy,setBusy]=useState(false);
  useEffect(()=>{
    const controller=new AbortController();
    request(`/accounts/${userId}`,"GET",undefined,controller.signal).then(result=>{
      if(!controller.signal.aborted){setData(result);setName(result.display_name);}
    }).catch(err=>{if(!controller.signal.aborted)setError(err.message);});
    return ()=>controller.abort();
  },[userId,request]);
  async function write(path,method,payload) {
    if(busy)return;
    setBusy(true);setError("");
    try{await request(path,method,payload);onChanged();}
    catch(err){setError(err.message);setBusy(false);}
  }
  function action(path,confirm) {
    if(window.confirm(t(confirm)))write(`/accounts/${userId}/${path}`,"POST");
  }
  const member=data?.role==="member";
  const membership=data?.memberships.find(row=>String(row.project_id)===project);
  return <section className="access-panel account-detail-panel" aria-label={t("accountDetails")}>
    <div className="access-heading"><h3>{t("accountDetails")}{data&&<> · <bdi>{data.username}</bdi></>}</h3>
      <button className="secondary-button" type="button" onClick={onClose}>{t("cancel")}</button></div>
    {error&&<p className="auth-warning" role="alert">{error}</p>}
    {!data&&!error&&<p role="status">{t("authChecking")}</p>}
    {data&&<>
      <dl className="account-facts">
        <div><dt>{t("status")}</dt><dd>{t(data.is_active?"accessActive":"accessDisabled")}</dd></div>
        <div><dt>{t("accountLoginStatus")}</dt><dd>{t(data.locked?"accountLocked":"accountUnlocked")}</dd></div>
        <div><dt>{t("accountSession")}</dt><dd>{t(data.has_active_session?"accountSessionActive":"accountSessionNone")}</dd></div>
      </dl>
      {member&&<div className="access-actions">
        <button className="secondary-button" type="button" disabled={busy||!data.locked} onClick={()=>action("unlock","accountUnlockConfirm")}>{t("accountUnlock")}</button>
        <button className="secondary-button" type="button" disabled={busy||!data.has_active_session} onClick={()=>action("revoke-session","accountRevokeSessionConfirm")}>{t("accountRevokeSession")}</button>
      </div>}
      {member&&<form className="access-form" onSubmit={e=>{e.preventDefault();write(`/accounts/${userId}/profile`,"PUT",{display_name:name.trim()});}}>
        <label>{t("accessDisplayName")}<input dir="auto" maxLength={120} required value={name} onChange={e=>setName(e.target.value)}/></label>
        <button className="primary-button" type="submit" disabled={busy||!name.trim()||name.trim()===data.display_name}>{t("accountSave")}</button>
      </form>}
      <h3>{t("accountAssignedProjects")}</h3>
      {data.all_projects?<p className="access-note">{t("accountAllProjects")}</p>:<>
        {!data.is_active&&<p className="access-note">{t("accountDisabledMemberships")}</p>}
        <form className="access-form" onSubmit={e=>{e.preventDefault();write(`/projects/${project}/members`,"PUT",{username:data.username,access_level:level});}}>
          <label>{t("projects")}<select required value={project} disabled={busy||!data.is_active} onChange={e=>{
            setProject(e.target.value);
            const row=data.memberships.find(m=>String(m.project_id)===e.target.value);
            setLevel(row&&row.access_level!=="owner"?row.access_level:"viewer");
          }}>
            <option value="">{t("accessSelectProject")}</option>
            {projects.map(p=><option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}
          </select></label>
          <label>{t("accessProjectRole")}<select value={level} disabled={busy||!data.is_active||membership?.access_level==="owner"} onChange={e=>setLevel(e.target.value)}>
            {roles.map(r=><option key={r} value={r}>{t(roleKey(r))}</option>)}
          </select></label>
          <button type="submit" className="primary-button" disabled={busy||!data.is_active||!project||membership?.access_level==="owner"}>{t("accessGrant")}</button>
        </form>
        <div className="access-table-scroll"><table className="access-table">
          <thead><tr>{["projects","accessProjectRole","resourceActions"].map(k=><th key={k}>{t(k)}</th>)}</tr></thead>
          <tbody>{data.memberships.map(row=><tr key={row.project_id}><td><bdi>{row.code} · {row.name}</bdi></td><td>{t(roleKey(row.access_level))}</td>
            <td>{row.access_level!=="owner"&&<button className="secondary-button" disabled={busy} type="button"
              onClick={()=>{if(window.confirm(t("accessRevokeConfirm")))write(`/projects/${row.project_id}/members/${userId}`,"DELETE");}}>{t("accessRevoke")}</button>}</td></tr>)}</tbody>
        </table></div>
        {!data.memberships.length&&<p>{t("accessNoMembers")}</p>}
      </>}
    </>}
  </section>;
}

export function AccountAuditPanel({accounts,request,version}) {
  const {t}=useLanguage();
  const [target,setTarget]=useState(""),[page,setPage]=useState(null),[before,setBefore]=useState(null),[error,setError]=useState("");
  useEffect(()=>{
    const controller=new AbortController();
    const params=new URLSearchParams({limit:"50"});
    if(target)params.set("target",target);
    if(before!=null)params.set("before_id",before);
    request("/audit?"+params.toString(),"GET",undefined,controller.signal).then(result=>{
      if(!controller.signal.aborted)setPage(result);
    }).catch(err=>{if(!controller.signal.aborted)setError(err.message);});
    return ()=>controller.abort();
  },[target,before,version,request]);
  function navigate(value){setBefore(value);setPage(null);setError("");}
  return <section className="access-panel">
    <div className="access-heading"><h3>{t("accountAudit")}</h3><span className="access-note">{t("accountAuditScope")}</span></div>
    <label className="access-project-picker">{t("authUsername")}<select value={target} onChange={e=>{setTarget(e.target.value);navigate(null);}}>
      <option value="">{t("accountAllUsers")}</option>
      {accounts.map(u=><option key={u.id} value={u.username}>{u.username}</option>)}
    </select></label>
    {error&&<p className="auth-warning" role="alert">{error}</p>}
    {!page&&!error&&<p role="status">{t("authChecking")}</p>}
    {page&&<>
      <div className="access-table-scroll"><table className="access-table">
        <thead><tr>{["accountAuditTime","accountAuditActor","authUsername","accountAuditAction","projects","accountAuditChange"].map(k=><th key={k}>{t(k)}</th>)}</tr></thead>
        <tbody>{page.events.map(row=><tr key={row.id}><td><bdi>{row.occurred_at.slice(0,19).replace("T"," ")}</bdi></td><td><bdi>{row.actor}</bdi></td><td><bdi>{row.target}</bdi></td>
          <td>{t("accountEvent_"+row.action)}</td><td><bdi>{row.project_code??"—"}</bdi></td>
          <td>{row.previous||row.current?<>{row.previous?t(roleKey(row.previous)):"—"} → {row.current?t(row.action==="account_created"?(row.current==="member"?"memberAccount":"administrator"):roleKey(row.current)):"—"}</>:"—"}</td></tr>)}</tbody>
      </table></div>
      {!page.events.length&&<p>{t("accountAuditEmpty")}</p>}
      <div className="access-actions"><button type="button" className="secondary-button" disabled={before==null} onClick={()=>navigate(null)}>{t("accountLatest")}</button>
        <button type="button" className="secondary-button" disabled={page.next_before_id==null} onClick={()=>navigate(page.next_before_id)}>{t("accountOlder")}</button></div>
    </>}
  </section>;
}

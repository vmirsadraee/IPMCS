import { useContext, useEffect, useState } from "react";
import { AuthContext, apiFetch } from "../context/authContext.js";
import { useLanguage } from "../context/LanguageContext.jsx";
import { AccountAdminDetails, AccountAuditPanel } from "./AccountAdminDetails.jsx";

const base="/api/user-management";
const roleLabel=level=>"accessRole_"+level;
async function request(path, method="GET", body, signal) {
  const response=await apiFetch(base+path,{method,signal,
    ...(body===undefined?{}:{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
  if(!response.ok){
    let detail;
    try{detail=(await response.json()).detail;}catch{/* HTTP fallback */}
    throw new Error(typeof detail==="string"?detail:Array.isArray(detail)?detail.map(x=>x.msg).join("; "):String(response.status));
  }
  return response.json();
}

export function ProjectAccessPanel({projectId,onChanged}) {
  const {t}=useLanguage();
  const [data,setData]=useState(null), [error,setError]=useState(""), [busy,setBusy]=useState(false);
  const [username,setUsername]=useState(""), [level,setLevel]=useState("viewer"), [version,setVersion]=useState(0);
  useEffect(()=>{
    const controller=new AbortController();
    request(`/projects/${projectId}/members`,"GET",undefined,controller.signal).then(result=>{
      if(!controller.signal.aborted)setData(result);
    }).catch(err=>{if(!controller.signal.aborted){setData(null);setError(err.message);}});
    return ()=>controller.abort();
  },[projectId,version]);
  async function change(method, body, id) {
    if(busy)return;
    setBusy(true);setError("");
    try{
      await request(`/projects/${projectId}/members`+(id?"/"+id:""),method,body);
      setUsername("");setVersion(n=>n+1);onChanged?.();
    }catch(err){setError(err.message);}finally{setBusy(false);}
  }
  return <section className="access-panel" aria-label={t("accessProjectMembers")}>
    <div className="access-heading"><h3>{t("accessProjectMembers")}</h3>
      <button className="secondary-button" type="button" disabled={busy} onClick={()=>{setError("");setVersion(n=>n+1);}}>{t("baselineRefresh")}</button></div>
    {error&&<p role="alert" className="auth-warning">{error}</p>}
    {!data&&!error&&<p role="status">{t("authChecking")}</p>}
    {data&&<>
      <form className="access-form" onSubmit={e=>{e.preventDefault();change("PUT",{username:username.trim(),access_level:level});}}>
        <label>{t("authUsername")}<input dir="ltr" autoComplete="off" maxLength={64} required value={username} onChange={e=>setUsername(e.target.value)}/></label>
        <label>{t("accessProjectRole")}<select value={level} onChange={e=>setLevel(e.target.value)}>
          {data.grantable.map(value=><option key={value} value={value}>{t(roleLabel(value))}</option>)}
        </select></label>
        <button className="primary-button" disabled={busy} type="submit">{t("accessGrant")}</button>
      </form>
      <p className="access-note">{t("accessGrantHelp")}</p>
      <div className="access-table-scroll"><table className="access-table">
        <thead><tr>{["authUsername","accessDisplayName","accessProjectRole","status","resourceActions"].map(key=><th key={key} scope="col">{t(key)}</th>)}</tr></thead>
        <tbody>{data.members.map(row=><tr key={row.id}>
          <td><bdi>{row.username}</bdi></td><td dir="auto">{row.display_name}</td>
          <td>{t(roleLabel(row.access_level))}</td><td>{t(row.is_active?"accessActive":"accessDisabled")}</td>
          <td>{row.can_change&&<div className="access-actions">
            <button type="button" className="secondary-button" disabled={busy||!row.is_active} onClick={()=>{setUsername(row.username);setLevel(row.access_level);}}>{t("edit")}</button>
            <button type="button" className="secondary-button" disabled={busy} onClick={()=>{if(window.confirm(t("accessRevokeConfirm")))change("DELETE",undefined,row.id);}}>{t("accessRevoke")}</button>
          </div>}</td>
        </tr>)}</tbody>
      </table></div>
      {!data.members.length&&<p>{t("accessNoMembers")}</p>}
    </>}
  </section>;
}

export default function UserManagement(){
  const {account}=useContext(AuthContext);
  const {t}=useLanguage();
  const [accounts,setAccounts]=useState([]),[projects,setProjects]=useState([]),[selected,setSelected]=useState("");
  const [selectedAccount,setSelectedAccount]=useState(null),[search,setSearch]=useState("");
  const [draft,setDraft]=useState({username:"",display_name:"",password:"",confirm:""});
  const [reset,setReset]=useState(null),[password,setPassword]=useState(""),[confirm,setConfirm]=useState("");
  const [error,setError]=useState(""),[notice,setNotice]=useState(""),[busy,setBusy]=useState(false),[version,setVersion]=useState(0);
  useEffect(()=>{
    if(account.role!=="administrator")return;
    const controller=new AbortController();
    Promise.all([request("/accounts","GET",undefined,controller.signal),
      apiFetch("/api/projects",{signal:controller.signal}).then(r=>{if(!r.ok)throw new Error(String(r.status));return r.json();})
    ]).then(([users,rows])=>{if(!controller.signal.aborted){setAccounts(users);setProjects(rows);}})
      .catch(err=>{if(!controller.signal.aborted)setError(err.message);});
    return ()=>controller.abort();
  },[account.role,version]);
  if(account.role!=="administrator")return <div className="projects-page"><p role="alert">{t("accessDenied")}</p></div>;
  async function write(path,method,payload,after) {
    if(busy)return;
    setBusy(true);setError("");setNotice("");
    try{await request(path,method,payload);after?.();setVersion(n=>n+1);setNotice(t("accessSaved"));}
    catch(err){setError(err.message);}finally{setBusy(false);}
  }
  function create(e){
    e.preventDefault();
    if(draft.password!==draft.confirm){setError(t("accessMismatch"));return;}
    const {username,display_name,password}=draft;
    write("/accounts","POST",{username,display_name,password},()=>setDraft({username:"",display_name:"",password:"",confirm:""}));
  }
  function resetPassword(e){
    e.preventDefault();
    if(password!==confirm){setError(t("accessMismatch"));return;}
    write(`/accounts/${reset.id}/password`,"PUT",{password},()=>{setReset(null);setPassword("");setConfirm("");});
  }
  function changed(){setVersion(n=>n+1);setNotice(t("accessSaved"));}
  const filtered=accounts.filter(row=>[row.username,row.display_name].some(value=>value.toLowerCase().includes(search.trim().toLowerCase())));
  function openReset(row){setReset(row);setPassword("");setConfirm("");setNotice("");setError("");}
  return <div className="projects-page user-management-page">
    <div className="page-header"><div><h1>{t("accessUsers")}</h1><p>{t("accessAdminHelp")}</p></div>
      <button className="secondary-button" type="button" disabled={busy} onClick={()=>{setError("");setVersion(n=>n+1);}}>{t("baselineRefresh")}</button></div>
    {error&&<p role="alert" className="auth-warning">{error}</p>}
    {notice&&<p role="status" className="resource-success">{notice}</p>}
    <section className="access-panel">
      <h3>{t("accessCreate")}</h3>
      <form className="access-form" onSubmit={create}>
        {["username","display_name","password","confirm"].map(key=><label key={key}>{t({username:"authUsername",display_name:"accessDisplayName",password:"authPassword",confirm:"accessConfirmPassword"}[key])}
          <input required value={draft[key]} dir={key==="display_name"?"auto":"ltr"} type={["password","confirm"].includes(key)?"password":"text"}
            autoComplete={["password","confirm"].includes(key)?"new-password":"off"} minLength={["password","confirm"].includes(key)?12:undefined}
            maxLength={{username:64,display_name:120,password:256,confirm:256}[key]}
            onChange={e=>setDraft(old=>({...old,[key]:e.target.value}))}/></label>)}
        <button className="primary-button" type="submit" disabled={busy}>{t("accessCreate")}</button>
      </form>
      <label className="access-project-picker">{t("accountSearch")}<input value={search} onChange={e=>setSearch(e.target.value)} type="search"/></label>
      <div className="access-table-scroll"><table className="access-table">
        <thead><tr>{["authUsername","accessDisplayName","accessSystemRole","status","resourceActions"].map(k=><th key={k} scope="col">{t(k)}</th>)}</tr></thead>
        <tbody>{filtered.map(row=><tr key={row.id}><td><bdi>{row.username}</bdi></td><td dir="auto">{row.display_name}</td>
          <td>{t(row.role==="administrator"?"administrator":"memberAccount")}</td><td>{t(row.is_active?"accessActive":"accessDisabled")}</td>
          <td><div className="access-actions">
            <button type="button" className="secondary-button" disabled={busy} onClick={()=>{setSelectedAccount(row.id);setReset(null);setNotice("");setError("");}}>{t("accountDetails")}</button>
            {row.role==="member"&&<>
            <button className="secondary-button" type="button" disabled={busy} onClick={()=>openReset(row)}>{t("accessResetPassword")}</button>
            <button className="secondary-button" type="button" disabled={busy} onClick={()=>{if(window.confirm(t(row.is_active?"accessDisableConfirm":"accessEnableConfirm")))write(`/accounts/${row.id}/active`,"PUT",{is_active:!row.is_active});}}>{t(row.is_active?"accessDisable":"accessEnable")}</button>
            </>}
          </div></td></tr>)}</tbody>
      </table></div>
      {reset&&<form className="access-form" onSubmit={resetPassword}>
        <strong><bdi>{reset.username}</bdi> · {t("accessResetPassword")}</strong>
        <label>{t("authPassword")}<input type="password" dir="ltr" required minLength={12} maxLength={256} autoComplete="new-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
        <label>{t("accessConfirmPassword")}<input type="password" dir="ltr" required minLength={12} maxLength={256} autoComplete="new-password" value={confirm} onChange={e=>setConfirm(e.target.value)}/></label>
        <button type="submit" className="primary-button" disabled={busy}>{t("accessResetPassword")}</button>
        <button type="button" className="secondary-button" onClick={()=>{setReset(null);setPassword("");setConfirm("");}}>{t("cancel")}</button>
      </form>}
    </section>
    {selectedAccount!=null&&<AccountAdminDetails key={selectedAccount+":"+version} userId={selectedAccount} projects={projects} request={request} onChanged={changed} onClose={()=>setSelectedAccount(null)}/>}
    <section className="access-panel">
      <h3>{t("accessProjectMembers")}</h3>
      <label className="access-project-picker">{t("projects")}<select value={selected} onChange={e=>setSelected(e.target.value)}>
        <option value="">{t("accessSelectProject")}</option>
        {projects.map(p=><option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}
      </select></label>
      {selected&&<ProjectAccessPanel key={selected+":"+version} projectId={selected} onChanged={changed}/>}
    </section>
    <AccountAuditPanel key={version} accounts={accounts} request={request} version={version}/>
  </div>;
}

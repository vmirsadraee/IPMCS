import { useContext, useState } from "react";
import { AuthContext, apiFetch } from "../context/authContext.js";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function MyAccount() {
  const {account, updateAccount, passwordChanged} = useContext(AuthContext);
  const {t} = useLanguage();
  const [name,setName] = useState(account.display_name);
  const [draft,setDraft] = useState({current_password:"",new_password:"",confirm:""});
  const [error,setError] = useState(""), [notice,setNotice] = useState(""), [busy,setBusy] = useState(false);
  async function save(path, payload) {
    if (busy) return;
    setBusy(true);setError("");setNotice("");
    try {
      const response=await apiFetch("/api/auth/"+path,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
      if (!response.ok) {
        setError(response.status===429?"authLocked":path==="password"&&response.status===403?"accountWrongPassword":
          response.status===422?"accountInvalidInput":"authRequestFailed");
        return;
      }
      const result=await response.json();
      if(path==="profile") {
        updateAccount(result);setName(result.display_name);setNotice("accessSaved");
      } else {
        setDraft({current_password:"",new_password:"",confirm:""});
        passwordChanged();
      }
    } catch {setError("authRequestFailed");}
    finally {setBusy(false);}
  }
  function changePassword(event) {
    event.preventDefault();
    if(draft.new_password!==draft.confirm){setError("accessMismatch");return;}
    if(draft.current_password===draft.new_password){setError("accountDifferentPassword");return;}
    save("password",{current_password:draft.current_password,new_password:draft.new_password});
  }
  return <div className="projects-page my-account-page">
    <div className="page-header"><div><h1>{t("accountSettings")}</h1></div></div>
    {error&&<p className="auth-warning" role="alert">{t(error)}</p>}
    {notice&&<p className="resource-success" role="status">{t(notice)}</p>}
    <section className="access-panel">
      <h3>{t("accountProfile")}</h3>
      <dl className="account-facts"><div><dt>{t("authUsername")}</dt><dd><bdi>{account.username}</bdi></dd></div>
        <div><dt>{t("accessSystemRole")}</dt><dd>{t(account.role==="administrator"?"administrator":"memberAccount")}</dd></div></dl>
      <form className="access-form" onSubmit={e=>{e.preventDefault();save("profile",{display_name:name.trim()});}}>
        <label>{t("accessDisplayName")}<input dir="auto" required maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></label>
        <button className="primary-button" type="submit" disabled={busy||!name.trim()||name.trim()===account.display_name}>{t("accountSave")}</button>
      </form>
    </section>
    <section className="access-panel">
      <h3>{t("accountChangePassword")}</h3>
      <p className="access-note">{t("accountPasswordHelp")}</p>
      <form className="access-form" onSubmit={changePassword}>
        {Object.keys(draft).map(key=><label key={key}>{t({current_password:"accountCurrentPassword",new_password:"accountNewPassword",confirm:"accessConfirmPassword"}[key])}
          <input required type="password" dir="ltr" name={key} minLength={key==="current_password"?undefined:12} maxLength={256}
            autoComplete={key==="current_password"?"current-password":"new-password"} value={draft[key]} disabled={busy}
            onChange={e=>setDraft(old=>({...old,[key]:e.target.value}))}/></label>)}
        <button className="primary-button" disabled={busy} type="submit">{t("accountChangePassword")}</button>
      </form>
    </section>
  </div>;
}

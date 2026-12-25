import { useEffect, useState } from "react";
import { AuthContext, SESSION_EXPIRED, setExpectedAccount } from "./authContext";
import { useLanguage } from "./LanguageContext";

async function auth(path, options) {
  const response = await fetch("/api/auth/" + path, {cache:"no-store", ...options});
  if (!response.ok) {
    const error = new Error("authRequestFailed");
    error.status = response.status;
    throw error;
  }
  return response.json();
}

function Login({ onLogin, message }) {
  const { t, language, setLanguage } = useLanguage();
  const [username,setUsername] = useState("");
  const [password,setPassword] = useState("");
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);setError("");
    try {
      const account = await auth("login", {method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({username,password})});
      setPassword("");onLogin(account);
    } catch (err) {
      setError(err.status === 401 ? "authInvalid" : err.status === 429 ? "authLocked" : "authRequestFailed");
      setPassword("");
    } finally {setBusy(false);}
  }
  return <main className="auth-page" dir={language==="fa"?"rtl":"ltr"}>
    <section className="auth-card">
      <div className="auth-brand"><span className="logo-mark" aria-hidden="true">IP</span><strong>IPMCS</strong></div>
      <h1>{t("authSignIn")}</h1>
      <p>{t("authSignInHint")}</p>
      {message&&<p className="auth-warning" role="status">{t(message)}</p>}
      {error&&<p className="auth-warning" role="alert">{t(error)}</p>}
      <form className="auth-form" onSubmit={submit}>
        <label>{t("authUsername")}<input dir="ltr" name="username" autoComplete="username" required maxLength={64}
          value={username} disabled={busy} onChange={e=>setUsername(e.target.value)}/></label>
        <label>{t("authPassword")}<input dir="ltr" name="password" autoComplete="current-password" type="password" required maxLength={256}
          value={password} disabled={busy} onChange={e=>setPassword(e.target.value)}/></label>
        <button type="submit" className="primary-button" disabled={busy}>{t(busy?"authChecking":"authSignIn")}</button>
      </form>
      <button type="button" className="auth-language" onClick={()=>setLanguage(language==="en"?"fa":"en")}>{language==="en"?"فارسی":"English"}</button>
      <p className="auth-help">{t("authLocalSetup")}</p>
    </section>
  </main>;
}

export default function AuthGate({ children }) {
  const { t } = useLanguage();
  const [account,setAccount] = useState(null);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState("");
  const [message,setMessage] = useState("");
  const [attempt,setAttempt] = useState(0);
  const [signingOut,setSigningOut] = useState(false);
  useEffect(()=>{
    const controller = new AbortController();
    auth("me",{signal:controller.signal}).then(user=>{
      if(!controller.signal.aborted){setExpectedAccount(user);setAccount(user);}
    }).catch(err=>{
      if(!controller.signal.aborted && err.status!==401)setError("authRequestFailed");
    }).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    const expire=()=>{setExpectedAccount(null);setAccount(null);setMessage("authExpired");setError("");};
    window.addEventListener(SESSION_EXPIRED,expire);
    return ()=>{controller.abort();window.removeEventListener(SESSION_EXPIRED,expire);};
  },[attempt]);

  // Check a focused/idle workspace too, so another login or logout does
  // not leave the old session's screen showing indefinitely.
  useEffect(()=>{
    if(!account)return;
    const controller=new AbortController();
    async function check(){
      try{
        const user=await auth("me",{signal:controller.signal});
        if(!controller.signal.aborted && (user.username!==account.username || user.role!==account.role)){
          setExpectedAccount(null);setAccount(null);setMessage("authExpired");
        }else if(!controller.signal.aborted && user.display_name!==account.display_name){
          setAccount(user);
        }
      }catch(err){
        if(!controller.signal.aborted&&err.status===401){setExpectedAccount(null);setAccount(null);setMessage("authExpired");}
      }
    }
    window.addEventListener("focus",check);
    const interval=window.setInterval(check,30000);
    return ()=>{controller.abort();window.removeEventListener("focus",check);window.clearInterval(interval);};
  },[account]);

  async function logout(){
    if(signingOut)return;
    setSigningOut(true);setError("");
    try{
      await auth("logout",{method:"POST",headers:{"X-IPMCS-Account":account.username}});
      setExpectedAccount(null);setAccount(null);setMessage("");
    }catch(err){if(err.status===401){setExpectedAccount(null);setAccount(null);setMessage("authExpired");}else setError("authLogoutFailed");}
    finally{setSigningOut(false);}
  }

  function updateAccount(user){
    if(user.username===account?.username&&user.role===account.role)setAccount(user);
  }
  function passwordChanged(){
    setExpectedAccount(null);setAccount(null);setError("");setMessage("accountPasswordChanged");
  }

  if(loading)return <main className="auth-page"><section className="auth-card" role="status">{t("authChecking")}</section></main>;
  if(!account&&error)return <main className="auth-page"><section className="auth-card">
    <p role="alert">{t(error)}</p><button className="primary-button" type="button" onClick={()=>{setError("");setLoading(true);setAttempt(n=>n+1);}}>{t("workspaceRetry")}</button>
  </section></main>;
  if(!account)return <Login message={message} onLogin={user=>{setExpectedAccount(user);setAccount(user);setMessage("");}}/>;
  return <AuthContext.Provider key={account.username} value={{account,logout,signingOut,error,updateAccount,passwordChanged}}>{children}</AuthContext.Provider>;
}

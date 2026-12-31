import { useEffect, useState } from "react";
import { AuthContext, SESSION_EXPIRED, setExpectedAccount } from "./authContext";
import { useLanguage } from "./LanguageContext";

import AuthEntrance, { AuthFrame } from "./AuthEntrance";
import { auth } from "./authRequest";
import { consumeAuthEntry } from "./authEntry";

// Capture and scrub the fragment before BrowserRouter initializes. The proof
// stays in React memory only and is discarded on completion, cancel or login.
let initialEntry = consumeAuthEntry(window.location, window.history);

export default function AuthGate({ children }) {
  const { t } = useLanguage();
  const [account,setAccount] = useState(null);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState("");
  const [entry,setEntry] = useState(initialEntry);
  const [message,setMessage] = useState(initialEntry?.mode === "login" ? initialEntry.message : "");
  useEffect(() => { initialEntry = null; }, []);
  const [attempt,setAttempt] = useState(0);
  const [signingOut,setSigningOut] = useState(false);
  useEffect(()=>{
    const controller = new AbortController();
    auth("me",{signal:controller.signal}).then(user=>{
      if(!controller.signal.aborted){setExpectedAccount(user);setAccount(user);setEntry(null);setMessage("");}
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

  if(loading)return <AuthFrame><p role="status">{t("authChecking")}</p></AuthFrame>;
  if(!account&&error)return <AuthFrame>
    <p role="alert">{t(error)}</p><button className="primary-button" type="button" onClick={()=>{setError("");setLoading(true);setAttempt(n=>n+1);}}>{t("workspaceRetry")}</button>
  </AuthFrame>;
  if(!account)return <AuthEntrance entry={entry} discardEntry={()=>setEntry(null)} message={message} onLogin={user=>{setExpectedAccount(user);setAccount(user);setEntry(null);setMessage("");}}/>;
  return <AuthContext.Provider key={account.username} value={{account,logout,signingOut,error,updateAccount,passwordChanged}}>{children}</AuthContext.Provider>;
}

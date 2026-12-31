import { useEffect, useRef, useState } from "react";
import { useAuthLanguage } from "./authLanguage";
import { auth, authPost } from "./authRequest";
import { trustedGoogleAuthorizationUrl } from "./authEntry";

export function AuthFrame({ children }) {
  const { language, setLanguage, t } = useAuthLanguage();
  return <main className="auth-page" dir={language === "fa" ? "rtl" : "ltr"}>
    <section className="auth-card" aria-label={t("authWorkspace")}>
      <div className="auth-top">
        <div className="auth-brand"><span className="logo-mark" aria-hidden="true">IP</span><strong>IPMCS</strong></div>
        <button type="button" className="auth-language" onClick={() => setLanguage(language === "en" ? "fa" : "en")}>{language === "en" ? "فارسی" : "English"}</button>
      </div>
      {children}
    </section>
  </main>;
}

const disabledOptions = { email_registration: false, google_signin: false };
function errorKey(err, action) {
  if (err.status === 429) return action === "login" ? "authLocked" : "authTryLater";
  if (err.status === 404 || err.status === 503) return "authOptionUnavailable";
  if (action === "login" && err.status === 401) return "authInvalid";
  if (action === "login" && err.status === 403) return "authAccessUnavailable";
  if (action === "complete" && [400, 409].includes(err.status)) return "authProofInvalid";
  if (err.status === 422) return action === "register" ? "authEmailInvalid" : "authFieldsInvalid";
  return action === "google" ? "authGoogleFailed" : "authRequestFailed";
}

export default function AuthEntrance({ onLogin, message, entry, discardEntry }) {
  const { t } = useAuthLanguage();
  const [mode, setMode] = useState(entry?.mode || "login");
  const [options, setOptions] = useState(null);
  const [optionsFailed, setOptionsFailed] = useState(false);
  const [optionsAttempt, setOptionsAttempt] = useState(0);
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState(entry?.mode !== "login" ? entry?.message || "" : "");
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const heading = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    auth("options", {signal: controller.signal}).then(result => {
      if (!controller.signal.aborted) {
        setOptions({
          email_registration: result.email_registration === true,
          google_signin: result.google_signin === true,
        });
        setOptionsFailed(false);
      }
    }).catch(() => {
      if (!controller.signal.aborted) { setOptions(disabledOptions); setOptionsFailed(true); }
    });
    return () => controller.abort();
  }, [optionsAttempt]);

  useEffect(() => { heading.current?.focus(); }, [mode]);
  useEffect(() => {
    function restored(event) {
      if (event.persisted) { inFlight.current = false; setBusy(false); }
    }
    window.addEventListener("pageshow", restored);
    return () => window.removeEventListener("pageshow", restored);
  }, []);

  function changeMode(next, nextNotice = "") {
    if (mode === "complete" && next !== "complete") discardEntry();
    setMode(next); setNotice(nextNotice); setError(""); setPassword(""); setConfirmation("");
    setDisplayName("");
  }

  async function submit(event, action) {
    event?.preventDefault();
    if (inFlight.current) return;
    if (action === "complete" && password !== confirmation) {
      setError("authPasswordMismatch"); return;
    }
    if (action === "complete" && !displayName.trim()) {
      setError("authFieldsInvalid"); return;
    }
    inFlight.current = true; setBusy(true); setError(""); setNotice("");
    let redirecting = false;
    try {
      if (action === "login") {
        const account = await authPost("login", {username, password});
        setPassword(""); onLogin(account);
      } else if (action === "register") {
        await authPost("registration/start", {email: email.trim()});
        changeMode("sent");
      } else if (action === "complete") {
        await authPost("registration/complete", {
          token: entry?.token, display_name: displayName.trim(), password,
        });
        changeMode("login", "authRegistered");
      } else if (action === "google") {
        const result = await authPost("google/start");
        window.location.assign(trustedGoogleAuthorizationUrl(result.authorization_url));
        redirecting = true;
      }
    } catch (err) {
      if (action === "complete" && [400, 409].includes(err.status)) {
        changeMode(options?.email_registration ? "register" : "login", "authProofInvalid");
      } else {
        setError(errorKey(err, action));
      }
      setPassword(""); setConfirmation("");
    } finally {
      if (!redirecting) { inFlight.current = false; setBusy(false); }
    }
  }

  const titles = { login: "authSignIn", register: "authCreateAccount", sent: "authCheckEmail", complete: "authCompleteAccount" };
  const hints = { login: "authSignInHint", register: "authTrialHint", sent: "authEmailRequested", complete: "authChoosePassword" };
  return <AuthFrame>
    <h1 ref={heading} tabIndex={-1}>{t(titles[mode])}</h1>
    <p className="auth-intro">{t(hints[mode])}</p>
    {mode === "login" && message && !notice && <p className="auth-warning" role="status">{t(message)}</p>}
    {notice && <p className={notice === "authRegistered" ? "auth-success" : "auth-warning"} role="status">{t(notice)}</p>}
    {error && <p className="auth-warning" role="alert">{t(error)}</p>}
    {mode === "login" && <>
      <form className="auth-form" onSubmit={e => submit(e, "login")}>
        <label>{t("authUsernameOrEmail")}<input dir="ltr" name="username" autoComplete="username" required maxLength={254}
          value={username} disabled={busy} onChange={e => setUsername(e.target.value)}/></label>
        <label>{t("authPassword")}<input dir="ltr" name="password" autoComplete="current-password" type="password" required maxLength={256}
          value={password} disabled={busy} onChange={e => setPassword(e.target.value)}/></label>
        <button type="submit" className="primary-button" disabled={busy}>{t(busy ? "authChecking" : "authSignIn")}</button>
      </form>
      {options?.google_signin && <>
        <div className="auth-divider"><span>{t("authOr")}</span></div>
        <button className="auth-provider" type="button" disabled={busy} onClick={() => submit(null, "google")}>{t("authGoogleContinue")}</button>
      </>}
      {options?.email_registration && <div className="auth-create">
        <button className="auth-link" type="button" disabled={busy} onClick={() => changeMode("register")}>{t("authCreateAccount")}</button>
        <p>{t("authTrialHint")}</p>
      </div>}
      {options?.google_signin && !options?.email_registration && <p className="auth-trial-note">{t("authTrialHint")}</p>}
      {options && !options.email_registration && !options.google_signin && !optionsFailed && <p className="auth-help">{t("authLocalSetup")}</p>}
      {optionsFailed && <div className="auth-help"><p role="status">{t("authOptionsFailed")}</p><button className="auth-link" disabled={busy} type="button" onClick={() => setOptionsAttempt(n => n + 1)}>{t("workspaceRetry")}</button></div>}
    </>}
    {mode === "register" && <>
      {options?.email_registration ? <form className="auth-form" onSubmit={e => submit(e, "register")}>
        <label>{t("authEmail")}<input dir="ltr" name="email" type="email" autoComplete="email" required maxLength={254}
          value={email} disabled={busy} onChange={e => setEmail(e.target.value)}/></label>
        <button type="submit" className="primary-button" disabled={busy}>{t(busy ? "authChecking" : "authSendVerification")}</button>
      </form> : <p role="status">{t(options ? "authOptionUnavailable" : "authChecking")}</p>}
      <button className="auth-link auth-back" type="button" disabled={busy} onClick={() => changeMode("login")}>{t("authBackToLogin")}</button>
    </>}
    {mode === "sent" && <>
      <p className="auth-help">{t("authEmailNotReceived")}</p>
      <button className="auth-link auth-back" type="button" disabled={busy} onClick={() => changeMode("register")}>{t("authRequestAnotherLink")}</button>
      <button className="auth-link auth-back" type="button" disabled={busy} onClick={() => changeMode("login")}>{t("authBackToLogin")}</button>
    </>}
    {mode === "complete" && <>
      {options?.email_registration ? <form className="auth-form" onSubmit={e => submit(e, "complete")}>
        <label>{t("authDisplayName")}<input name="display_name" autoComplete="name" required maxLength={120}
          value={displayName} disabled={busy} onChange={e => setDisplayName(e.target.value)}/></label>
        <label>{t("authPassword")}<input dir="ltr" name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={256}
          aria-describedby="password-policy" value={password} disabled={busy} onChange={e => setPassword(e.target.value)}/></label>
        <small id="password-policy">{t("authPasswordPolicy")}</small>
        <label>{t("authConfirmPassword")}<input dir="ltr" name="confirmation" type="password" autoComplete="new-password" required minLength={12} maxLength={256}
          value={confirmation} disabled={busy} onChange={e => setConfirmation(e.target.value)}/></label>
        <button type="submit" className="primary-button" disabled={busy}>{t(busy ? "authChecking" : "authCompleteAccount")}</button>
      </form> : <><p role="status">{t(options ? "authOptionUnavailable" : "authChecking")}</p>
        {optionsFailed && <button className="auth-link" type="button" onClick={() => setOptionsAttempt(n => n + 1)}>{t("workspaceRetry")}</button>}</>}
      <button className="auth-link auth-back" type="button" disabled={busy} onClick={() => changeMode(options?.email_registration ? "register" : "login")}>{t(options?.email_registration ? "authRequestAnotherLink" : "authBackToLogin")}</button>
    </>}
  </AuthFrame>;
}

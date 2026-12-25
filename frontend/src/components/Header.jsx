import { useContext } from "react";
import { AuthContext } from "../context/authContext";
import { useLocation, Link } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext";

export default function Header() {
  const { language, setLanguage, t } = useLanguage();
  const { pathname } = useLocation();
  const {account,logout,signingOut,error} = useContext(AuthContext);
  const inProject = /^\/projects\/[^/]+/.test(pathname);
  const inProjects = pathname.startsWith("/projects");
  return <header className="header">
    <nav className="workspace-breadcrumb" aria-label={t("workspaceNavigation")}>
      {inProject ? <>
        <Link to="/projects">{t("projects")}</Link>
        <span aria-hidden="true"> / </span>
        <strong aria-current="page">{t("projectControlCenter")}</strong>
      </> : <strong aria-current="page">{t(inProjects?"projects":pathname.startsWith("/users")?"accessUsers":pathname==="/account"?"accountSettings":"dashboard")}</strong>}
    </nav>
    <div className="header-actions">
      <div role="group" aria-label={t("workspaceLanguage")} className="workspace-language">
        <button type="button" lang="en" aria-pressed={language==="en"} onClick={()=>setLanguage("en")}>EN</button>
        <button type="button" lang="fa" aria-pressed={language==="fa"} onClick={()=>setLanguage("fa")}>فارسی</button>
      </div>
      <div className="workspace-account">
        <span className="workspace-account-avatar" aria-hidden="true">{Array.from(account.display_name).slice(0,2).join("").toUpperCase()}</span>
        <Link to="/account" className="workspace-account-name account-profile-link" title={t("accountSettings")}><strong dir="auto">{account.display_name}</strong><small>{t("accountSettings")}</small></Link>
        <button type="button" className="secondary-button" disabled={signingOut} onClick={logout}>{t("authSignOut")}</button>
      </div>
      {error&&<span className="auth-warning" role="alert">{t(error)}</span>}
    </div>
  </header>;
}

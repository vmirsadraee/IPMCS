import { useContext } from "react";
import { AuthContext } from "../context/authContext";
import { NavLink } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext";

export default function Sidebar({compact,toggleNavigation}) {
  const { t } = useLanguage();
  const {account}=useContext(AuthContext);
  return <aside className="sidebar">
    <NavLink to="/" className="sidebar-logo" aria-label="IPMCS">
      <div className="logo-mark" aria-hidden="true">IP</div>
      <div className="workspace-brand-text"><h2>IPMCS</h2><span>{t("projectControlCenter")}</span></div>
    </NavLink>
    <button type="button" className="workspace-nav-toggle" aria-expanded={!compact} aria-controls="workspace-side-nav" onClick={toggleNavigation} title={t(compact?"workspaceExpandNav":"workspaceCompactNav")} aria-label={t(compact?"workspaceExpandNav":"workspaceCompactNav")}><span aria-hidden="true">{compact?"»":"«"}</span><span>{t("workspaceCompactNav")}</span></button>
    <nav id="workspace-side-nav" className="sidebar-nav" aria-label={t("main")}>
      <NavLink to="/" end aria-label={t("dashboard")} title={t("dashboard")} className={({isActive}) => `nav-item${isActive?" active":""}`}>
        <span aria-hidden="true">▦</span><span>{t("dashboard")}</span>
      </NavLink>
      <NavLink to="/projects" aria-label={t("projects")} title={t("projects")} className={({isActive}) => `nav-item${isActive?" active":""}`}>
        <span aria-hidden="true">□</span><span>{t("projects")}</span>
      </NavLink>
      {account.role==="administrator"&&<NavLink to="/users" aria-label={t("accessUsers")} title={t("accessUsers")} className={({isActive})=>`nav-item${isActive?" active":""}`}><span aria-hidden="true">♙</span><span>{t("accessUsers")}</span></NavLink>}
    </nav>
  </aside>;
}

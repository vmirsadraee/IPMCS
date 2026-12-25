import { NavLink } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext";

export default function Sidebar() {
  const { t } = useLanguage();
  return <aside className="sidebar">
    <NavLink to="/" className="sidebar-logo" aria-label="IPMCS">
      <div className="logo-mark" aria-hidden="true">IP</div>
      <div><h2>IPMCS</h2><span>{t("projectControlCenter")}</span></div>
    </NavLink>
    <nav className="sidebar-nav" aria-label={t("main")}>
      <NavLink to="/" end className={({isActive}) => `nav-item${isActive?" active":""}`}>
        <span aria-hidden="true">▦</span><span>{t("dashboard")}</span>
      </NavLink>
      <NavLink to="/projects" className={({isActive}) => `nav-item${isActive?" active":""}`}>
        <span aria-hidden="true">□</span><span>{t("projects")}</span>
      </NavLink>
    </nav>
  </aside>;
}

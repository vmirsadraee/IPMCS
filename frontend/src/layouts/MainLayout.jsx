import { useState } from "react";
import Sidebar from "../components/Sidebar";
import Header from "../components/Header";
import { useLanguage } from "../context/LanguageContext";

export default function MainLayout({ children }) {
  const { direction, t } = useLanguage();
  const [compact,setCompact]=useState(()=>{
    try{return localStorage.getItem("ipmcs-compact-navigation")==="true";}catch{return false;}
  });
  function toggleNavigation(){
    const next=!compact;
    setCompact(next);
    try{localStorage.setItem("ipmcs-compact-navigation",String(next));}catch{/* optional preference */}
  }
  return <div className={`app-layout ${direction}${compact?" workspace-nav-compact":""}`} dir={direction}>
    <a className="workspace-skip" href="#workspace-main">{t("workspaceSkip")}</a>
    <Sidebar compact={compact} toggleNavigation={toggleNavigation}/>
    <div className="main-area">
      <Header />
      <main className="content-area" id="workspace-main" tabIndex={-1}>{children}</main>
    </div>
  </div>;
}

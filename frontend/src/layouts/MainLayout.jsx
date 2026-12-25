import Sidebar from "../components/Sidebar";
import Header from "../components/Header";
import { useLanguage } from "../context/LanguageContext";

export default function MainLayout({ children }) {
  const { direction, t } = useLanguage();
  return <div className={`app-layout ${direction}`} dir={direction}>
    <a className="workspace-skip" href="#workspace-main">{t("workspaceSkip")}</a>
    <Sidebar />
    <div className="main-area">
      <Header />
      <main className="content-area" id="workspace-main" tabIndex={-1}>{children}</main>
    </div>
  </div>;
}

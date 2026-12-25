import { lazy, Suspense } from "react";
import { useLanguage } from "./context/LanguageContext";
import { BrowserRouter, Routes, Route } from "react-router-dom";

import AuthGate from "./context/AuthGate";
import MainLayout from "./layouts/MainLayout";
import Dashboard from "./pages/Dashboard";
const Projects = lazy(() => import("./pages/Projects"));
const UserManagement = lazy(() => import("./pages/UserManagement"));
const MyAccount = lazy(() => import("./pages/MyAccount"));
const ProjectDetails = lazy(() => import("./pages/ProjectDetails"));

function App() {
  const {t}=useLanguage();
  return (
    <BrowserRouter>
      <AuthGate>
      <MainLayout>
        <Suspense fallback={<p role="status" className="projects-message">{t("loadingProject")}</p>}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/projects" element={<Projects />} />
          <Route path="/users" element={<UserManagement />} />
          <Route path="/account" element={<MyAccount />} />
          <Route
            path="/projects/:id"
            element={<ProjectDetails />}
          />
        </Routes>
        </Suspense>
      </MainLayout>
      </AuthGate>
    </BrowserRouter>
  );
}

export default App;
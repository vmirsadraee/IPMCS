import { BrowserRouter, Routes, Route } from "react-router-dom";

import AuthGate from "./context/AuthGate";
import MainLayout from "./layouts/MainLayout";
import Dashboard from "./pages/Dashboard";
import Projects from "./pages/Projects";
import ProjectDetails from "./pages/ProjectDetails";

function App() {
  return (
    <BrowserRouter>
      <AuthGate>
      <MainLayout>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/projects" element={<Projects />} />
          <Route
            path="/projects/:id"
            element={<ProjectDetails />}
          />
        </Routes>
      </MainLayout>
      </AuthGate>
    </BrowserRouter>
  );
}

export default App;
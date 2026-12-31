import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./App.css";
import App from "./App.jsx";
// Keep the pre-split stylesheet cascade: these module styles must load
// before Workspace overrides, even when their React pages are lazy-loaded.
import "./pages/ProjectDetails.css";
import "./pages/project-details/ResourceCostSection.css";
import "./pages/project-details/GanttSchedule.css";
import "./pages/project-details/BaselineSchedule.css";
import "./pages/project-details/ProgressCurve.css";
import "./pages/project-details/ForecastSchedule.css";
import "./pages/project-details/CellularVariance.css";
import "./pages/project-details/ManagementReport.css";
import "./Workspace.css";
import "./context/AuthEntrance.css";
import { LanguageProvider } from "./context/LanguageContext.jsx";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <LanguageProvider>
      <App />
    </LanguageProvider>
  </StrictMode>
);
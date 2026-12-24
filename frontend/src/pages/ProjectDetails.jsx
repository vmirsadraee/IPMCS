import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext";
import "./ProjectDetails.css";
import { getTranslation, clampProgress } from "./project-details/utils";
import WBSSection from "./project-details/WBSSection";
import ProjectSummaryTabs from "./project-details/ProjectSummaryTabs";
import ResourceCostSection from "./project-details/ResourceCostSection";
import ScheduleSection from "./project-details/ScheduleSection";


// =========================================
// Project Details
// =========================================

function ProjectDetails() {

  const { t } = useLanguage();

  const { id } = useParams();

  const navigate =
    useNavigate();


  const [project, setProject] =
    useState(null);

  const [wbs, setWbs] =
    useState(null);

  const [projectProgress, setProjectProgress] =
    useState(null);


  const [expandedTasks, setExpandedTasks] =
    useState(new Set());


  const [activeTab, setActiveTab] =
    useState("overview");


  const [selectedTask, setSelectedTask] =
    useState(null);


  const [addChildTaskId, setAddChildTaskId] =
    useState(null);


  const [loading, setLoading] =
    useState(true);

  const [error, setError] =
    useState("");


  // =======================================
  // Control Center Tabs
  // =======================================

  const controlTabs = [
    {
      id: "overview",
      label: getTranslation(
        t,
        "overview",
        "Overview"
      ),
    },
    {
      id: "wbs",
      label: getTranslation(
        t,
        "wbs",
        "WBS"
      ),
    },
    {
      id: "schedule",
      label: getTranslation(
        t,
        "schedule",
        "Schedule"
      ),
    },
    {
      id: "resources",
      label: getTranslation(
        t,
        "resources",
        "Resources"
      ),
    },
    {
      id: "costs",
      label: getTranslation(
        t,
        "costs",
        "Costs"
      ),
    },
    {
      id: "reports",
      label: getTranslation(
        t,
        "reports",
        "Reports"
      ),
    },
  ];


  // =======================================
  useEffect(() => {

    let cancelled = false;


    async function initialLoad() {

      setLoading(true);
      setError("");

      try {

        const [
          projectsResponse,
          wbsResponse,
          progressResponse,
        ] = await Promise.all([

          fetch(
            "http://127.0.0.1:8000/api/projects"
          ),

          fetch(
            `http://127.0.0.1:8000/api/projects/${id}/wbs`
          ),

          fetch(
            `http://127.0.0.1:8000/api/projects/${id}/progress`
          ),

        ]);


        if (
          !projectsResponse.ok ||
          !wbsResponse.ok ||
          !progressResponse.ok
        ) {

          throw new Error(
            "Failed to fetch project details"
          );

        }


        const [
          projectsData,
          wbsData,
          progressData,
        ] = await Promise.all([

          projectsResponse.json(),

          wbsResponse.json(),

          progressResponse.json(),

        ]);


        if (cancelled) {
          return;
        }


        const selectedProject =
          projectsData.find(
            (item) =>
              String(item.id) ===
              String(id)
          );


        if (!selectedProject) {

          setError(
            "projectNotFound"
          );

          return;

        }


        setProject(
          selectedProject
        );

        setWbs(
          wbsData
        );

        setProjectProgress(
          progressData
        );


        const initialExpanded =
          new Set();


        function collectExpandableTasks(
          tasks
        ) {

          if (!Array.isArray(tasks)) {
            return;
          }


          tasks.forEach(
            (task) => {

              if (
                Array.isArray(
                  task.children
                ) &&
                task.children.length > 0
              ) {

                initialExpanded.add(
                  task.id
                );

                collectExpandableTasks(
                  task.children
                );

              }

            }
          );

        }


        collectExpandableTasks(
          wbsData?.tasks || []
        );


        setExpandedTasks(
          initialExpanded
        );

      } catch (loadError) {

        console.error(
          loadError
        );

        if (!cancelled) {

          setError(
            "backendError"
          );

        }

      } finally {

        if (!cancelled) {

          setLoading(false);

        }

      }

    }


    initialLoad();


    return () => {

      cancelled = true;

    };

  }, [id]);


  // =======================================
  // Toggle WBS Task
  // =======================================

  const toggleTask =
    (taskId) => {

      setExpandedTasks(
        (current) => {

          const next =
            new Set(current);


          if (next.has(taskId)) {

            next.delete(taskId);

          } else {

            next.add(taskId);

          }


          return next;

        }
      );

    };


  // =======================================
  // Select WBS Task
  // =======================================

  const selectTask =
    (task) => {

      setSelectedTask(
        (current) => {

          if (
            current?.id ===
            task.id
          ) {

            return null;

          }

          return task;

        }
      );

    };


  // =======================================
  // Close Task Details
  // =======================================

  const closeTaskDetails =
    () => {

      setSelectedTask(
        null
      );

    };


  // =======================================
  // Add Child
  // =======================================

  const startAddChild =
    (taskId) => {

      setSelectedTask(
        null
      );

      setAddChildTaskId(
        taskId
      );


      // Make sure the parent
      // is expanded.

      setExpandedTasks(
        (current) => {

          const next =
            new Set(current);

          next.add(taskId);

          return next;

        }
      );

    };


  const cancelAddChild =
    () => {

      setAddChildTaskId(
        null
      );

    };

// =======================================
// Refresh WBS and Execution State
// =======================================

const refreshExecutionState = async () => {
  const [
    wbsResponse,
    progressResponse,
  ] = await Promise.all([
    fetch(
      `http://127.0.0.1:8000/api/projects/${id}/wbs`
    ),
    fetch(
      `http://127.0.0.1:8000/api/projects/${id}/progress`
    ),
  ]);

  if (
    !wbsResponse.ok ||
    !progressResponse.ok
  ) {
    throw new Error(
      "Failed to refresh WBS and project progress."
    );
  }

  const [
    wbsData,
    progressData,
  ] = await Promise.all([
    wbsResponse.json(),
    progressResponse.json(),
  ]);

  setWbs(wbsData);
  setProjectProgress(progressData);

  // Update the selected task with fresh data.
  if (selectedTask?.id != null) {
    const findTask = (tasks) => {
      if (!Array.isArray(tasks)) {
        return null;
      }

      for (const task of tasks) {
        if (task.id === selectedTask.id) {
          return task;
        }

        const found = findTask(
          task.children
        );

        if (found) {
          return found;
        }
      }

      return null;
    };

    const refreshedTask = findTask(
      wbsData?.tasks
    );

    if (refreshedTask) {
      setSelectedTask(refreshedTask);
    }
  }

  return wbsData;
};


// =======================================
// Handle Child Task Creation
// =======================================

const handleChildCreated = async () => {
  setAddChildTaskId(null);

  try {
    const wbsData =
      await refreshExecutionState();

    /*
     * Expand all levels after
     * adding a new child.
     */

    const expanded = new Set();

    function collect(tasks) {
      if (!Array.isArray(tasks)) {
        return;
      }

      tasks.forEach((task) => {
        if (
          Array.isArray(task.children) &&
          task.children.length > 0
        ) {
          expanded.add(task.id);
          collect(task.children);
        }
      });
    }

    collect(wbsData?.tasks || []);

    setExpandedTasks(expanded);
  } catch (refreshError) {
    console.error(refreshError);
    setError("backendError");
  }
};

  // =======================================
  // Loading
  // =======================================

  if (loading) {

    return (

      <div className="project-details-page">

        <p className="projects-message">
          {getTranslation(
            t,
            "loadingProject",
            "Loading project..."
          )}
        </p>

      </div>

    );

  }


  // =======================================
  // Error
  // =======================================

  if (error) {

    return (

      <div className="project-details-page">

        <div className="page-header">

          <div>

            <h1>
              {getTranslation(
                t,
                "projectDetails",
                "Project Details"
              )}
            </h1>

            <p>
              {getTranslation(
                t,
                error,
                "Unable to load project."
              )}
            </p>

          </div>


          <button
            className="secondary-button"
            onClick={() =>
              navigate(
                "/projects"
              )
            }
          >
            ←{" "}
            {getTranslation(
              t,
              "backToProjects",
              "Back to Projects"
            )}
          </button>

        </div>

      </div>

    );

  }


  // =======================================
  // Calculated Values
  // =======================================

  const overallProgress =
    clampProgress(projectProgress?.progress);


  const totalWeight =
    Number(
      projectProgress?.total_weight ??
        0
    );


  const topLevelTaskCount =
    projectProgress?.children
      ?.length ?? 0;


  const wbsTasks =
    Array.isArray(
      wbs?.tasks
    )
      ? wbs.tasks
      : [];


  return (

    <div className="project-details-page">


      {/* ===================================
          Page Header
      =================================== */}

      <div className="page-header">

        <div>

          <span className="project-details-code">
            {project.code}
          </span>

          <h1>
            {project.name}
          </h1>

          <p>
            {getTranslation(
              t,
              "projectDetailsDescription",
              "Project Control Center"
            )}
          </p>

        </div>


        <div className="project-details-actions">

          <button
            className="secondary-button"
            onClick={() =>
              navigate(
                "/projects"
              )
            }
          >
            ←{" "}
            {getTranslation(
              t,
              "backToProjects",
              "Back to Projects"
            )}
          </button>


          <button
            className="primary-button"
            onClick={() =>
              navigate(
                "/projects",
                {
                  state: {
                    editProjectId:
                      project.id,
                  },
                }
              )
            }
          >
            {getTranslation(
              t,
              "edit",
              "Edit"
            )}
          </button>

        </div>

      </div>


      {/* ===================================
          Project Control Center
      =================================== */}

      <div className="project-details-card">


        {/* ===================================
            Control Center Navigation
        =================================== */}

        <nav
          className="project-control-tabs"
          aria-label={getTranslation(
            t,
            "projectControlCenter",
            "Project Control Center"
          )}
        >

          {controlTabs.map(
            (tab) => (

              <button
                key={tab.id}
                type="button"
                className={`project-control-tab ${
                  activeTab ===
                  tab.id
                    ? "active"
                    : ""
                }`}
                onClick={() =>
                  setActiveTab(
                    tab.id
                  )
                }
                aria-current={
                  activeTab ===
                  tab.id
                    ? "page"
                    : undefined
                }
              >
                {tab.label}
              </button>

            )
          )}

        </nav>


        <ProjectSummaryTabs
          activeTab={activeTab}
          project={project}
          overallProgress={overallProgress}
          progressStatus={projectProgress?.progress_status}
          totalWeight={totalWeight}
          topLevelTaskCount={topLevelTaskCount}
          t={t}
        />

        {(activeTab === "resources" || activeTab === "costs") && (
          <ResourceCostSection key={id} projectId={id} mode={activeTab} t={t} />
        )}

        {activeTab === "schedule" && (
          <ScheduleSection
            t={t}
            tasks={wbsTasks}
            referenceDate={wbs?.schedule_reference_date ?? null}
            projectId={id}
            onChanged={refreshExecutionState}
            expandedTasks={expandedTasks}
            toggleTask={toggleTask}
          />
        )}

        {activeTab === "wbs" && (
          <WBSSection
            t={t}
            wbsTasks={wbsTasks}
            topLevelTaskCount={topLevelTaskCount}
            totalWeight={totalWeight}
            expandedTasks={expandedTasks}
            toggleTask={toggleTask}
            selectedTask={selectedTask}
            selectTask={selectTask}
            closeTaskDetails={closeTaskDetails}
            addChildTaskId={addChildTaskId}
            startAddChild={startAddChild}
            cancelAddChild={cancelAddChild}
            handleChildCreated={handleChildCreated}
            refreshExecutionState={refreshExecutionState}
          />
        )}

      </div>

    </div>

  );
}


export default ProjectDetails;

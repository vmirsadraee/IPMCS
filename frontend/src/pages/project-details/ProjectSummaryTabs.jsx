import { getTranslation } from "./utils";

export default function ProjectSummaryTabs({
  activeTab,
  project,
  overallProgress,
  totalWeight,
  topLevelTaskCount,
  t,
}) {
  const overallProgressLabel =
    getTranslation(
      t,
      "overallProgress",
      "Overall Progress"
    );
  const statusLabel =
    getTranslation(
      t,
      "status",
      "Status"
    );
  const topLevelTasksLabel =
    getTranslation(
      t,
      "topLevelTasks",
      "top-level task(s)"
    );
  const totalWeightLabel =
    getTranslation(
      t,
      "totalWeight",
      "Total weight"
    );

  return (
    <>
        {/* ===================================
            Overview
        =================================== */}

        {activeTab ===
          "overview" && (

          <div className="project-control-tab-content">

            <section className="project-details-section">

              <h3>
                {getTranslation(
                  t,
                  "projectInformation",
                  "Project Information"
                )}
              </h3>


              <div className="project-details-grid">

                <div className="project-detail-item">

                  <span>
                    {getTranslation(
                      t,
                      "id",
                      "ID"
                    )}
                  </span>

                  <strong>
                    {project.id}
                  </strong>

                </div>


                <div className="project-detail-item">

                  <span>
                    {getTranslation(
                      t,
                      "code",
                      "Code"
                    )}
                  </span>

                  <strong>
                    {project.code ||
                      "-"}
                  </strong>

                </div>

                <div className="project-detail-item">
                  <span>{t("projectStartDate")}</span>
                  <strong dir="ltr">{project.start_date || "—"}</strong>
                </div>


                <div className="project-detail-item">

                  <span>
                    {statusLabel}
                  </span>

                  <strong>
                    {getTranslation(
                      t,
                      project.status,
                      project.status
                    )}
                  </strong>

                </div>

              </div>

            </section>


            <section className="project-details-section">

              <h3>
                {getTranslation(
                  t,
                  "description",
                  "Description"
                )}
              </h3>


              <div className="project-description-box">

                {project.description ||
                  getTranslation(
                    t,
                    "noDescription",
                    "No description"
                  )}

              </div>

            </section>


            <section className="project-details-section">

              <div className="project-overview-card">

                <div className="project-overview-header">

                  <div>

                    <span className="project-section-eyebrow">
                      {overallProgressLabel}
                    </span>

                    <h3>
                      {getTranslation(
                        t,
                        "projectOverview",
                        "Project Overview"
                      )}
                    </h3>

                  </div>


                  <strong className="project-overview-progress-value">
                    {overallProgress.toFixed(
                      1
                    )}
                    %
                  </strong>

                </div>


                <div className="project-overview-progress-track">

                  <div
                    className="project-overview-progress-fill"
                    style={{
                      width:
                        `${overallProgress}%`,
                    }}
                  />

                </div>


                <div className="project-overview-metrics">

                  <div className="project-overview-metric">

                    <span>
                      {topLevelTasksLabel}
                    </span>

                    <strong>
                      {topLevelTaskCount}
                    </strong>

                  </div>


                  <div className="project-overview-metric">

                    <span>
                      {totalWeightLabel}
                    </span>

                    <strong>
                      {Number.isNaN(
                        totalWeight
                      )
                        ? "0.0"
                        : totalWeight.toFixed(
                            1
                          )}
                      %
                    </strong>

                  </div>


                  <div className="project-overview-metric">

                    <span>
                      {getTranslation(
                        t,
                        "projectStatus",
                        "Project Status"
                      )}
                    </span>

                    <strong>
                      {getTranslation(
                        t,
                        project.status,
                        project.status
                      )}
                    </strong>

                  </div>

                </div>

              </div>

            </section>

          </div>

        )}


        {/* ===================================
            Schedule
        =================================== */}

        {activeTab ===
          "schedule" && (

          <div className="project-control-placeholder">

            <span className="project-section-eyebrow">
              {getTranslation(
                t,
                "schedule",
                "Schedule"
              )}
            </span>

            <h3>
              {getTranslation(
                t,
                "scheduleComingSoon",
                "Schedule Control"
              )}
            </h3>

            <p>
              {getTranslation(
                t,
                "scheduleComingSoonDescription",
                "Schedule management will be connected to project tasks and dependencies."
              )}
            </p>

          </div>

        )}


        {/* ===================================
            Resources
        =================================== */}

        {activeTab ===
          "resources" && (

          <div className="project-control-placeholder">

            <span className="project-section-eyebrow">
              {getTranslation(
                t,
                "resources",
                "Resources"
              )}
            </span>

            <h3>
              {getTranslation(
                t,
                "resourcesComingSoon",
                "Resource Control"
              )}
            </h3>

            <p>
              {getTranslation(
                t,
                "resourcesComingSoonDescription",
                "Resource planning and allocation will be connected to project activities."
              )}
            </p>

          </div>

        )}


        {/* ===================================
            Costs
        =================================== */}

        {activeTab ===
          "costs" && (

          <div className="project-control-placeholder">

            <span className="project-section-eyebrow">
              {getTranslation(
                t,
                "costs",
                "Costs"
              )}
            </span>

            <h3>
              {getTranslation(
                t,
                "costsComingSoon",
                "Cost Control"
              )}
            </h3>

            <p>
              {getTranslation(
                t,
                "costsComingSoonDescription",
                "Cost planning, commitments and actual costs will be connected to the project cost structure."
              )}
            </p>

          </div>

        )}


        {/* ===================================
            Reports
        =================================== */}

        {activeTab ===
          "reports" && (

          <div className="project-control-placeholder">

            <span className="project-section-eyebrow">
              {getTranslation(
                t,
                "reports",
                "Reports"
              )}
            </span>

            <h3>
              {getTranslation(
                t,
                "reportsComingSoon",
                "Project Reports"
              )}
            </h3>

            <p>
              {getTranslation(
                t,
                "reportsComingSoonDescription",
                "Project performance reports and control summaries will be available here."
              )}
            </p>

          </div>

        )}

    </>
  );
}

import { useProjectPermissions } from "../../context/projectPermissions.js";
import { apiFetch } from "../../context/authContext.js";
import { useMemo, useState } from "react";
import { filterCellTree } from "./workspaceModel";
import TaskDetails from "./TaskDetails";
import { getTranslation, clampProgress, progressIssue } from "./utils";

// =========================================
// Add Child Task Form
// =========================================

function AddChildTaskForm({
  parentTask,
  onCancel,
  onCreated,
  t,
}) {
  const [formData, setFormData] = useState({
    code: "",
    name: "",
    weight: "",
  });

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleChange = (event) => {
    const {
      name,
      value,
    } = event.target;

    setFormData((previous) => ({
      ...previous,
      [name]: value,
    }));

    setError("");
  };


  const handleSubmit = async (event) => {
    event.preventDefault();

    if (!formData.code.trim()) {
      setError(
        getTranslation(
          t,
          "taskCodeRequired",
          "Task code is required."
        )
      );

      return;
    }

    if (!formData.name.trim()) {
      setError(
        getTranslation(
          t,
          "taskNameRequired",
          "Task name is required."
        )
      );

      return;
    }

    const numericWeight =
      parseFloat(formData.weight);

    if (
      Number.isNaN(numericWeight) ||
      numericWeight < 0 ||
      numericWeight > 100
    ) {
      setError(
        getTranslation(
          t,
          "taskWeightInvalid",
          "Weight must be between 0 and 100."
        )
      );

      return;
    }

    setSaving(true);
    setError("");

    try {
      const response = await apiFetch(
        "/api/tasks",
        {
          method: "POST",
          headers: {
            "Content-Type":
              "application/json",
          },
          body: JSON.stringify({
            project_id:
              parentTask.project_id,

            parent_task_id:
              parentTask.id,

            code:
              formData.code.trim(),

            name:
              formData.name.trim(),

            description:
              null,

            status:
              "not_started",

            priority:
              "medium",

            progress_type:
              "manual",

            include_in_progress:
              true,

            planned_start:
              null,

            planned_end:
              null,

            actual_start:
              null,

            actual_end:
              null,

            progress:
              0,

            weight:
              numericWeight,
          }),
        }
      );


      if (!response.ok) {
        let message =
          getTranslation(
            t,
            "createTaskFailed",
            "Unable to create the task."
          );

        try {
          const errorData =
            await response.json();

          if (errorData?.detail) {
            message =
              Array.isArray(
                errorData.detail
              )
                ? errorData.detail
                    .map(
                      (item) =>
                        item.msg ||
                        "Validation error"
                    )
                    .join(", ")
                : String(
                    errorData.detail
                  );
          }
        } catch {
          // Keep default message.
        }

        throw new Error(message);
      }


      const createdTask =
        await response.json();

      onCreated(createdTask);

    } catch (submitError) {

      console.error(
        submitError
      );

      setError(
        submitError.message ||
          getTranslation(
            t,
            "createTaskFailed",
            "Unable to create the task."
          )
      );

    } finally {

      setSaving(false);

    }
  };


  return (
    <div
      className="task-add-child-panel"
      onClick={(event) =>
        event.stopPropagation()
      }
    >

      <div className="task-add-child-header">

        <div>

          <span className="project-section-eyebrow">
            {getTranslation(
              t,
              "newSubtask",
              "New Subtask"
            )}
          </span>

          <strong>
            {getTranslation(
              t,
              "addChildTo",
              "Add child task to"
            )}{" "}
            {parentTask.code} —{" "}
            {parentTask.name}
          </strong>

        </div>

        <button
          type="button"
          className="task-details-close"
          onClick={onCancel}
          disabled={saving}
        >
          ×
        </button>

      </div>


      <form
        className="task-add-child-form"
        onSubmit={handleSubmit}
      >

        <div className="task-add-child-grid">

          <div className="form-group">

            <label>
              {getTranslation(
                t,
                "code",
                "Code"
              )}
            </label>

            <input
              type="text"
              name="code"
              value={formData.code}
              onChange={handleChange}
              placeholder="T-001-01"
              disabled={saving}
              autoFocus
            />

          </div>


          <div className="form-group">

            <label>
              {getTranslation(
                t,
                "task",
                "Task"
              )}
            </label>

            <input
              type="text"
              name="name"
              value={formData.name}
              onChange={handleChange}
              placeholder={getTranslation(
                t,
                "subtaskNamePlaceholder",
                "e.g. Foundation Excavation"
              )}
              disabled={saving}
            />

          </div>


          <div className="form-group">

            <label>
              {getTranslation(
                t,
                "weight",
                "Weight"
              )}
            </label>

            <div className="project-wizard-weight-input">

              <input
                type="number"
                name="weight"
                min="0"
                max="100"
                step="0.01"
                value={
                  formData.weight
                }
                onChange={handleChange}
                placeholder="0"
                disabled={saving}
              />

              <span>%</span>

            </div>

          </div>

        </div>


        {error && (

          <div
            className="project-wizard-error"
            role="alert"
          >
            {error}
          </div>

        )}


        <div className="task-add-child-actions">

          <button
            type="button"
            className="secondary-button"
            onClick={onCancel}
            disabled={saving}
          >
            {getTranslation(
              t,
              "cancel",
              "Cancel"
            )}
          </button>

          <button
            type="submit"
            className="primary-button"
            disabled={saving}
          >
            {saving
              ? getTranslation(
                  t,
                  "saving",
                  "Saving..."
                )
              : getTranslation(
                  t,
                  "addTask",
                  "Add Task"
                )}
          </button>

        </div>

      </form>

    </div>
  );
}


// =========================================
// WBS Task Row
// =========================================

function WBSTaskRow({
  task,
  visibleIds, matchIds,
  level = 0,
  expandedTasks,
  onToggle,
  selectedTaskId,
  onSelect,
  onCloseTask,
  addChildTaskId,
  onStartAddChild,
  onCancelAddChild,
  onChildCreated,
  onRefreshExecutionState,
  t,
}) {
  const {edit}=useProjectPermissions();
  const hasChildren =
    Array.isArray(task.children) &&
    task.children.length > 0;

  const children = (task.children ?? []).filter(child => !visibleIds || visibleIds.has(child.id));
  const isExpanded = visibleIds ? children.length > 0 : expandedTasks.has(task.id);
  const isContext = matchIds && !matchIds.has(task.id);

  const isSelected =
    selectedTaskId === task.id;

  const isAddingChild =
    addChildTaskId === task.id;

  const progress =
    clampProgress(task.progress);

  const weight =
    Number(task.weight);

  const statusLabel =
    getTranslation(
      t,
      task.status,
      task.status
    );


  return (
    <div className="wbs-task-node">

      {/* =================================
          Task Row
      ================================= */}

     <div
        className={`wbs-task-row wbs-level-${Math.min(
          level,
          4
        )} ${
          task.include_in_progress
            ? ""
            : "wbs-task-row-excluded"
        } ${
          isSelected
            ? "wbs-task-row-selected"
            : ""
        } ${isContext ? "wbs-filter-context" : ""}`}
        onClick={() =>
          onSelect(task)
        }
        id={`wbs-cell-${task.id}`}
      >

        {/* ---------------------------------
            Task
        --------------------------------- */}

        <div className="wbs-task-main">

          {children.length ? (

            <button
              type="button"
              className="wbs-expand-button"
              onClick={(event) => {

                event.stopPropagation();

                onToggle(task.id);

              }}
              disabled={Boolean(visibleIds)}
              aria-expanded={isExpanded}
              aria-label={
                isExpanded
                  ? getTranslation(
                      t,
                      "collapseTask",
                      "Collapse task"
                    )
                  : getTranslation(
                      t,
                      "expandTask",
                      "Expand task"
                    )
              }
            >

              <span
                className={`wbs-expand-icon ${
                  isExpanded
                    ? "expanded"
                    : ""
                }`}
              >
                ›
              </span>

            </button>

          ) : (

            <span className="wbs-expand-placeholder" />

          )}


          <div className="wbs-task-info">

            <div className="wbs-task-identity">

              <span className="wbs-task-code">
                {task.code || "-"}
              </span>


              {isContext && <span className="workspace-context-label">{t("workspaceFilterContext")}</span>}
              {hasChildren && (

                <span className="wbs-parent-indicator">

                  {getTranslation(
                    t,
                    "cellComposite",
                    "Composite cell"
                  )}

                </span>

              )}

            </div>


            <button type="button" className="wbs-task-name wbs-task-name-button" aria-expanded={isSelected}
              onClick={event=>{event.stopPropagation();onSelect(task);}}>{task.name || "-"}</button>


            {!task.include_in_progress && (

              <span className="wbs-excluded-label">

                {getTranslation(
                  t,
                  "excludedFromProgress",
                  "Excluded from progress"
                )}

              </span>

            )}

          </div>

        </div>


        {/* ---------------------------------
            Progress
        --------------------------------- */}

        <div className="wbs-task-progress">

          <div className="wbs-progress-header">

            <span className="wbs-progress-value">
              {progress == null ? "—" : `${progress.toFixed(1)}%`}
            </span>

          </div>


          {progress == null && (
            <small className="cell-progress-message">
              {progressIssue(t, task.progress_status, task.child_weight_total) || t("cellProgressUnavailable")}
            </small>
          )}

          <div className="wbs-progress-track">

            <div
              className="wbs-progress-fill"
              style={{
                width: `${progress ?? 0}%`,
              }}
            />

          </div>

        </div>


        {/* ---------------------------------
            Weight
        --------------------------------- */}

        <div className="wbs-task-weight">

          {Number.isNaN(weight)
            ? "0.0"
            : weight.toFixed(1)}

          %

        </div>


        {/* ---------------------------------
            Status
        --------------------------------- */}

        <div className="wbs-task-status">

          <span
            className={`status-badge status-${task.status}`}
          >
            {statusLabel}
          </span>

        </div>


        {/* ---------------------------------
            Add Child
        --------------------------------- */}

        {edit&&<div
          className="wbs-task-actions"
          onClick={(event) =>
            event.stopPropagation()
          }
        >

          <button
            type="button"
            className="wbs-add-child-button"
            onClick={() =>
              onStartAddChild(task.id)
            }
            title={getTranslation(
              t,
              "addSubtask",
              "Add Subtask"
            )}
            aria-label={getTranslation(
              t,
              "addSubtask",
              "Add Subtask"
            )}
          >
            +
          </button>

        </div>}

      </div>


      {/* =================================
          Add Child Form
      ================================= */}

      {edit && isAddingChild && (

        <div
          className="wbs-inline-child-form"
          style={{
            marginInlineStart:
              `${(level + 1) * 24}px`,
          }}
        >

          <AddChildTaskForm
            parentTask={task}
            onCancel={
              onCancelAddChild
            }
            onCreated={
              onChildCreated
            }
            t={t}
          />

        </div>

      )}


      {/* =================================
          Task Details
      ================================= */}

{isSelected && (
  <TaskDetails
    task={task}
    onClose={onCloseTask}
    t={t}
    onConstraintsChanged={onRefreshExecutionState}
  />
)}


      {/* =================================
          Children
         ================================= */}

      {hasChildren &&
        isExpanded && (

        <div className="wbs-task-children">

          {children.map(
            (child) => (

              <WBSTaskRow
                key={child.id}
                task={child}
                visibleIds={visibleIds} matchIds={matchIds}
                level={level + 1}
                expandedTasks={
                  expandedTasks
                }
                onToggle={
                  onToggle
                }
                selectedTaskId={
                  selectedTaskId
                }
                onSelect={
                  onSelect
                }
                onCloseTask={
                  onCloseTask
                }
                addChildTaskId={
                  addChildTaskId
                }
                onStartAddChild={
                  onStartAddChild
                }
                onCancelAddChild={
                  onCancelAddChild
                }
                onChildCreated={
                  onChildCreated
                }
                onRefreshExecutionState={
                  onRefreshExecutionState
                }
                t={t}
              />

            )
          )}

        </div>

      )}

    </div>
  );
}


export default function WBSSection({
  t,
  wbsTasks,
  topLevelTaskCount,
  totalWeight,
  expandedTasks,
  toggleTask,
  selectedTask,
  selectTask,
  closeTaskDetails,
  addChildTaskId,
  startAddChild,
  cancelAddChild,
  handleChildCreated,
  refreshExecutionState,
  cellIndex, expandAll, collapseAll,
}) {
  const [query,setQuery]=useState("");
  const [filter,setFilter]=useState("all");
  const filtered=useMemo(()=>filterCellTree(cellIndex,query,filter,[selectedTask?.id,addChildTaskId]),
    [cellIndex,query,filter,selectedTask?.id,addChildTaskId]);
  const roots=wbsTasks.filter(task=>!filtered.visibleIds||filtered.visibleIds.has(task.id));
  function resetFilter(){setQuery("");setFilter("all");}
  const wbsTitle =
    getTranslation(
      t,
      "wbs",
      "Work Breakdown Structure"
    );
  const weightLabel =
    getTranslation(
      t,
      "weight",
      "Weight"
    );
  const progressLabel =
    getTranslation(
      t,
      "progress",
      "Progress"
    );
  const statusLabel =
    getTranslation(
      t,
      "status",
      "Status"
    );
  const taskLabel =
    getTranslation(
      t,
      "task",
      "Task"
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
  const noTasksLabel =
    getTranslation(
      t,
      "noTasks",
      "No tasks defined for this project."
    );

  return (
    <div className="project-control-tab-content">

      <section className="project-details-section">

        <div className="wbs-card">


          <div className="wbs-header">

            <div>

              <span className="project-section-eyebrow">
                {taskLabel}
              </span>

              <h3>
                {wbsTitle}
              </h3>

            </div>


            <div className="wbs-summary">

              <span>
                {topLevelTaskCount}{" "}
                {topLevelTasksLabel}
              </span>

              <span>
                {totalWeightLabel}:{" "}
                {Number.isNaN(
                  totalWeight
                )
                  ? "0.0"
                  : totalWeight.toFixed(
                      1
                    )}
                %
              </span>

            </div>

          </div>


          <div className="workspace-wbs-tools">
            <label>{t("workspaceFindCell")}
              <input type="search" value={query} placeholder={t("workspaceFindCellHint")} onChange={event=>setQuery(event.target.value)}/>
            </label>
            <label>{t("workspaceCellFilter")}
              <select value={filter} onChange={event=>setFilter(event.target.value)}>
                {[["all","workspaceAllCells"],["execution","workspaceExecutionCells"],["in_progress","in_progress"],["not_started","not_started"],["completed","completed"],["on_hold","on_hold"],["review","workspaceNeedsReview"]].map(([value,label])=><option key={value} value={value}>{t(label)}</option>)}
              </select>
            </label>
            {filtered.active ? <button type="button" className="secondary-button" onClick={resetFilter}>{t("workspaceClearFilter")}</button> : <>
              <button type="button" className="secondary-button" onClick={expandAll}>{t("workspaceExpandAll")}</button>
              <button type="button" className="secondary-button" onClick={collapseAll}>{t("workspaceCollapseAll")}</button>
            </>}
          </div>
          <div className="workspace-wbs-result" role="status">
            <strong><bdi>{filtered.count} / {cellIndex.rows.length}</bdi> {t("workspaceFoundCells")}</strong>
            {filtered.active&&<span>{t("workspaceFilterNote")}</span>}
          </div>

          {/* ---------------------------------
              WBS Table Header
          --------------------------------- */}

          {roots.length >
            0 && (

            <div className="wbs-table-header">

              <div className="wbs-header-task">
                {taskLabel}
              </div>

              <div className="wbs-header-progress">
                {progressLabel}
              </div>

              <div className="wbs-header-weight">
                {weightLabel}
              </div>

              <div className="wbs-header-status">
                {statusLabel}
              </div>

              <div className="wbs-header-actions">
                {getTranslation(
                  t,
                  "actions",
                  "Actions"
                )}
              </div>

            </div>

          )}


          {/* ---------------------------------
              WBS Tree
          --------------------------------- */}

          {roots.length >
            0 ? (

            <div className="wbs-tree">

              {roots.map(
                (task) => (

                  <WBSTaskRow
                    key={
                      task.id
                    }
                    task={task}
                    visibleIds={filtered.visibleIds} matchIds={filtered.matchIds}
                    expandedTasks={
                      expandedTasks
                    }
                    onToggle={
                      toggleTask
                    }
                    selectedTaskId={
                      selectedTask?.id
                    }
                    onSelect={
                      selectTask
                    }
                    onCloseTask={
                      closeTaskDetails
                    }
                    addChildTaskId={
                      addChildTaskId
                    }
                    onStartAddChild={
                      id=>{resetFilter();startAddChild(id);}
                    }
                    onCancelAddChild={
                      cancelAddChild
                    }
                    onChildCreated={
                      handleChildCreated
                    }
                    onRefreshExecutionState={
                      refreshExecutionState
                    }

                    t={t}
                  />

                )
              )}

            </div>

          ) : (

            <div className="wbs-empty">

              {filtered.active?t("workspaceNoMatches"):noTasksLabel}

            </div>

          )}

        </div>

      </section>

    </div>
  );
}

import { useProjectPermissions } from "../../context/projectPermissions.js";
import { apiFetch } from "../../context/authContext.js";
import { useEffect, useState } from "react";
import TaskExecutionReports from "../TaskExecutionReports";
import { getTranslation, clampProgress, progressIssue, scheduleIssue } from "./utils";

const EXECUTION_CONSTRAINT_TYPES = [
  "materials",
  "equipment",
  "manpower",
  "permit",
  "documents",
  "access",
  "safety",
  "other",
];

function ExecutionConstraints({
  taskId,
  t,
  onConstraintsChanged,
}) {
  const {edit}=useProjectPermissions();
  const [constraints, setConstraints] = useState([]);
  const [constraintType, setConstraintType] = useState("other");
  const [description, setDescription] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const translate = (key, fallback) =>
    getTranslation(t, key, fallback);

  async function loadConstraints() {
    if (!taskId) {
      setConstraints([]);
      return;
    }

    setLoading(true);
    setError("");

    try {
      const response = await apiFetch(
        `/api/tasks/${taskId}/execution-constraints`
      );

      if (!response.ok) {
        throw new Error(
          `Failed to load constraints (${response.status})`
        );
      }

      const data = await response.json();
      setConstraints(Array.isArray(data) ? data : []);
    } catch (err) {
      console.error("Failed to load execution constraints:", err);
      setError(
        translate(
          "constraintsLoadError",
          "Could not load execution constraints."
        )
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;

    async function load() {
      if (!taskId) {
        setConstraints([]);
        return;
      }

      setLoading(true);
      setError("");

      try {
        const response = await apiFetch(
          `/api/tasks/${taskId}/execution-constraints`
        );

        if (!response.ok) {
          throw new Error(
            `Failed to load constraints (${response.status})`
          );
        }

        const data = await response.json();

        if (!cancelled) {
          setConstraints(Array.isArray(data) ? data : []);
        }
      } catch (err) {
        console.error("Failed to load execution constraints:", err);

        if (!cancelled) {
          setError(
            translate(
              "constraintsLoadError",
              "Could not load execution constraints."
            )
          );
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    load();

    return () => {
      cancelled = true;
    };
  }, [taskId]);

  async function handleAddConstraint(event) {
    event.preventDefault();

    const cleanDescription = description.trim();

    if (!cleanDescription || saving) {
      return;
    }

    setSaving(true);
    setError("");

    try {
      const response = await apiFetch(
        `/api/tasks/${taskId}/execution-constraints`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            constraint_type: constraintType,
            description: cleanDescription,
          }),
        }
      );

      if (!response.ok) {
        const details = await response.text();
        throw new Error(
          details || `Request failed (${response.status})`
        );
      }

      setDescription("");
      await loadConstraints();

      if (onConstraintsChanged) {
        await onConstraintsChanged();
      }
    } catch (err) {
      console.error("Failed to create execution constraint:", err);
      setError(
        translate(
          "constraintsSaveError",
          "Could not save the constraint. Please try again."
        )
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleStatus(constraint) {
    if (saving) {
      return;
    }

    const nextStatus =
      constraint.status === "resolved" ? "open" : "resolved";

    setSaving(true);
    setError("");

    try {
      const response = await apiFetch(
        `/api/execution-constraints/${constraint.id}`,
        {
          method: "PUT",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            status: nextStatus,
          }),
        }
      );

      if (!response.ok) {
        const details = await response.text();
        throw new Error(
          details || `Request failed (${response.status})`
        );
      }

      await loadConstraints();

      if (onConstraintsChanged) {
        await onConstraintsChanged();
      }
    } catch (err) {
      console.error("Failed to update execution constraint:", err);
      setError(
        translate(
          "constraintsUpdateError",
          "Could not update the constraint. Please try again."
        )
      );
    } finally {
      setSaving(false);
    }
  }

  const openCount = constraints.filter(
    (constraint) => constraint.status === "open"
  ).length;

  return (
    <section className="task-details-section execution-constraints">
      <div className="execution-constraints-heading">
        <h5>
          {translate("executionConstraints", "Execution Constraints")}
        </h5>

        <span className="execution-constraints-count">
          {openCount}{" "}
          {translate("openConstraints", "open")}
        </span>
      </div>

      {edit&&<form
        className="execution-constraint-form"
        onSubmit={handleAddConstraint}
      >
        <label>
          {translate("constraintType", "Constraint type")}

          <select
            value={constraintType}
            onChange={(event) => setConstraintType(event.target.value)}
            disabled={saving}
          >
            {EXECUTION_CONSTRAINT_TYPES.map((type) => (
              <option key={type} value={type}>
                {translate(
                  `constraintType_${type}`,
                  type.charAt(0).toUpperCase() + type.slice(1)
                )}
              </option>
            ))}
          </select>
        </label>

        <label>
          {translate("constraintDescription", "Description")}

          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder={translate(
              "constraintDescriptionPlaceholder",
              "Describe what is preventing or restricting execution..."
            )}
            rows={3}
            maxLength={5000}
            required
            disabled={saving}
          />
        </label>

        <button
          type="submit"
          disabled={saving || !description.trim()}
        >
          {saving
            ? translate("saving", "Saving...")
            : translate("addConstraint", "Add constraint")}
        </button>
      </form>}

      {error && (
        <p className="execution-constraint-error" role="alert">
          {error}
        </p>
      )}

      {loading ? (
        <p>{translate("loadingConstraints", "Loading constraints...")}</p>
      ) : constraints.length === 0 ? (
        <p className="execution-constraints-empty">
          {translate(
            "noExecutionConstraints",
            "No execution constraints recorded."
          )}
        </p>
      ) : (
        <div className="execution-constraint-list">
          {constraints.map((constraint) => {
            const isResolved = constraint.status === "resolved";

            return (
              <article
                key={constraint.id}
                className={`execution-constraint-item ${
                  isResolved ? "is-resolved" : "is-open"
                }`}
              >
                <div className="execution-constraint-item-header">
                  <strong>
                    {translate(
                      `constraintType_${constraint.constraint_type}`,
                      constraint.constraint_type
                    )}
                  </strong>

                  <span
                    className={`execution-constraint-status ${
                      isResolved ? "resolved" : "open"
                    }`}
                  >
                    {isResolved
                      ? translate("resolved", "Resolved")
                      : translate("open", "Open")}
                  </span>
                </div>

                <p className="execution-constraint-description">
                  {constraint.description}
                </p>

                {edit&&<button
                  type="button"
                  className="execution-constraint-toggle"
                  onClick={() => handleToggleStatus(constraint)}
                  disabled={saving}
                >
                  {isResolved
                    ? translate("reopenConstraint", "Reopen")
                    : translate("resolveConstraint", "Mark resolved")}
                </button>}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}


// =========================================
// Task Details
// =========================================

export default function TaskDetails({
  task,
  onClose,
  t,
  onConstraintsChanged,
}) {
  const {edit}=useProjectPermissions();
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const [form, setForm] = useState({});

 useEffect(() => {
  if (!task || editing) return;

  setForm({
    code: task.code ?? "",
    name: task.name ?? "",
    description: task.description ?? "",
    notes: task.notes ?? "",
    status: task.status ?? "not_started",
    priority: task.priority ?? "medium",
    progress_type: task.progress_type ?? "manual",
    include_in_progress: task.include_in_progress !== false,
    duration: task.duration ?? "",
    planned_start: task.planned_start ?? "",
    planned_finish: task.planned_finish ?? task.planned_end ?? "",
    actual_start: task.actual_start ?? "",
    actual_finish: task.actual_finish ?? task.actual_end ?? "",
    progress: task.progress == null ? "" : Number(task.progress),
    weight: Number(task.weight ?? 0),
  });

  setError("");
}, [task, editing]);

  if (!task) return null;

  const progress = clampProgress(task.progress);
  const composite = task.cell_type === "composite" || Boolean(task.children?.length);
  const weight = Number(task.weight);
  const planIssue = scheduleIssue(t, task, "planned");
  const actualIssue = scheduleIssue(t, task, "actual");

  const updateField = (event) => {
    const { name, value, type, checked } = event.target;

    setForm((previous) => ({
      ...previous,
      [name]: type === "checkbox" ? checked : value,
    }));
  };

  const cancelEditing = () => {
    setForm({
      code: task.code ?? "",
      name: task.name ?? "",
      description: task.description ?? "",
      notes: task.notes ?? "",
      status: task.status ?? "not_started",
      priority: task.priority ?? "medium",
      progress_type: task.progress_type ?? "manual",
      include_in_progress: task.include_in_progress !== false,
      duration: task.duration ?? "",
      planned_start: task.planned_start ?? "",
      planned_finish: task.planned_finish ?? task.planned_end ?? "",
      actual_start: task.actual_start ?? "",
      actual_finish: task.actual_finish ?? task.actual_end ?? "",
      progress: task.progress == null ? "" : Number(task.progress),
      weight: Number(task.weight ?? 0),
    });

    setEditing(false);
    setError("");
  };

  const handleSave = async (event) => {
    event.preventDefault();
    if (saving) return;

    setSaving(true);
    setError("");

    try {
      const numericWeight = Number(form.weight);
      const numericProgress = Number(form.progress);
      const duration =
            form.duration === "" || form.duration == null
              ? null
              : Number(form.duration);

          if (
            !composite && duration !== null &&
            (!Number.isInteger(duration) || duration < 1)
          ) {
            throw new Error(
              "Duration must be a positive whole number of working days."
            );
          }

      if (!form.code.trim() || !form.name.trim()) {
        throw new Error("Task code and name are required.");
      }

      if (
        !Number.isFinite(numericWeight) ||
        numericWeight < 0 ||
        numericWeight > 100
      ) {
        throw new Error("Weight must be between 0 and 100.");
      }

      if (
        !composite && form.progress_type === "manual" &&
        (form.progress === "" || !Number.isInteger(numericProgress) ||
          numericProgress < 0 ||
          numericProgress > 100)
      ) {
        throw new Error("Progress must be between 0 and 100.");
      }

      const payload = {
        code: form.code.trim(),
        name: form.name.trim(),
        description: form.description || null,
        notes: form.notes || null,
        status: form.status,
        priority: form.priority,
        ...(!composite ? { progress_type: form.progress_type } : {}),
        include_in_progress: form.include_in_progress,
        weight: numericWeight,
      };

      // Preserve untouched leaf dates (including malformed legacy values).
      // Composite values are derived and must never be written back.
      if (!composite) {
        if (duration !== (task.duration ?? null)) payload.duration = duration;
        for (const name of ["planned_start", "planned_finish", "actual_start", "actual_finish"]) {
          const value = form[name] || null;
          if (value !== (task[name] || null)) payload[name] = value;
        }
      }

      // Only manual progress is directly editable here.
      if (!composite && form.progress_type === "manual") {
        payload.progress = numericProgress;
      }

      const response = await apiFetch(
        `/api/tasks/${task.id}`,
        {
          method: "PUT",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify(payload),
        }
      );

      if (!response.ok) {
        const details = await response.text();
        throw new Error(
          details || `Unable to update task (${response.status}).`
        );
      }

      // Refresh WBS and project progress through the existing callback.
      if (onConstraintsChanged) {
        await onConstraintsChanged();
      }

      setEditing(false);
    } catch (saveError) {
      setError(
        saveError.message || "Unable to save task details."
      );
    } finally {
      setSaving(false);
    }
  };

  const field = (label,name,type = "text",options = null, disabled = false) => (
    <label className="task-edit-field" key={name}>
      <span>{label}</span>

      {options ? (
        <select
          name={name}
          value={form[name] ?? ""}
          onChange={updateField}
          disabled={saving || disabled}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      ) : type === "textarea" ? (
        <textarea
          name={name}
          value={form[name] ?? ""}
          onChange={updateField}
          disabled={saving || disabled}
          rows={3}
        />
      ) : (
        <input
          name={name}
          type={type}
          value={form[name] ?? ""}
          onChange={updateField}
          disabled={saving || disabled}
          min={type === "number" ? (name === "duration" ? 1 : 0) : undefined}
          max={type === "number" && name !== "duration" ? 100 : undefined}
          step={type === "number" ? (name === "duration" ? "1" : "0.1") : undefined}
        />
      )}
    </label>
  );

  return (
    <div className="task-details-panel">
      <div className="task-details-header">
        <div>
          <span className="project-section-eyebrow">
            {getTranslation(t, "taskDetails", "Task Details")}
          </span>

          <h4 className="task-details-title">
            {task.name || "-"}
          </h4>
        </div>

        <button
          type="button"
          className="task-details-close"
          onClick={(event) => {
            event.stopPropagation();
            onClose();
          }}
          aria-label={getTranslation(t, "close", "Close")}
          title={getTranslation(t, "close", "Close")}
        >
          ×
        </button>
      </div>

      <div className="task-details-identity">
        <span className="wbs-task-code">{task.code || "-"}</span>

        {task.include_in_progress === false && (
          <span className="wbs-excluded-label">
            {getTranslation(
              t,
              "excludedFromProgress",
              "Excluded from progress"
            )}
          </span>
        )}
      </div>

      {!editing || !edit ? (
        <>
          <div className="task-details-grid">
            <div className="task-detail-item">
              <span>{getTranslation(t, "status", "Status")}</span>
              <strong>
                <span className={`status-badge status-${task.status}`}>
                  {getTranslation(t, task.status, task.status)}
                </span>
              </strong>
            </div>

            <div className="task-detail-item">
              <span>{getTranslation(t, "priority", "Priority")}</span>
              <strong>
                {getTranslation(t, task.priority, task.priority || "-")}
              </strong>
            </div>

            <div className="task-detail-item">
              <span>{getTranslation(t, "progress", "Progress")}</span>
              <strong>{progress == null ? "—" : `${progress.toFixed(1)}%`}</strong>
            </div>

            <div className="task-detail-item">
              <span>{getTranslation(t, "weight", "Weight")}</span>
              <strong>
                {Number.isNaN(weight) ? "0.0" : weight.toFixed(1)}%
              </strong>
            </div>
          </div>

          <div className="task-details-progress">
            <p className="cell-type-caption">
              {composite ? t("cellComposite") : t("cellLeaf")}
              {composite && <> · {t("cellDerivedProgress")}</>}
            </p>
            {progress == null && (
              <p className="cell-progress-message">
                {progressIssue(t, task.progress_status, task.child_weight_total) || t("cellProgressUnavailable")}
              </p>
            )}
            {composite && Number(task.stored_progress) !== 0 && (
              <p className="cell-progress-message">
                {t("cellLegacyProgress")}: {task.stored_progress}%
              </p>
            )}
            <div className="task-details-progress-header">
              <span>{getTranslation(t, "progress", "Progress")}</span>
              <strong>{progress == null ? "—" : `${progress.toFixed(1)}%`}</strong>
            </div>

            <div className="project-overview-progress-track">
              <div
                className="project-overview-progress-fill"
                style={{ width: `${progress ?? 0}%` }}
              />
            </div>
          </div>

          <div className="task-details-section">
            <h5>{getTranslation(t, "schedule", "Schedule")}</h5>

            <div className="task-details-grid">
              {[
                ["durationWorkingDays", "Duration (working days)", task.duration],
                ["plannedStart", "Planned Start", task.planned_start],
                [
                  "plannedFinish",
                  "Planned Finish",
                  task.planned_finish || task.planned_end,
                ],
                ["actualStart", "Actual Start", task.actual_start],
                [
                  "actualFinish",
                  "Actual Finish",
                  task.actual_finish || task.actual_end,
                ],
              ].map(([key, fallback, value]) => (
                <div className="task-detail-item" key={key}>
                  <span>{getTranslation(t, key, fallback)}</span>
                  <strong>{value ?? "—"}</strong>
                </div>
              ))}
            </div>
          </div>

          {(composite || planIssue || actualIssue) && (
            <div className="task-details-section">
              {composite && <p className="cell-type-caption">{t("scheduleDerived")}</p>}
              {planIssue && <p className="cell-progress-message">{planIssue}</p>}
              {actualIssue && <p className="cell-progress-message">{actualIssue}</p>}
            </div>
          )}

          {task.stored_schedule && (
            <details className="task-details-section stored-cell-schedule">
              <summary>{t("scheduleStoredValues")}</summary>
              <p>{t("scheduleStoredNote")}</p>
              <div className="task-details-grid">
                {[
                  ["scheduleDuration", "duration"],
                  ["schedulePlannedStart", "planned_start"],
                  ["schedulePlannedFinish", "planned_finish"],
                  ["scheduleStartDay", "planned_start_day"],
                  ["scheduleFinishDay", "planned_finish_day"],
                  ["scheduleActualStart", "actual_start"],
                  ["scheduleActualFinish", "actual_finish"],
                ].filter(([, key]) => task.stored_schedule[key] != null).map(([label, key]) => (
                  <div className="task-detail-item" key={key}>
                    <span>{t(label)}</span>
                    <strong><bdi>{task.stored_schedule[key]}</bdi></strong>
                  </div>
                ))}
              </div>
            </details>
          )}

          <div className="task-details-section">
            <h5>{getTranslation(t, "description", "Description")}</h5>
            <div className="task-details-description">
              {task.description ||
                getTranslation(t, "noDescription", "No description available.")}
            </div>
          </div>

          <div className="task-details-section">
            <h5>{getTranslation(t, "notes", "Notes")}</h5>
            <div className="task-details-description">
              {task.notes ||
                getTranslation(t, "noNotes", "No notes available.")}
            </div>
          </div>

          {edit&&<button
            type="button"
            className="project-primary-button"
            onClick={() => {
              setError("");
              setEditing(true);
            }}
          >
            {getTranslation(t, "editTask", "Edit Task")}
          </button>}
        </>
      ) : (
        <form onSubmit={handleSave} className="task-details-section">
          <h5>{getTranslation(t, "editTask", "Edit Task")}</h5>

          <div className="task-details-grid">
            {field(t("taskCode"), "code")}
            {field(t("taskName"), "name")}
            {field(t("taskWeightPercent"), "weight", "number")}
            {field(t("taskProgressPercent"),"progress","number",null,
                   composite || form.progress_type !== "manual")}
            {field(
                  getTranslation(t, "durationWorkingDays", "Duration (working days)"),
                  "duration","number",null,composite )}
            {field(t("plannedStart"), "planned_start", "date", null, composite)}
            {field(t("plannedFinish"),"planned_finish","date",null,
                   composite || (Boolean(form.planned_start) && Number.isInteger(Number(form.duration))
                   && Number(form.duration) > 0) )}
            {field(t("actualStart"), "actual_start", "date", null, composite)}
            {field(t("actualFinish"), "actual_finish", "date", null, composite)}

            {field(t("status"), "status", "text", [
              { value: "not_started", label: t("not_started") },
              { value: "in_progress", label: t("in_progress") },
              { value: "completed", label: t("completed") },
              { value: "on_hold", label: t("on_hold") },
            ])}

            {field(t("priority"), "priority", "text", [
              { value: "low", label: t("low") },
              { value: "medium", label: t("medium") },
              { value: "high", label: t("high") },
            ])}

            {field(t("taskProgressType"), "progress_type", "text",
              composite
                ? [{ value: "weighted", label: t("cellDerivedProgress") }]
                : [
                    { value: "manual", label: t("cellManual") },
                    { value: "quantity", label: t("cellQuantity") },
                    ...(task.progress_type === "weighted"
                      ? [{ value: "weighted", label: t("cellAwaitingChildren") }]
                      : []),
                  ],
              composite
            )}

            {field(t("description"), "description", "textarea")}
            {field(t("notes"), "notes", "textarea")}
          </div>

          <label className="task-edit-checkbox">
            <input
              type="checkbox"
              name="include_in_progress"
              checked={Boolean(form.include_in_progress)}
              onChange={updateField}
              disabled={saving}
            />
            {t("taskIncludeProgress")}
          </label>

          {composite && <p className="cell-type-caption">{t("scheduleDerived")}</p>}

          {(composite || form.progress_type !== "manual") && (
            <p>{composite ? t("cellDerivedProgress") : t("cellDirectDisabled")}</p>
          )}

          {error && (
            <p role="alert" className="task-edit-error">
              {error}
            </p>
          )}

          <div className="task-details-actions">
            <button type="submit" disabled={saving}>
              {saving ? t("saving") : t("taskSaveChanges")}
            </button>

            <button
              type="button"
              onClick={cancelEditing}
              disabled={saving}
            >
              {t("cancel")}
            </button>
          </div>
        </form>
      )}

      <ExecutionConstraints
        taskId={task.id}
        t={t}
        onConstraintsChanged={onConstraintsChanged}
      />

      {(task.progress_type === "quantity" || (composite && task.stored_progress_type === "quantity")) && (
        <div className="task-details-section">
          <TaskExecutionReports
            taskId={task.id}
            t={t}
            readOnly={composite}
            permissionReadOnly={!edit}
            onReportsChanged={onConstraintsChanged}
          />
        </div>
      )}
    </div>
  );
}

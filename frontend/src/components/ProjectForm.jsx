import { apiFetch } from "../context/authContext.js";

import { useEffect, useState } from "react";
import { useLanguage } from "../context/LanguageContext";

function ProjectForm({
  project,
  onProjectCreated,
  onProjectUpdated,
  onCancel,
}) {
  const { t } = useLanguage();

  const [formData, setFormData] = useState({
    code: "",
    name: "",
    description: "",
    start_date: "",
    status: "planning",
  });

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (project) {
      setFormData({
        code: project.code || "",
        name: project.name || "",
        description: project.description || "",
        start_date: project.start_date ?? "",
        status: project.status || "planning",
      });
    } else {
      setFormData({
        code: "",
        name: "",
        description: "",
        start_date: "",
        status: "planning",
      });
    }

    setError("");
  }, [project]);

  const handleChange = (event) => {
    const { name, value } = event.target;

    setFormData((previous) => ({
      ...previous,
      [name]: value,
    }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();

    setSaving(true);
    setError("");

    try {
      const url = project
        ? `/api/projects/${project.id}`
        : "/api/projects";

      const method = project ? "PUT" : "POST";

      const payload = {
        ...formData,
        start_date: formData.start_date || null,
        // New projects must always start in Planning.
        status: project ? formData.status : "planning",
      };

      const response = await apiFetch(url, {
        method,
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        throw new Error(
          project
            ? "Failed to update project"
            : "Failed to create project"
        );
      }

      const savedProject = await response.json();

      if (project) {
        onProjectUpdated(savedProject);
      } else {
        onProjectCreated(savedProject);
      }
    } catch (error) {
      console.error(error);

      setError(
        project
          ? "updateProjectError"
          : "createProjectError"
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="project-form-card">

      <div className="project-form-header">
        <div>
          <h2>
            {project
              ? t("editProject")
              : t("newProject")}
          </h2>

          <p>
            {project
              ? t("editProjectDescription")
              : t("newProjectDescription")}
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit}>

        <div className="form-grid">

          <div className="form-group">
            <label htmlFor="code">
              {t("code")}
            </label>

            <input
              id="code"
              name="code"
              type="text"
              value={formData.code}
              onChange={handleChange}
              placeholder="PRJ-002"
              required
            />
          </div>

          <div className="form-group">
            <label htmlFor="name">
              {t("projectName")}
            </label>

            <input
              id="name"
              name="name"
              type="text"
              value={formData.name}
              onChange={handleChange}
              placeholder={t("projectName")}
              required
            />
          </div>

          <div className="form-group form-group-full">
            <label htmlFor="description">
              {t("description")}
            </label>

            <textarea
              id="description"
              name="description"
              value={formData.description}
              onChange={handleChange}
              rows="4"
              placeholder={t("description")}
            />
          </div>

          <div className="form-group">
            <label htmlFor="start_date">
              {t("projectStartDate")}
            </label>
            <input
              id="start_date"
              name="start_date"
              type="date"
              dir="ltr"
              value={formData.start_date}
              onChange={handleChange}
              disabled={saving}
            />
            <small>{t("projectStartDateHint")}</small>
          </div>

          <div className="form-group">
            <label htmlFor="status">
              {t("status")}
            </label>

            {project ? (
              <select
                id="status"
                name="status"
                value={formData.status}
                onChange={handleChange}
              >
                <option value="planning">
                  {t("planning")}
                </option>

                <option value="active">
                  {t("active")}
                </option>

                <option value="on_hold">
                  {t("onHold")}
                </option>

                <option value="completed">
                  {t("completed")}
                </option>
              </select>
            ) : (
              <select
                id="status"
                name="status"
                value="planning"
                disabled
              >
                <option value="planning">
                  {t("planning")}
                </option>
              </select>
            )}
          </div>

        </div>

        {error && (
          <p className="form-error">
            {t(error)}
          </p>
        )}

        <div className="form-actions">

          <button
            type="button"
            className="secondary-button"
            onClick={onCancel}
            disabled={saving}
          >
            {t("cancel")}
          </button>

          <button
            type="submit"
            className="primary-button"
            disabled={saving}
          >
            {saving
              ? t("saving")
              : project
                ? t("updateProject")
                : t("saveProject")}
          </button>

        </div>

      </form>
    </div>
  );
}

export default ProjectForm;

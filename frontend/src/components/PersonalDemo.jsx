import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../context/authContext.js";
import { useLanguage } from "../context/LanguageContext";

const copy = {
  fa: {
    title: "پروژه نمونه مخزن",
    description: "یک نسخه مستقل و قابل ویرایش از پروژه نمونه به حساب شما اضافه می‌شود.",
    existing: "این نسخه متعلق به حساب شماست. تغییرات شما در نمونه حساب‌های دیگر اعمال نمی‌شود.",
    add: "افزودن پروژه نمونه",
    open: "باز کردن نمونه",
    remove: "حذف پروژه نمونه",
    confirm: "تمام اطلاعات و تغییرات انجام‌شده در پروژه نمونه شما حذف می‌شود. ادامه می‌دهید؟",
    error: "عملیات پروژه نمونه انجام نشد. دوباره تلاش کنید.",
    retry: "تلاش مجدد",
    deleted: "پروژه نمونه حذف شد.",
    created: "پروژه نمونه به حساب شما اضافه شد.",
    busy: "در حال انجام…",
  },
  en: {
    title: "Reservoir example",
    description: "Add an independent, editable copy of the example to your account.",
    existing: "This copy belongs to your account. Your changes do not affect other users' examples.",
    add: "Add example project",
    open: "Open example",
    remove: "Remove example project",
    confirm: "This permanently removes your example and all changes you made to it. Continue?",
    error: "The example operation could not be completed. Please try again.",
    retry: "Try again",
    deleted: "Example project removed.",
    created: "Example project added to your account.",
    busy: "Working…",
  },
};

async function readStatus(signal) {
  const response = await apiFetch("/api/demo-project", {signal, cache: "no-store"});
  if (response.status === 404) return {available: false, project: null};
  if (!response.ok) throw new Error("exampleStatus");
  return response.json();
}

export default function PersonalDemo({ onChange }) {
  const { language } = useLanguage();
  const t = copy[language] || copy.en;
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [notice, setNotice] = useState("");
  const [retry, setRetry] = useState(0);
  const inFlight = useRef(false);
  const generation = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    const current = ++generation.current;
    readStatus(controller.signal).then(result => {
      if (!controller.signal.aborted && generation.current === current && !inFlight.current) {
        setStatus(result); setError(false);
      }
    }).catch(() => {
      if (!controller.signal.aborted && generation.current === current && !inFlight.current) setError(true);
    });
    return () => controller.abort();
  }, [retry]);
  useEffect(() => {
    function refresh() { if (!inFlight.current) setRetry(n => n + 1); }
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, []);

  async function operate(remove) {
    if (inFlight.current) return;
    if (remove && (!status?.project?.instance_id || !window.confirm(t.confirm))) return;
    inFlight.current = true;
    generation.current++;
    setBusy(true); setError(false); setNotice("");
    try {
      const path = "/api/demo-project" + (remove ? "/" + encodeURIComponent(status.project.instance_id) : "");
      const response = await apiFetch(path, {method: remove ? "DELETE" : "POST", cache: "no-store"});
      if (!response.ok) throw new Error("exampleOperation");
      const body = await response.json();
      setStatus(previous => ({ ...previous, project: remove ? null : body }));
      setNotice(remove ? "deleted" : "created");
      onChange();
    } catch {
      setError(true);
      // Another tab may have just created or removed this account's example.
      // Refresh the actual server state without claiming the operation succeeded.
      try { setStatus(await readStatus()); } catch { /* keep last known state */ }
      onChange();
    } finally {
      setBusy(false);
      inFlight.current = false;
    }
  }

  if (!status && !error) return null;
  if (!status?.available && !status?.project && !notice && !error) return null;
  return <section className="workspace-panel" aria-labelledby="personal-demo-title">
    <div className="workspace-section-heading">
      <div>
        <h2 id="personal-demo-title">{t.title}</h2>
        {(status?.available || status?.project) && <p className="workspace-muted">{status?.project ? t.existing : t.description}</p>}
        {status?.project && <strong dir="auto">{status.project.name}</strong>}
      </div>
      <div className="project-details-actions">
        {status?.project ? <>
          <Link className="secondary-button" to={"/projects/" + status.project.id}>{t.open}</Link>
          <button type="button" className="delete-button" disabled={busy} onClick={() => operate(true)}>{busy ? t.busy : t.remove}</button>
        </> : status?.available && <button type="button" className="primary-button" disabled={busy} onClick={() => operate(false)}>{busy ? t.busy : t.add}</button>}
        {error && <button type="button" className="secondary-button" disabled={busy} onClick={() => setRetry(n => n + 1)}>{t.retry}</button>}
      </div>
    </div>
    {error && <p className="workspace-warning" role="alert">{t.error}</p>}
    {notice && <p role="status" className="workspace-note">{t[notice]}</p>}
  </section>;
}

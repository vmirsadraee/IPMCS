export function getTranslation(t, key, fallback) {
  const translated = t(key);

  return translated === key ? fallback : translated;
}


export function clampProgress(value) {
  if (value == null) return null;
  const number = Number(value);

  if (Number.isNaN(number)) {
    return null;
  }

  return Math.min(Math.max(number, 0), 100);
}


export function progressIssue(t, status, totalWeight) {
  switch (status) {
    case "weights_incomplete":
      return `${t("cellWeightsIncomplete")} (${totalWeight ?? 0}% / 100%)`;
    case "child_unavailable":
      return t("cellChildUnavailable");
    case "awaiting_children":
      return t("cellAwaitingChildren");
    case "invalid_hierarchy":
    case "unsupported_method":
      return t("cellProgressUnavailable");
    default:
      return "";
  }
}

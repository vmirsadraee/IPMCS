export function getTranslation(t, key, fallback) {
  const translated = t(key);

  return translated === key ? fallback : translated;
}


export function clampProgress(value) {
  const number = Number(value);

  if (Number.isNaN(number)) {
    return 0;
  }

  return Math.min(Math.max(number, 0), 100);
}

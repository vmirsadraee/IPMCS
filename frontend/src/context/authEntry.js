// A proof is accepted only from the intended fragment, never from a query
// string or persistent browser storage. Remove it before React mounts.
const GOOGLE_MESSAGES = Object.freeze({
  success: "authGoogleNoSession",
  failed: "authGoogleFailed",
  canceled: "authGoogleCanceled",
  unavailable: "authAccessUnavailable",
  expired: "authAccessUnavailable",
  "existing-account": "authGoogleExisting",
});

export function consumeAuthEntry(location, history) {
  const fragment = new URLSearchParams(location.hash.slice(1));
  if (location.pathname === "/register" || location.pathname === "/register/") {
    const token = fragment.get("token");
    const valid = [...fragment.keys()].length === 1 && /^[A-Za-z0-9_-]{43}$/.test(token || "");
    history.replaceState(history.state, "", "/");
    return valid ? { mode: "complete", token } : { mode: "register", message: "authProofInvalid" };
  }
  if (location.pathname === "/" && fragment.has("google")) {
    const status = fragment.get("google");
    history.replaceState(history.state, "", location.pathname + location.search);
    return { mode: "login", message:
      [...fragment.keys()].length === 1 && Object.hasOwn(GOOGLE_MESSAGES, status)
        ? GOOGLE_MESSAGES[status] : "authGoogleFailed" };
  }
  return null;
}

export function trustedGoogleAuthorizationUrl(value) {
  if (typeof value !== "string") throw new Error("invalidGoogleUrl");
  const url = new URL(value);
  if (url.origin !== "https://accounts.google.com" ||
      url.pathname !== "/o/oauth2/v2/auth" || url.username || url.password || url.hash) {
    throw new Error("invalidGoogleUrl");
  }
  return url.href;
}

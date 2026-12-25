import { createContext } from "react";

export const AuthContext = createContext(null);
export const SESSION_EXPIRED = "ipmcs-session-expired";

// All project requests use the same-origin API proxy and HttpOnly cookie.
export async function apiFetch(url, options) {
  const response = await fetch(url, options);
  if (response.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED));
  return response;
}

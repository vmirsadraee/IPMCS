import { createContext } from "react";

export const AuthContext = createContext(null);
export const SESSION_EXPIRED = "ipmcs-session-expired";
let expectedAccount = "";

export function setExpectedAccount(account) {
  expectedAccount = account?.username ?? "";
}


// All project requests use the same-origin API proxy and HttpOnly cookie.
export async function apiFetch(url, options) {
  // Tabs share cookies. An old tab must never submit a project edit
  // under a different account that has signed in in another tab.
  const headers = new Headers(options?.headers);
  headers.set("X-IPMCS-Account", expectedAccount);
  const response = await fetch(url, {...options, headers});
  if (response.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED));
  return response;
}

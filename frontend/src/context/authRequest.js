export async function auth(path, options) {
  const response = await fetch("/api/auth/" + path, {
    cache: "no-store", credentials: "same-origin", redirect: "error",
    referrerPolicy: "no-referrer", ...options,
  });
  if (!response.ok) {
    const error = new Error("authRequestFailed");
    error.status = response.status;
    throw error;
  }
  return response.json();
}

export function authPost(path, data) {
  return auth(path, {
    method: "POST",
    ...(data === undefined ? {} : {
      headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
    }),
  });
}

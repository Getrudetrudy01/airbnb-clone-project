export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(status: number, data: unknown) {
    super(errorMessage(data, status));
    this.status = status;
    this.data = data;
  }
}

// --- Session -------------------------------------------------------------------
// The access token lives only in memory. The refresh token is in a cookie the server sets
// with HttpOnly, so no script on the page can read it; /api/auth/refresh/ swaps it for a new
// access token. A flag in localStorage, which holds no secret, remembers that someone is
// probably logged in, so visitors who never logged in don't trigger a refresh on each load.

const SESSION_KEY = "keyhouse.session";
const OLD_TOKENS_KEY = "keyhouse.tokens"; // Where earlier versions kept both tokens.

let accessToken: string | null = null;

// Storage can be unavailable (private mode, blocked site data), so every access is guarded.
function writeFlag(loggedIn: boolean) {
  try {
    if (loggedIn) localStorage.setItem(SESSION_KEY, "1");
    else localStorage.removeItem(SESSION_KEY);
    localStorage.removeItem(OLD_TOKENS_KEY);
  } catch {
    // Without storage, a reload asks the server anyway (see hasSession).
  }
}

/** Whether a session may exist to restore. Without storage, assume one might. */
export function hasSession(): boolean {
  try {
    return localStorage.getItem(SESSION_KEY) === "1";
  } catch {
    return true;
  }
}

export function setAccessToken(token: string | null) {
  accessToken = token;
  writeFlag(token !== null);
}

/** Call `onEnded` when another tab logs out. */
export function watchOtherTabs(onEnded: () => void) {
  const listener = (event: StorageEvent) => {
    if ((event.key === SESSION_KEY || event.key === null) && !hasSession()) {
      accessToken = null;
      onEnded();
    }
  };
  window.addEventListener("storage", listener);
  return () => window.removeEventListener("storage", listener);
}

let onSessionExpired: () => void = () => {};
export function handleSessionExpired(callback: () => void) {
  onSessionExpired = callback;
}

/** "ended": the server refused the refresh cookie. "unavailable": no answer; try again later. */
export type RefreshResult = "ok" | "ended" | "unavailable";

let refreshing: Promise<RefreshResult> | null = null;

/**
 * Each refresh token works once: the server replaces the cookie every time. So tabs take
 * turns, using the Web Locks API where the browser has it; otherwise two tabs refreshing at
 * the same moment could use the same token, and the slower one would be logged out.
 */
function oneTabAtATime<T>(task: () => Promise<T>): Promise<T> {
  const locks = typeof navigator === "undefined" ? undefined : navigator.locks;
  return locks ? locks.request("keyhouse-refresh", task) : task();
}

/** Swap the refresh cookie for a new access token. Calls made meanwhile share the result. */
export function refreshSession(): Promise<RefreshResult> {
  refreshing ??= oneTabAtATime(() =>
    fetch("/api/auth/refresh/", { method: "POST", headers: { Accept: "application/json" } }),
  )
    .then(async (response): Promise<RefreshResult> => {
      if (response.status === 401) {
        setAccessToken(null);
        return "ended";
      }
      if (!response.ok) return "unavailable";
      const data = (await response.json()) as { access: string };
      setAccessToken(data.access);
      return "ok";
    })
    .catch((): RefreshResult => "unavailable")
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

// --- Requests ----------------------------------------------------------------

type Body = Record<string, unknown> | FormData;

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: Body;
  params?: Record<string, string | number | undefined | null>;
}

function buildUrl(path: string, params?: RequestOptions["params"]) {
  const url = new URL(path, window.location.origin);
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, String(value));
  }
  return url.pathname + url.search;
}

export async function api<T>(path: string, options: RequestOptions = {}, retry = true): Promise<T> {
  const { method = "GET", body, params } = options;
  const headers: Record<string, string> = { Accept: "application/json" };
  const sentToken = accessToken;
  if (sentToken) headers.Authorization = `Bearer ${sentToken}`;

  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body; // The browser sets the multipart boundary.
  } else if (body) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path, params), { method, headers, body: payload });
  } catch {
    throw new ApiError(0, { detail: "Can't reach the server. Check your connection and try again." });
  }

  if (response.status === 401 && sentToken && retry) {
    // Another request may have refreshed the token while this one was out.
    const result = accessToken && accessToken !== sentToken ? "ok" : await refreshSession();
    if (result === "ok") return api<T>(path, options, false);
    if (result === "ended") onSessionExpired();
  }

  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data);
  return data as T;
}

// --- Error messages ------------------------------------------------------------

/** Turn a DRF error payload into one readable sentence. */
export function errorMessage(data: unknown, status = 0): string {
  if (data && typeof data === "object") {
    const record = data as Record<string, unknown>;
    if (typeof record.detail === "string") return record.detail;
    for (const value of Object.values(record)) {
      const first = Array.isArray(value) ? value[0] : value;
      if (typeof first === "string") return first;
      if (first && typeof first === "object") return errorMessage(first, status);
    }
  }
  if (status === 429) return "Too many attempts. Wait a minute, then try again.";
  if (status >= 500) return "The server ran into a problem. Try again in a moment.";
  return "Something went wrong. Try again.";
}

/** Field-level messages, for showing errors next to the matching input. */
export function fieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || !error.data || typeof error.data !== "object") return {};
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(error.data as Record<string, unknown>)) {
    const first = Array.isArray(value) ? value[0] : value;
    if (typeof first === "string") out[key] = first;
  }
  return out;
}

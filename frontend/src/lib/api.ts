/** Backend calls. Two staff sign-in modes (VITE_STAFF_AUTH, set at build time):
 * - "cloudflare" (phase 8): staff calls go to /api/staff/... on this same site. Cloudflare Access
 *   checks the visitor's email sign-in there, and a Pages Function forwards the call to the backend
 *   with Access's signed token. No password and no token in the browser.
 * - otherwise: staff calls go straight to the backend with the password token from session storage
 *   (architecture.md 3). */

export const API_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
export const CLOUDFLARE_STAFF = import.meta.env.VITE_STAFF_AUTH === "cloudflare";

const isStaffPath = (path: string) => path.startsWith("/staff");

/** Send the browser through Cloudflare Access's sign-in, at most once every 30 seconds
 * (if the backend still refuses after signing in, show the error instead of looping). */
function goToAccessSignIn(): boolean {
  const last = Number(sessionStorage.getItem("desk.access.redirect") || 0);
  if (Date.now() - last < 30_000) return false;
  sessionStorage.setItem("desk.access.redirect", String(Date.now()));
  window.location.assign(window.location.pathname.startsWith("/staff") ? window.location.pathname : "/staff");
  return true;
}

const TOKEN_KEY = "desk.staff.token";

export const session = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : `Request failed (${status})`);
    this.status = status;
    this.detail = detail;
  }
}

/** Listeners for an expired or missing staff session (AC-02). */
const expiredListeners = new Set<() => void>();
export const onSessionExpired = (fn: () => void) => {
  expiredListeners.add(fn);
  return () => {
    expiredListeners.delete(fn);
  };
};

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  const viaAccess = CLOUDFLARE_STAFF && isStaffPath(path);
  const token = session.get();
  if (token && !viaAccess) headers.Authorization = `Bearer ${token}`;
  let body = init.body;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  let res: Response;
  try {
    res = viaAccess
      ? await fetch(`/api${path}`, { ...init, headers, body, credentials: "same-origin", redirect: "manual" })
      : await fetch(`${API_URL}${path}`, { ...init, headers, body });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again."); // FE-06
  }
  if (viaAccess && (res.type === "opaqueredirect" || res.status === 401)) {
    // Not signed in to Cloudflare Access, or the sign-in expired: sign in again.
    if (goToAccessSignIn()) throw new ApiError(401, "Signing in…");
    throw new ApiError(401, "Sign-in didn't work. Please close the tab and try again.");
  }
  if (res.status === 401 && isStaffPath(path) && path !== "/staff/login") {
    session.clear();
    expiredListeners.forEach((fn) => fn());
  }
  if (!res.ok) {
    let detail: unknown = res.statusText;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

/** Is this browser already signed in to the staff area? Used only to label the chat page's
 * link ("Staff area" or "Staff sign-in"). With Cloudflare Access, a raw same-site request that
 * doesn't follow redirects: signed out, Access answers with a redirect to its login page, which
 * is simply read as "no" (going through api() would send the visitor to the login page). */
export async function isStaffSignedIn(): Promise<boolean> {
  if (!CLOUDFLARE_STAFF) return !!session.get();
  try {
    const res = await fetch("/api/staff/me", { credentials: "same-origin", redirect: "manual" });
    return res.ok;
  } catch {
    return false;
  }
}

/** A short, human message for an API error. */
export function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    const d = e.detail as { problems?: string[] } | string | undefined;
    if (d && typeof d === "object" && Array.isArray(d.problems)) return `Not saved: ${d.problems.join(", ")}.`;
    if (typeof d === "string") return d;
    return e.message;
  }
  return "Something went wrong. Please try again.";
}

// --- chat (server-sent events) ---------------------------------------------------------

export type Citation = { url: string; title: string };
export type Reply = {
  ok: boolean;
  reply_id: string | null;
  question_id: string | null;
  reply_type: string | null;
  text: string | null;
  citation: Citation | null;
  last_updated: string | null;
  notice: string | null;
  flagged: boolean;
  repeated: boolean;
  follow_ups: string[];
};
export type ChatEvent =
  | { type: "progress"; step: string }
  | ({ type: "reply" } & Reply)
  | { type: "error"; reason: string; message: string };

/** POST /chat and read the event stream. Throws ApiError(0) if the connection drops (FE-01). */
export async function askChat(
  body: { session_id: string; message: string; is_tap: boolean },
  onEvent: (e: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = session.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  let res: Response;
  try {
    res = await fetch(`${API_URL}/chat`, { method: "POST", headers, body: JSON.stringify(body), signal });
  } catch {
    throw new ApiError(0, "Connection lost");
  }
  if (!res.ok || !res.body) throw new ApiError(res.status, res.status === 401 ? "Sign in required" : "Server error");
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finished = false;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const chunk = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        const line = chunk.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        const event = JSON.parse(line.slice(5).trim()) as ChatEvent;
        if (event.type !== "progress") finished = true;
        onEvent(event);
      }
    }
  } catch {
    throw new ApiError(0, "Connection lost");
  }
  if (!finished) throw new ApiError(0, "Connection lost");
}

/** Backend calls. Staff calls carry the token from session storage (architecture.md 3: no
 * cookies, so sign-in works across the Cloudflare Pages and Railway domains). */

export const API_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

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
  const token = session.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body = init.body;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, headers, body });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again."); // FE-06
  }
  if (res.status === 401 && path.startsWith("/staff") && path !== "/staff/login") {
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

/**
 * Staff API pass-through (phase 8). Cloudflare Access guards /api/staff/* on this site: only
 * signed-in staff (email one-time PIN, listed emails only) get here, and Access adds its signed
 * token in the Cf-Access-Jwt-Assertion header. This forwards the call to the backend on Railway
 * with that token; the backend checks the token's signature itself, so a call that skips Access
 * is refused there too.
 *
 * Settings (Cloudflare Pages, Variables): BACKEND_URL = the backend's public address.
 */
const FORWARD = ["content-type", "accept", "cf-access-jwt-assertion"];

export async function onRequest({ request, env }) {
  const token = request.headers.get("cf-access-jwt-assertion");
  if (!token) return Response.json({ detail: "Sign in required" }, { status: 401 });
  if (!env.BACKEND_URL) return Response.json({ detail: "Staff API is not configured" }, { status: 503 });

  const url = new URL(request.url);
  const target = env.BACKEND_URL.replace(/\/$/, "") + url.pathname.replace(/^\/api/, "") + url.search;
  const headers = new Headers();
  for (const name of FORWARD) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const hasBody = !["GET", "HEAD"].includes(request.method);
  let upstream;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: "manual",
    });
  } catch {
    return Response.json({ detail: "Can't reach the backend. Please try again." }, { status: 502 });
  }
  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "content-type": upstream.headers.get("content-type") || "application/json",
      "cache-control": "no-store",
    },
  });
}

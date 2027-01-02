// Passes requests on to the Python search server, which lets nobody else in.
// A rewrite in next.config.ts would be shorter, but it can't add the key or limit what gets through.

const ALLOWED: Record<string, string[]> = {
  GET: ["health", "stats", "doc"],
  POST: ["search", "review", "answer", "feedback"],
};
const PASSED_BACK = ["content-type", "cache-control", "retry-after"];

export async function forward(
  request: Request,
  path: string[],
  env: Record<string, string | undefined> = process.env,
): Promise<Response> {
  if (!ALLOWED[request.method]?.includes(path[0] ?? "")) return status(404);
  const server = env.PREFLIGHT_API ?? "http://127.0.0.1:8000";
  const headers: Record<string, string> = {
    "content-type": "application/json",
    // Vercel sets x-real-ip itself. The server counts searches by it and never saves it.
    "x-preflight-client": request.headers.get("x-real-ip") ?? "unknown",
  };
  if (env.PREFLIGHT_KEY_ID && env.PREFLIGHT_KEY_SECRET) {
    headers["modal-key"] = env.PREFLIGHT_KEY_ID;
    headers["modal-secret"] = env.PREFLIGHT_KEY_SECRET;
  }
  let reply: Response;
  try {
    reply = await fetch(`${server}/${path.map(encodeURIComponent).join("/")}`, {
      method: request.method,
      headers,
      body: request.method === "POST" ? await request.text() : undefined,
      signal: request.signal,
      cache: "no-store",
    });
  } catch {
    return status(502);
  }
  const kept = PASSED_BACK.flatMap((name) => {
    const value = reply.headers.get(name);
    return value ? [[name, value] as [string, string]] : [];
  });
  // The body is passed on as it arrives, so a written answer still shows before its check.
  return new Response(reply.body, { status: reply.status, headers: kept });
}

function status(code: number): Response {
  return Response.json({ detail: "Not available." }, { status: code });
}

// Passes requests on to the Python search server, which lets nobody else in.
// A rewrite in next.config.ts would be shorter, but it can't add the key or limit what gets through.

const ALLOWED: Record<string, string[]> = {
  GET: ["health", "stats"],
  POST: ["search", "review", "answer", "feedback"],
};
// Ten review items of 500 characters fit several times over, however they are written.
const MAX_BODY = 64_000;
const PASSED_BACK = ["content-type", "cache-control", "retry-after"];

export async function forward(
  request: Request,
  path: string[],
  env: Record<string, string | undefined> = process.env,
): Promise<Response> {
  // Every allowed path is one word, so nothing like ".." can lead anywhere else.
  if (path.length !== 1 || !ALLOWED[request.method]?.includes(path[0]!)) return status(404);
  const body = request.method === "POST" ? await readUpTo(request, MAX_BODY) : undefined;
  if (body === null) return status(413);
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
    reply = await fetch(`${server}/${path[0]}`, {
      method: request.method,
      headers,
      body,
      signal: request.signal,
      cache: "no-store",
      // Following one to another host would hand it the key.
      redirect: "error",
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

/** The body as text, or null if it is too long. Stops reading there, whatever its header says. */
async function readUpTo(request: Request, limit: number): Promise<string | null> {
  const reader = request.body?.getReader();
  const decoder = new TextDecoder();
  let text = "";
  for (let size = 0; reader; ) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > limit) {
      await reader.cancel();
      return null;
    }
    text += decoder.decode(value, { stream: true });
  }
  return text + decoder.decode();
}

function status(code: number): Response {
  return Response.json({ detail: "Not available." }, { status: code });
}

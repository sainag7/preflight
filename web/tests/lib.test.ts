import assert from "node:assert/strict";
import { test } from "node:test";

import { MAX_QUERY, explain, parseItems } from "../lib/api.ts";
import { readEvents } from "../lib/events.ts";
import { EXAMPLES, savedExample } from "../lib/examples.ts";
import { forward } from "../lib/forward.ts";
import { highlight, stem } from "../lib/highlight.ts";
import { isCut, people, splitPlace, year } from "../lib/place.ts";
import { addressOf, onQuestion, parseQuestion } from "../lib/question.ts";

const hits = (text: string, query: string) =>
  highlight(text, query)
    .filter((p) => p.hit)
    .map((p) => p.text);

test("related word forms are marked", () => {
  assert.equal(stem("vibrating"), "vibrat");
  assert.deepEqual(hits("Vibration of the bolts was high.", "vibrating bolt"), [
    "Vibration",
    "bolts",
  ]);
});

test("plain words and short lookalikes are not marked", () => {
  assert.deepEqual(hits("What is the paddle for?", "what is the pad for"), []);
});

test("no text is lost or changed", () => {
  const text = "Motor (SRM) loads: 3.5 g at burnout.";
  assert.equal(
    highlight(text, "motor burnout 3.5")
      .map((p) => p.text)
      .join(""),
    text,
  );
});

test("symbols in a question are harmless", () => {
  assert.deepEqual(hits("C++ (a|b) loads", "loads? (a|b) [x"), ["loads"]);
  assert.deepEqual(highlight("text", "???"), [{ text: "text", hit: false }]);
});

test("review items lose their list markers but not their numbers", () => {
  assert.deepEqual(parseItems("1. Fin flutter\n\n - Bolt loads \n\u2022 GPS\n2024 motor mount\n10) O-rings"), [
    "Fin flutter",
    "Bolt loads",
    "GPS",
    "2024 motor mount",
    "O-rings",
  ]);
});

test("places put the clause first", () => {
  assert.deepEqual(splitPlace("clauses 4.1 to 4.3, PDF p. 17", "4 Loads"), {
    main: "4.1 to 4.3",
    detail: "PDF p. 17",
  });
  assert.deepEqual(splitPlace("PDF pp. 12 to 13", null), { main: "PDF pp. 12 to 13", detail: null });
  assert.deepEqual(splitPlace(null, "Abstract"), { main: "Abstract", detail: null });
});

test("bylines", () => {
  assert.equal(people(["A", "B", "C"]), "A and 2 others");
  assert.equal(people(["A", "B"]), "A and B");
  assert.equal(people(["Burkhardt, Wendel M.", "Li, A."]), "Wendel M. Burkhardt and A. Li");
  assert.equal(people(["Smith, J., Jr."]), "Smith, J., Jr.");
  assert.equal(people([]), null);
  assert.equal(year("2014-08-06"), "2014");
});

test("each failure says what to do", () => {
  assert.match(explain(503), /few seconds/);
  assert.match(explain(422), /500 characters/);
  assert.match(explain(502), /started/);
});

test("a passage that stops mid-sentence is marked", () => {
  assert.equal(isCut("volume between the"), true);
  assert.equal(isCut("It held."), false);
});

test("events are read whole, however the network cuts them", async () => {
  const bytes = new TextEncoder().encode('data: {"t":"5 \u00b0C"}\n\ndata: {"t":"b"}\n\n');
  for (const size of [1, 7, bytes.length]) {
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        for (let at = 0; at < bytes.length; at += size) {
          controller.enqueue(bytes.slice(at, at + size));
        }
        controller.close();
      },
    });
    const found: string[] = [];
    for await (const data of readEvents(body)) found.push(JSON.parse(data).t);
    assert.deepEqual(found, ["5 \u00b0C", "b"]);
  }
});

test("a question survives the trip through the address", () => {
  const question = "Why 50% & #2 bolts? caf\u00e9 + more";
  assert.equal(parseQuestion(addressOf(question)), question);
  assert.equal(parseQuestion("#q=%20bolts%20"), "bolts");
  assert.equal(parseQuestion(""), "");
  assert.equal(parseQuestion("#what-it-keeps"), "");
  assert.equal(parseQuestion(addressOf("x".repeat(600))).length, MAX_QUERY);
});

test("examples are answered without the server", async () => {
  for (const example of EXAMPLES) assert.ok((await savedExample(example))?.results.length);
  assert.equal(await savedExample("something else"), null);
});

const env = { PREFLIGHT_API: "https://s.example", PREFLIGHT_KEY_ID: "id", PREFLIGHT_KEY_SECRET: "k" };

test("the proxy adds the key and the real address, and hides the rest", async (t) => {
  const seen: [string, RequestInit][] = [];
  t.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    seen.push([url, init]);
    return new Response("{}", { status: 429, headers: { "retry-after": "9", "x-inside": "1" } });
  });
  const request = new Request("https://p.example/api/search", {
    method: "POST",
    body: '{"query":"bolts"}',
    headers: { "x-real-ip": "203.0.113.7", "x-preflight-client": "fake", cookie: "c" },
  });
  const reply = await forward(request, ["search"], env);
  assert.deepEqual([reply.status, reply.headers.get("retry-after")], [429, "9"]);
  assert.equal(reply.headers.get("x-inside"), null);
  const [url, init] = seen[0]!;
  assert.equal(url, "https://s.example/search");
  assert.equal(init.body, '{"query":"bolts"}');
  assert.deepEqual(init.headers, {
    "content-type": "application/json",
    "x-preflight-client": "203.0.113.7",
    "modal-key": "id",
    "modal-secret": "k",
  });
});

test("the proxy reaches nothing else on the server", async (t) => {
  const reached = t.mock.method(globalThis, "fetch", async () => new Response("{}"));
  const paths = [["docs"], ["openapi.json"], ["search"], [], ["__proto__"], ["doc", "x"]];
  for (const path of [...paths, ["health", "..", "docs"], ["..", "docs"], [".."]]) {
    assert.equal((await forward(new Request("https://p.example/api"), path, env)).status, 404);
  }
  assert.equal(reached.mock.callCount(), 0);
});

const post = (body: string, rest: RequestInit = {}) =>
  new Request("https://p.example/api/answer", { method: "POST", body, ...rest });

test("the proxy refuses what no form on the site can send", async (t) => {
  const reached = t.mock.method(globalThis, "fetch", async () => new Response("{}"));
  assert.equal((await forward(post("x".repeat(64_001)), ["search"], env)).status, 413);
  assert.equal(reached.mock.callCount(), 0);
  // The longest valid review, with every character written as an escape.
  const longest = JSON.stringify({ items: Array(10).fill("\u0001".repeat(500)) });
  assert.equal((await forward(post(longest), ["review"], env)).status, 200);
  assert.equal(reached.mock.callCount(), 1);
});

test("an address that Vercel didn't vouch for is not believed", async (t) => {
  const reached = t.mock.method(globalThis, "fetch", async () => new Response("{}"));
  await forward(post("{}", { headers: { "x-forwarded-for": "1.2.3.4" } }), ["search"], env);
  const init = (reached.mock.calls[0]!.arguments as unknown[])[1] as RequestInit;
  assert.equal((init.headers as Record<string, string>)["x-preflight-client"], "unknown");
  assert.equal(init.redirect, "error");
});

test("the proxy passes an answer on piece by piece, and stops when the reader leaves", { timeout: 5000 }, async (t) => {
  let more: ReadableStreamDefaultController<Uint8Array> | undefined;
  let given: AbortSignal | null | undefined;
  t.mock.method(globalThis, "fetch", async (_: string, init: RequestInit) => {
    given = init.signal;
    const body = new ReadableStream<Uint8Array>({ start: (c) => void (more = c) });
    return new Response(body, { headers: { "cache-control": "no-cache, no-transform" } });
  });
  const leave = new AbortController();
  const reply = await forward(post("{}", { signal: leave.signal }), ["answer"], env);
  assert.equal(reply.headers.get("cache-control"), "no-cache, no-transform");
  const reader = reply.body!.getReader();
  more!.enqueue(new TextEncoder().encode("first"));
  assert.equal(new TextDecoder().decode((await reader.read()).value), "first");
  assert.equal(given!.aborted, false);
  leave.abort();
  assert.equal(given!.aborted, true);
});

test("a new question in the address is noticed, and Back can return to it", (t) => {
  const page = Object.assign(new EventTarget(), {
    location: { href: "https://p.example/#q=bolts" },
    history: { state: null as unknown, replaceState: t.mock.fn() },
  });
  Object.assign(globalThis, { window: page });
  t.after(() => Reflect.deleteProperty(globalThis, "window"));
  const changed = t.mock.fn();
  const stop = onQuestion(changed);
  page.dispatchEvent(new Event("hashchange"));
  assert.equal(changed.mock.callCount(), 1);
  assert.deepEqual(page.history.replaceState.mock.calls[0]?.arguments, [null, "", page.location.href]);
  page.history.state = { __NA: true };
  page.dispatchEvent(new Event("hashchange"));
  assert.equal(page.history.replaceState.mock.callCount(), 1);
  stop();
  page.dispatchEvent(new Event("hashchange"));
  assert.equal(changed.mock.callCount(), 2);
});

test("a server that is down is a plain error", async (t) => {
  t.mock.method(globalThis, "fetch", async () => {
    throw new TypeError("refused");
  });
  const reply = await forward(new Request("https://p.example/api"), ["health"], env);
  assert.equal(reply.status, 502);
});

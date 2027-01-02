import { readEvents } from "./events.ts";
import type { AnswerResponse, Health, ReviewResponse, Saved, SearchResponse } from "./types.ts";

export const MAX_QUERY = 500;
export const MAX_ITEMS = 10;
export const MAX_COMMENT = 1000;

/** An error whose message is ready to show. */
export class SearchError extends Error {}

export function search(query: string, signal?: AbortSignal): Promise<SearchResponse> {
  return post("/api/search", { query, k: 10 }, signal);
}

export function review(items: string[], signal?: AbortSignal): Promise<ReviewResponse> {
  return post("/api/review", { items, k: 3 }, signal);
}

export async function sendFeedback(
  traceId: string,
  helpful: boolean,
  comment?: string,
): Promise<void> {
  try {
    await post<Saved>("/api/feedback", { trace_id: traceId, helpful, comment: comment ?? null });
  } catch {
    // The messages for a failed search would make no sense here.
    throw new SearchError("Your feedback wasn\u2019t saved. Try again in a minute.");
  }
}

/**
 * Whether this server can write answers. Any problem counts as no: searching still works.
 * Asking also wakes a sleeping server while someone is still typing.
 */
export async function canAnswer(signal?: AbortSignal): Promise<boolean> {
  try {
    const response = await fetch("/api/health", { signal });
    return response.ok && ((await response.json()) as Health).answers;
  } catch {
    return false;
  }
}

/** Calls `show` when the answer is written, and again when its sentences are checked. */
export async function answer(
  query: string,
  show: (update: AnswerResponse) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await send("/api/answer", { query }, signal);
  if (!response.body) throw new SearchError(explain(500));
  let last: AnswerResponse | null = null;
  for await (const data of readEvents(response.body)) {
    last = JSON.parse(data) as AnswerResponse;
    show(last);
  }
  // The connection dropped. Without this the page would say "checking" for ever.
  if (!last?.done) throw new SearchError("The answer was cut off. Try again.");
}

async function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return (await send(path, body, signal)).json();
}

async function send(path: string, body: unknown, signal?: AbortSignal): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new SearchError("Can't reach PreFlight. Check your connection and search again.");
  }
  if (response.ok) return response;
  throw new SearchError(explain(response.status));
}

export function explain(status: number): string {
  if (status === 503) return "Search is busy. Try again in a few seconds.";
  if (status === 429) {
    return "That's a lot of searches from your network. Wait a minute, then try again.";
  }
  if (status === 422) return `Keep each question between 1 and ${MAX_QUERY} characters.`;
  // The site answers 500 or 502 itself when the search server is not running.
  return "The search server isn't responding. If you run it yourself, check that it has started.";
}

/** One review item per line. Blank lines and list markers are dropped. */
export function parseItems(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.replace(/^\s*(?:[-*\u2022]|\d{1,2}[.)])\s+/, "").trim())
    .filter(Boolean);
}

import type { ReviewResponse, SearchResponse } from "./types.ts";

export const MAX_QUERY = 500;
export const MAX_ITEMS = 10;

/** An error whose message is ready to show. */
export class SearchError extends Error {}

export function search(query: string, signal?: AbortSignal): Promise<SearchResponse> {
  return post("/api/search", { query, k: 10 }, signal);
}

export function review(items: string[], signal?: AbortSignal): Promise<ReviewResponse> {
  return post("/api/review", { items, k: 3 }, signal);
}

async function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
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
  if (response.ok) return response.json();
  throw new SearchError(explain(response.status));
}

export function explain(status: number): string {
  if (status === 503) return "Search is busy. Try again in a few seconds.";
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

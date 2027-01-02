import type { SearchResponse } from "./types.ts";

// Picked because the collection covers them, so they are not evidence of how well search works.
export const EXAMPLES = [
  "How much stronger than the expected load should a bolted joint be?",
  "What causes O-ring seals to fail in cold weather?",
  "Why did the motor pressure swing up and down during the burn?",
];

/** Results saved by scripts/render_examples.py, so an example works while the server is asleep. */
export async function savedExample(query: string): Promise<SearchResponse | null> {
  if (!EXAMPLES.includes(query)) return null;
  const saved = (await import("../data/examples.json", { with: { type: "json" } })).default;
  return (saved as SearchResponse[]).find((response) => response.query === query) ?? null;
}

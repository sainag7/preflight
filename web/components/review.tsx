"use client";

import { type FormEvent, useState } from "react";

import { MAX_ITEMS, MAX_QUERY, SearchError, parseItems, review } from "@/lib/api";
import type { SearchResponse } from "@/lib/types";

import { Feedback } from "./feedback";
import { Notice } from "./notice";
import { Byline, Quote } from "./result";

const PLACEHOLDER = `Avionics bay sits against the motor bulkhead
Fins are bonded with epoxy, no through-bolts
Main parachute fires on a single altimeter`;

export function Review() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [found, setFound] = useState<SearchResponse[]>([]);
  const items = parseItems(text);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const problem = check(items);
    setMessage(problem);
    if (problem) return;
    setBusy(true);
    try {
      setFound((await review(items)).items);
    } catch (error) {
      setMessage(error instanceof SearchError ? error.message : "The search failed. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <form onSubmit={submit} className="mt-6">
        <label htmlFor="items" className="font-bold">
          Review items, one per line, up to {MAX_ITEMS}
        </label>
        <textarea
          id="items"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={PLACEHOLDER}
          rows={6}
          className="mt-2 block w-full rounded-sm border-2 border-ink bg-sheet px-4 py-3 leading-relaxed placeholder:text-graphite"
        />
        <Notice />
        <button
          type="submit"
          disabled={busy}
          className="mt-3 cursor-pointer rounded-sm bg-pen px-6 py-3 font-bold text-on-pen disabled:cursor-wait disabled:opacity-60"
        >
          Find sources
        </button>
        <p aria-live="polite" className="mt-3 min-h-6">
          {busy
            ? `Searching ${items.length === 1 ? "1 item" : `${items.length} items`}, a second or two for each…`
            : message}
        </p>
      </form>
      {found.map((item, i) => (
        <section key={i} className="mt-10 border-t-2 border-ink pt-4">
          <h2 className="text-xl font-bold text-balance">{item.query}</h2>
          {item.results.length === 0 && (
            <p className="mt-2">No passage shares a word with this item. Try naming the part.</p>
          )}
          <ol>
            {item.results.map((result) => (
              <li key={result.source.doc_id} className="mt-6">
                <h3 className="font-bold sm:pl-40">
                  <a href={result.source.url} className="underline-offset-4 hover:underline">
                    {result.source.title}
                  </a>
                </h3>
                <div className="sm:pl-40">
                  <Byline source={result.source} />
                </div>
                {result.passages.slice(0, 1).map((hit) => (
                  <Quote key={hit.passage_id} hit={hit} query={item.query} />
                ))}
              </li>
            ))}
          </ol>
          {item.trace_id && <Feedback key={item.trace_id} traceId={item.trace_id} />}
        </section>
      ))}
    </>
  );
}

function check(items: string[]): string | null {
  if (items.length === 0) return "Write at least one item.";
  if (items.length > MAX_ITEMS) {
    return `That is ${items.length} items. Remove ${items.length - MAX_ITEMS} and search again.`;
  }
  const long = items.findIndex((item) => item.length > MAX_QUERY);
  return long < 0 ? null : `Item ${long + 1} is over ${MAX_QUERY} characters. Shorten it.`;
}

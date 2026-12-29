"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { MAX_QUERY, SearchError, canAnswer, search } from "@/lib/api";
import type { SearchResponse } from "@/lib/types";

import { Answer } from "./answer";
import { Result } from "./result";

// Picked because the collection covers them, so they are not evidence of how well search works.
const EXAMPLES = [
  "How much stronger than the expected load should a bolted joint be?",
  "What causes O-ring seals to fail in cold weather?",
  "Why did the motor pressure swing up and down during the burn?",
];

type State =
  | { kind: "idle" }
  | { kind: "searching" }
  | { kind: "failed"; message: string }
  | { kind: "done"; response: SearchResponse };

export function Search({ query }: { query: string }) {
  const router = useRouter();
  const [draft, setDraft] = useState(query);
  const [state, setState] = useState<State>({ kind: query ? "searching" : "idle" });
  // Counts up to repeat a search whose text hasn't changed, after a failure.
  const [attempt, setAttempt] = useState(0);
  const [answers, setAnswers] = useState(false);

  useEffect(() => {
    const stop = new AbortController();
    void canAnswer(stop.signal).then((can) => !stop.signal.aborted && setAnswers(can));
    return () => stop.abort();
  }, [query]);

  // The address holds the question, so the back button and shared links work.
  useEffect(() => {
    setDraft(query);
    if (!query) {
      setState({ kind: "idle" });
      return;
    }
    const stop = new AbortController();
    setState({ kind: "searching" });
    search(query, stop.signal)
      .then((response) => setState({ kind: "done", response }))
      .catch((error: unknown) => {
        // A newer search replaced this one.
        if (stop.signal.aborted) return;
        const message = error instanceof SearchError ? error.message : "The search failed. Try again.";
        setState({ kind: "failed", message });
      });
    return () => stop.abort();
  }, [query, attempt]);

  function ask(text: string) {
    const next = text.trim();
    if (!next) return;
    if (next === query) setAttempt((n) => n + 1);
    else router.push(`/?q=${encodeURIComponent(next)}`);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    ask(draft);
  }

  const idle = state.kind === "idle";
  return (
    <>
      <h1
        className={
          idle
            ? "mt-10 max-w-[20ch] text-4xl leading-[1.15] font-bold text-balance sm:mt-16 sm:text-5xl"
            : "sr-only"
        }
      >
        Ask NASA&rsquo;s reports in your own words
      </h1>
      <form onSubmit={submit} role="search" className={idle ? "mt-8" : "mt-2"}>
        <label htmlFor="question" className={idle ? "block max-w-[60ch] pb-3" : "sr-only"}>
          Describe the problem the way you would to a teammate. You get passages from public NASA
          reports and standards, each with its page.
        </label>
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            id="question"
            type="search"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            maxLength={MAX_QUERY}
            autoComplete="off"
            className="min-w-0 flex-1 rounded-sm border-2 border-ink bg-sheet px-4 py-3 text-lg"
          />
          <button
            type="submit"
            className="cursor-pointer rounded-sm bg-pen px-7 py-3 text-lg font-bold text-on-pen"
          >
            Search
          </button>
        </div>
      </form>

      {idle && (
        <section className="mt-10">
          <h2 className="text-sm text-graphite">Try one of these</h2>
          <ul className="mt-2">
            {EXAMPLES.map((example) => (
              <li key={example}>
                <button
                  type="button"
                  onClick={() => ask(example)}
                  className="cursor-pointer py-1.5 text-left text-pen underline underline-offset-4"
                >
                  {example}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div aria-live="polite" className="mt-6">
        {state.kind === "searching" && <p>Reading the closest passages…</p>}
        {state.kind === "failed" && <p role="alert">{state.message}</p>}
        {state.kind === "done" && <Summary response={state.response} />}
      </div>
      {state.kind === "done" && answers && state.response.results.length > 0 && (
        <div className="mt-5 mb-8">
          <Answer key={state.response.query} query={state.response.query} />
        </div>
      )}
      {state.kind === "done" && (
        <ol className="mt-4">
          {state.response.results.map((result) => (
            <Result key={result.source.doc_id} result={result} query={state.response.query} />
          ))}
        </ol>
      )}
    </>
  );
}

function Summary({ response }: { response: SearchResponse }) {
  const n = response.results.length;
  if (n === 0) {
    return (
      <p>
        No passage shares a word with that question. Try different words, or name the part or the
        failure.
      </p>
    );
  }
  const seconds = (response.timings_ms.total ?? 0) / 1000;
  return (
    <p className="max-w-[68ch] text-sm text-graphite">
      The {n === 1 ? "closest document" : `${n} closest documents`}, found in {seconds.toFixed(1)}{" "}
      seconds. They may not answer your question, so read the page before you rely on one.
    </p>
  );
}

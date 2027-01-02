"use client";

import { type FormEvent, useEffect, useState } from "react";

import { MAX_QUERY, SearchError, canAnswer, search } from "@/lib/api";
import { EXAMPLES, savedExample } from "@/lib/examples";
import { addressOf, useQuestion } from "@/lib/question";
import type { SearchResponse } from "@/lib/types";

import { Answer } from "./answer";
import { Feedback } from "./feedback";
import { Notice } from "./notice";
import { Result } from "./result";

// After this long, the server is probably starting, or other people are searching.
const SLOW_MS = 6000;

// What this visit already found. Back and forward then show it at once, without a second search that
// would cost time and count twice. Gone after a reload.
const seen = new Map<string, SearchResponse>();

type State =
  | { kind: "idle" }
  | { kind: "searching"; slow: boolean }
  | { kind: "failed"; message: string }
  | { kind: "done"; response: SearchResponse; saved: boolean };

export function Search() {
  const query = useQuestion();
  const [draft, setDraft] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });
  // Counts up to repeat a search whose text hasn't changed, after a failure.
  const [attempt, setAttempt] = useState(0);
  const [answers, setAnswers] = useState(false);

  // Asking also wakes a sleeping server, which costs money. So it waits for a question or a click in
  // the box, and a robot that only opens the page doesn't start anything.
  const [interested, setInterested] = useState(false);
  useEffect(() => {
    if (!query && !interested) return;
    const stop = new AbortController();
    void canAnswer(stop.signal).then((can) => !stop.signal.aborted && setAnswers(can));
    return () => stop.abort();
  }, [query, interested]);

  useEffect(() => {
    setDraft(query);
    if (!query) {
      setState({ kind: "idle" });
      return;
    }
    const stop = new AbortController();
    setState({ kind: "searching", slow: false });
    const timer = setTimeout(() => setState({ kind: "searching", slow: true }), SLOW_MS);
    savedExample(query)
      .then(async (found) => {
        const response = found ?? seen.get(query) ?? (await search(query, stop.signal));
        if (!found) seen.set(query, response);
        if (!stop.signal.aborted) setState({ kind: "done", response, saved: found !== null });
      })
      .catch((error: unknown) => {
        // A newer search replaced this one.
        if (stop.signal.aborted) return;
        const message = error instanceof SearchError ? error.message : "The search failed. Try again.";
        setState({ kind: "failed", message });
      })
      .finally(() => clearTimeout(timer));
    return () => {
      clearTimeout(timer);
      stop.abort();
    };
  }, [query, attempt]);

  function ask(text: string) {
    const next = text.trim();
    if (!next) return;
    if (next === query) setAttempt((n) => n + 1);
    else window.location.hash = addressOf(next);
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
            onFocus={() => setInterested(true)}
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
        <Notice />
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
        {state.kind === "searching" && (
          <p>
            {state.slow
              ? "Still working. The search server may be starting, which can take a minute…"
              : "Reading the closest passages…"}
          </p>
        )}
        {state.kind === "failed" && <p role="alert">{state.message}</p>}
        {state.kind === "done" && <Summary response={state.response} saved={state.saved} />}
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
      {state.kind === "done" && state.response.trace_id && (
        <Feedback key={state.response.trace_id} traceId={state.response.trace_id} />
      )}
    </>
  );
}

function Summary({ response, saved }: { response: SearchResponse; saved: boolean }) {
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
      The {n === 1 ? "closest document" : `${n} closest documents`},{" "}
      {saved ? "from an earlier search" : `found in ${seconds.toFixed(1)} seconds`}. They may not answer your question, so read the page before you rely on one.
    </p>
  );
}

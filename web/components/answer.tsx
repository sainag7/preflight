"use client";

import { useEffect, useRef, useState } from "react";

import { SearchError, answer } from "@/lib/api";
import { isCut } from "@/lib/place";
import type { AnswerResponse, PassageView, SentenceView } from "@/lib/types";

import { Byline } from "./result";

// Every way of not answering, in words that say what to do next.
const NO_ANSWER: Record<Exclude<AnswerResponse["outcome"], "answered">, string> = {
  no_match:
    "I couldn\u2019t find a NASA source that covers this. The closest documents are below, but they may be about something else.",
  not_covered:
    "I couldn\u2019t find an answer in the closest passages. The documents below may still help, or try naming the part or the failure.",
  declined: "The language model declined this question. The documents below are still yours to read.",
  over_budget: "The budget for written answers is used up. Search still works.",
  failed: "The answer couldn\u2019t be written. Try again, or read the documents below.",
};

type State =
  | { kind: "offered" }
  | { kind: "writing" }
  | { kind: "failed"; message: string }
  | { kind: "shown"; answer: AnswerResponse };

/** Written only when asked for: each answer costs money, and the sources come first. */
export function Answer({ query }: { query: string }) {
  const [state, setState] = useState<State>({ kind: "offered" });
  const stop = useRef<AbortController | null>(null);
  useEffect(() => () => stop.current?.abort(), []);
  const panel = useRef<HTMLElement | null>(null);
  const asked = state.kind !== "offered";
  // The button that was pressed is gone, and the keyboard's place on the page would go with it.
  useEffect(() => {
    if (asked) panel.current?.focus();
  }, [asked]);

  function write() {
    stop.current?.abort();
    const control = new AbortController();
    stop.current = control;
    setState({ kind: "writing" });
    answer(query, (update) => setState({ kind: "shown", answer: update }), control.signal).catch(
      (error: unknown) => {
        if (control.signal.aborted) return;
        const message = error instanceof SearchError ? error.message : NO_ANSWER.failed;
        setState({ kind: "failed", message });
      },
    );
  }

  if (state.kind === "offered") {
    return (
      <button type="button" onClick={write} className={BUTTON}>
        Write a short answer from these sources
      </button>
    );
  }
  const shown = state.kind === "shown" ? state.answer : null;
  const canRetry = state.kind === "failed" || shown?.outcome === "failed";
  return (
    <section
      ref={panel}
      tabIndex={-1}
      aria-label="Written answer"
      className="border-y-2 border-ink py-5 outline-none"
    >
      <div aria-live="polite">
        {state.kind === "writing" && <p>Writing an answer from the closest passages…</p>}
        {state.kind === "failed" && <p>{state.message}</p>}
        {shown && shown.outcome !== "answered" && (
          <p className="max-w-[68ch]">{NO_ANSWER[shown.outcome]}</p>
        )}
        {shown?.outcome === "answered" && <Written answer={shown} />}
      </div>
      {canRetry && (
        <button type="button" onClick={write} className={`mt-4 ${BUTTON}`}>
          Try again
        </button>
      )}
    </section>
  );
}

const BUTTON =
  "cursor-pointer rounded-sm border-2 border-pen px-5 py-2.5 font-bold text-pen";

function Written({ answer }: { answer: AnswerResponse }) {
  return (
    <>
      <ul className="max-w-[68ch] space-y-3 text-lg leading-relaxed">
        {answer.sentences.map((sentence, i) => (
          <Sentence key={i} sentence={sentence} sources={answer.sources} done={answer.done} />
        ))}
      </ul>
      <p className="mt-4 max-w-[68ch] text-sm text-graphite">
        {answer.done
          ? `Written by a language model from the passages below. ${checked(answer.sentences)} Models make mistakes, so read the source before you rely on a sentence. This is not a design review.`
          : "Checking each sentence against its source…"}
      </p>
      <ol className="mt-5 space-y-5">
        {answer.sources.map((source, i) => (
          <Source key={source.passage_id} source={source} number={i + 1} />
        ))}
      </ol>
    </>
  );
}

/** Says only what happened: a check can fail, and a sentence without a source gets none. */
function checked(sentences: SentenceView[]): string {
  const sourced = sentences.filter((s) => s.sources.length > 0);
  const missed = sourced.filter((s) => s.support === "unverified").length;
  if (missed === sourced.length) return "No sentence could be checked.";
  if (missed > 0) return "A second model checked some of the sentences.";
  return "A second model checked each sentence against its sources.";
}

function Sentence({
  sentence,
  sources,
  done,
}: {
  sentence: SentenceView;
  sources: PassageView[];
  done: boolean;
}) {
  const flag =
    sentence.support === "unsupported"
      ? "Its source doesn\u2019t back this up"
      : done && sentence.support === "unverified"
        ? "Not checked"
        : null;
  return (
    <li className={`relative ${flag ? "border-l-4 border-alert pl-4" : ""}`}>
      {sentence.text}
      {sentence.sources.map((number) => (
        <Chip key={number} number={number} source={sources[number - 1]} />
      ))}
      {flag && (
        <span className="block text-sm font-bold text-alert">
          {sentence.sources.length === 0 ? "No source given" : flag}
        </span>
      )}
    </li>
  );
}

/** Goes to the source below. Hovering or focusing it shows the passage under its sentence. */
function Chip({ number, source }: { number: number; source: PassageView | undefined }) {
  if (!source) return null;
  return (
    <span className="group ml-1.5 inline-block">
      <a
        href={`#source-${number}`}
        aria-label={`Source ${number}`}
        className="inline-block min-w-7 rounded-sm bg-pen px-1.5 text-center text-sm leading-6 font-bold text-on-pen"
      >
        {number}
      </a>
      <span
        aria-hidden="true"
        className="pointer-events-none invisible absolute top-full left-0 z-10 mt-1 hidden w-full max-w-md rounded-sm border-2 border-ink bg-sheet p-3 text-sm leading-normal group-focus-within:visible group-hover:visible sm:block"
      >
        <span className="block font-bold">{source.source.title}</span>
        <span className="mt-1 line-clamp-6 font-theirs">{source.text}</span>
      </span>
    </span>
  );
}

function Source({ source, number }: { source: PassageView; number: number }) {
  return (
    <li id={`source-${number}`} className="grid scroll-mt-4 grid-cols-[2rem_1fr] gap-x-3">
      <span className="text-xl font-bold text-pen">{number}</span>
      <div className="max-w-[68ch]">
        <h2 className="leading-snug font-bold">
          <a href={source.url} target="_blank" rel="noreferrer" className="underline underline-offset-4">
            {source.source.title}
          </a>
          {source.locator && <span className="inline-block font-normal">, {source.locator}</span>}
        </h2>
        <Byline source={source.source} />
        {source.source.note && (
          <p className="mt-1 text-sm">Check the version: {source.source.note}</p>
        )}
        <details className="mt-1">
          <summary className="w-fit cursor-pointer py-1 text-sm text-pen">Read the passage</summary>
          <blockquote className="font-theirs leading-relaxed">
            {source.text}
            {isCut(source.text) && "\u2026"}
          </blockquote>
        </details>
      </div>
    </li>
  );
}

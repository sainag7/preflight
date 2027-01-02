"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";

import { MAX_COMMENT, type SearchError, sendFeedback } from "@/lib/api";

/** Saved on the first click. The comment is extra, so nobody has to write one. */
export function Feedback({ traceId }: { traceId: string }) {
  const [helpful, setHelpful] = useState<boolean | null>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [finished, setFinished] = useState(false);
  const box = useRef<HTMLTextAreaElement | null>(null);
  const thanks = useRef<HTMLParagraphElement | null>(null);
  // What was pressed is gone, and the keyboard's place on the page would go with it.
  useEffect(() => {
    if (finished) thanks.current?.focus({ preventScroll: true });
    else if (helpful !== null) box.current?.focus({ preventScroll: true });
  }, [helpful, finished]);

  async function save(choice: boolean, words?: string) {
    setBusy(true);
    setMessage(null);
    try {
      await sendFeedback(traceId, choice, words);
      setHelpful(choice);
      if (words) setFinished(true);
    } catch (error) {
      setMessage((error as SearchError).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (helpful !== null && comment.trim()) void save(helpful, comment.trim());
  }

  return (
    <div className="mt-6 max-w-[68ch] border-t border-rule pt-5">
      {helpful === null && (
        <div role="group" aria-label="Did these help?" className="flex flex-wrap items-center gap-3">
          <p>Did these help?</p>
          <button type="button" disabled={busy} onClick={() => save(true)} className={BUTTON}>
            Yes
          </button>
          <button type="button" disabled={busy} onClick={() => save(false)} className={BUTTON}>
            No
          </button>
        </div>
      )}
      {helpful !== null && !finished && (
        <form onSubmit={submit}>
          <label htmlFor={`comment-${traceId}`}>
            Saved. {helpful ? "What was useful?" : "What were you hoping to find?"} (optional)
          </label>
          <textarea
            ref={box}
            id={`comment-${traceId}`}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            maxLength={MAX_COMMENT}
            rows={3}
            className="mt-2 block w-full rounded-sm border-2 border-ink bg-sheet px-3 py-2"
          />
          <button type="submit" disabled={busy || !comment.trim()} className={`mt-3 ${BUTTON}`}>
            Add comment
          </button>
        </form>
      )}
      <p ref={thanks} tabIndex={-1} aria-live="polite" className="outline-none">
        {finished ? "Comment added. Thank you." : message}
      </p>
    </div>
  );
}

const BUTTON =
  "cursor-pointer rounded-sm border-2 border-pen px-5 py-2 font-bold text-pen disabled:cursor-default disabled:opacity-60";

"use client";

import { useSyncExternalStore } from "react";

import { MAX_QUERY } from "./api.ts";

// The question is kept after the # in the address. Shared links and the back button work, and the
// browser never sends that part to a web server, where it would end up in an access log.

export function parseQuestion(hash: string): string {
  const question = new URLSearchParams(hash.replace(/^#/, "")).get("q") ?? "";
  return question.trim().slice(0, MAX_QUERY);
}

export function addressOf(question: string): string {
  return `#q=${encodeURIComponent(question)}`;
}

/** Calls `changed` when the question in the address changes, until the returned function is called. */
export function onQuestion(changed: () => void): () => void {
  function seen() {
    // The router goes back only to entries it knows. Replacing this one with itself registers it.
    // Otherwise Back from another page would change the address and nothing else.
    if (window.history.state === null) window.history.replaceState(null, "", window.location.href);
    changed();
  }
  window.addEventListener("hashchange", seen);
  return () => window.removeEventListener("hashchange", seen);
}

export function useQuestion(): string {
  return useSyncExternalStore(
    onQuestion,
    () => parseQuestion(window.location.hash),
    () => "",
  );
}

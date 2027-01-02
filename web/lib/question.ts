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

export function useQuestion(): string {
  return useSyncExternalStore(
    (changed) => {
      window.addEventListener("hashchange", changed);
      return () => window.removeEventListener("hashchange", changed);
    },
    () => parseQuestion(window.location.hash),
    () => "",
  );
}

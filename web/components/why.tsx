import type { Scores } from "@/lib/types";

/** How far down each step put this passage. The app reranks the 100 best keyword matches. */
export function Why({ scores }: { scores: Scores }) {
  return (
    <details className="w-full max-w-[68ch]">
      <summary className="w-fit cursor-pointer py-1 text-pen">Why this result</summary>
      <div className="mt-2 bg-sheet p-4">
        <Step
          name="Shared words"
          rank={scores.keyword_rank}
          note={`Keyword score ${scores.keyword.toFixed(1)}`}
        />
        {scores.reader !== null && scores.reader_rank !== null && (
          <Step
            name="Closer reading"
            rank={scores.reader_rank}
            note={`Reader score ${scores.reader.toFixed(1)}`}
          />
        )}
        <p className="mt-3 text-graphite">
          Keyword search finds passages that share your words. A reader model then compares each one
          with your whole question and has most of the say in the final order. Scores only mean
          something within one search.
        </p>
      </div>
    </details>
  );
}

function Step({ name, rank, note }: { name: string; rank: number; note: string }) {
  const place = Math.min(100, rank);
  return (
    <div className="grid grid-cols-[8rem_1fr] items-center gap-x-4 py-1 sm:grid-cols-[8rem_1fr_9rem]">
      <span>{name}</span>
      <span className="flex items-center gap-3">
        <span className="relative h-0.5 flex-1 bg-rule" aria-hidden>
          <span
            className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-pen"
            style={{ left: `${place - 1}%` }}
          />
        </span>
        <span className="w-16 font-bold">#{rank}</span>
      </span>
      <span className="col-start-2 text-graphite sm:col-start-auto">{note}</span>
    </div>
  );
}

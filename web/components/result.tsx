import { highlight } from "@/lib/highlight";
import { isCut, people, splitPlace, year } from "@/lib/place";
import type { PassageHit, SourceInfo, SourceResult } from "@/lib/types";

import { Why } from "./why";

const KINDS: Record<SourceInfo["source"], string> = {
  ntrs: "NASA report",
  standard: "NASA standard",
  llis: "NASA lesson",
};

/** One document. The place in the source sits in the margin, because that is what gets cited. */
export function Result({ result, query }: { result: SourceResult; query: string }) {
  const { source } = result;
  const [best, ...more] = result.passages;
  if (!best) return null;
  return (
    <li className="border-t border-rule py-7 first:border-t-0 first:pt-2">
      <article>
        <header className="sm:pl-40">
          <h3 className="text-lg leading-snug font-bold text-balance">
            <a href={source.url} className="underline-offset-4 hover:underline">
              {source.title}
            </a>
          </h3>
          <Byline source={source} />
          {source.note && <p className="mt-1 text-sm">Check the version: {source.note}</p>}
        </header>
        <Quote hit={best} query={query} />
        <div className="mt-3 flex flex-col items-start gap-2 text-sm sm:pl-40">
          <Why scores={best.scores} />
          {more.length > 0 && (
            <details className="w-full">
              <summary className="w-fit cursor-pointer py-1 text-pen">
                {more.length === 1 ? "1 more passage" : `${more.length} more passages`} from this
                document
              </summary>
              <div className="sm:-ml-40">
                {more.map((hit) => (
                  <Quote key={hit.passage_id} hit={hit} query={query} />
                ))}
              </div>
            </details>
          )}
        </div>
      </article>
    </li>
  );
}

export function Byline({ source }: { source: SourceInfo }) {
  const kind = KINDS[source.source];
  const known = source.label !== "Report";
  const parts = [
    source.source === "standard" ? source.label : known ? `${kind}, ${source.label}` : kind,
    year(source.date),
    people(source.authors),
  ].filter(Boolean);
  return <p className="mt-1 text-sm text-graphite">{parts.join(", ")}</p>;
}

export function Quote({ hit, query }: { hit: PassageHit; query: string }) {
  const { main, detail } = splitPlace(hit.locator, hit.section);
  // The heading is worth a line only when the margin doesn't already say it.
  const heading = hit.locator ? hit.section : null;
  return (
    <div className="mt-3 grid gap-x-6 gap-y-1 sm:grid-cols-[8.5rem_1fr]">
      <a
        href={hit.url}
        target="_blank"
        rel="noreferrer"
        className="group self-start text-pen sm:text-right"
      >
        <span className="text-xl leading-tight font-bold break-words">{main}</span>
        {detail && <span className="ml-2 text-sm sm:ml-0 sm:block">{detail}</span>}
        <span className="ml-2 text-sm underline underline-offset-4 sm:ml-0 sm:block">
          {hit.locator ? "Open the PDF here" : "Open the record"}
        </span>
      </a>
      <div>
        {heading && <p className="text-sm text-graphite">{heading}</p>}
        <blockquote className="max-w-[68ch] font-theirs text-[1.0625rem] leading-relaxed">
          {hit.text
            ? highlight(hit.text, query).map((piece, i) =>
                piece.hit ? <mark key={i}>{piece.text}</mark> : piece.text,
              )
            : "NASA gives no summary for this one."}
          {hit.text && isCut(hit.text) && "\u2026"}
        </blockquote>
      </div>
    </div>
  );
}

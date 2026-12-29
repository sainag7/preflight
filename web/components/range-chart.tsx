type Score = { value: number; low: number; high: number };
export type System = {
  name: string;
  in_app: boolean;
  scores: { all: Score; same_words: Score; other_words: Score };
  seconds: number;
};

const SERIES = [
  { key: "same_words", name: "Asked in the document's words", color: "bg-series-a", shape: "" },
  { key: "other_words", name: "Asked in other words", color: "bg-series-b", shape: "rotate-45" },
] as const;

const FROM = 0.7;
const TO = 1;
const TICKS = [0.7, 0.8, 0.9, 1];
const at = (value: number) => `${((value - FROM) / (TO - FROM)) * 100}%`;

/** Dots with their 95% ranges. Dots rather than bars, because the axis doesn't start at zero. */
export function RangeChart({ systems }: { systems: System[] }) {
  return (
    <figure className="mt-6">
      <figcaption className="text-sm text-graphite">
        Score from 0 to 1, shown from {FROM}. Lines are 95% ranges.
      </figcaption>
      <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm">
        {SERIES.map((s) => (
          <li key={s.key} className="flex items-center gap-2">
            <span
              className={`size-2.5 ${s.color} ${s.shape || "rounded-full"}`}
              aria-hidden
            />
            {s.name}
          </li>
        ))}
      </ul>
      <div className="mt-4" aria-hidden>
        {systems.map((system) => (
          <div
            key={system.name}
            className="grid items-center gap-x-6 py-2 sm:grid-cols-[17rem_1fr]"
          >
            <p className={`text-sm leading-snug ${system.in_app ? "font-bold" : ""}`}>
              {system.name}
            </p>
            <div className="relative h-14">
              {TICKS.map((tick) => (
                <span
                  key={tick}
                  className="absolute inset-y-0 w-px bg-rule"
                  style={{ left: at(tick) }}
                />
              ))}
              {SERIES.map((s, row) => {
                const score = system.scores[s.key];
                return (
                  <div
                    key={s.key}
                    className="group absolute inset-x-0 h-7"
                    style={{ top: `${row * 50}%` }}
                  >
                    <span
                      className={`absolute top-1/2 h-0.5 -translate-y-1/2 ${s.color}`}
                      style={{ left: at(score.low), width: `calc(${at(score.high)} - ${at(score.low)})` }}
                    />
                    <span
                      className={`absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 ring-2 ring-pad ${s.color} ${s.shape || "rounded-full"}`}
                      style={{ left: at(score.value) }}
                    />
                    <span
                      className="pointer-events-none absolute -top-5 z-10 hidden -translate-x-1/2 bg-ink px-2 py-0.5 text-xs whitespace-nowrap text-pad group-hover:block"
                      style={{ left: at(score.value) }}
                    >
                      {score.value.toFixed(3)}, from {score.low.toFixed(3)} to{" "}
                      {score.high.toFixed(3)}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
        <div className="grid gap-x-6 sm:grid-cols-[17rem_1fr]">
          <span className="hidden sm:block" />
          <div className="relative h-5 text-sm text-graphite">
            {TICKS.map((tick) => (
              <span
                key={tick}
                className={`absolute ${tick === TO ? "-translate-x-full" : tick === FROM ? "" : "-translate-x-1/2"}`}
                style={{ left: at(tick) }}
              >
                {tick.toFixed(1)}
              </span>
            ))}
          </div>
        </div>
      </div>
    </figure>
  );
}

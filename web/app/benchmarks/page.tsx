import type { Metadata } from "next";

import { RangeChart } from "@/components/range-chart";
import data from "@/data/benchmarks.json";

export const metadata: Metadata = { title: "Benchmarks" };

const REPO = "https://github.com/sainag7/preflight";

export default function Page() {
  const { systems, all_queries: all } = data;
  return (
    <>
      <h1 className="mt-6 text-3xl font-bold">Benchmarks</h1>
      <div className="mt-3 max-w-[68ch] space-y-4 leading-relaxed">
        <p>
          STELLA is a public test of search over NASA reports. Each of its questions has one
          passage that answers it, and half the questions avoid the document&rsquo;s own words, the
          way a newcomer would. A score of 1 means that the right passage always came first.
        </p>
        <p>
          We chose every setting on about 30% of the source documents. The scores here come from
          the rest, which are {data.test_queries} questions that played no part in those choices.
        </p>
      </div>

      <RangeChart systems={systems} />

      <div className="mt-8 overflow-x-auto">
        <table className="w-full min-w-[40rem] text-left text-sm">
          <thead>
            <tr className="border-b-2 border-ink align-bottom">
              <th className="py-2 pr-4">System</th>
              <th className="py-2 pr-4">All questions, with 95% range</th>
              <th className="py-2 pr-4">Document&rsquo;s words</th>
              <th className="py-2 pr-4">Other words</th>
              <th className="py-2">Typical search</th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {systems.map((s) => (
              <tr key={s.name} className="border-b border-rule">
                <th scope="row" className={`py-2 pr-4 ${s.in_app ? "" : "font-normal"}`}>
                  {s.name}
                  {s.in_app && ", used in this app"}
                </th>
                <td className="py-2 pr-4">
                  {s.scores.all.value.toFixed(3)} ({s.scores.all.low.toFixed(3)} to{" "}
                  {s.scores.all.high.toFixed(3)})
                </td>
                <td className="py-2 pr-4">{s.scores.same_words.value.toFixed(3)}</td>
                <td className="py-2 pr-4">{s.scores.other_words.value.toFixed(3)}</td>
                <td className="py-2">{s.seconds.toFixed(2)} s</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 max-w-[68ch] text-sm text-graphite">
        The score is nDCG@10. Times are medians on a laptop, over STELLA&rsquo;s 2.4 million
        passages.
      </p>

      <h2 className="mt-12 text-xl font-bold">What this does and doesn&rsquo;t show</h2>
      <div className="mt-3 max-w-[68ch] space-y-4 leading-relaxed">
        <p>
          On all {all.n.toLocaleString("en-US")} questions this app&rsquo;s system scores{" "}
          {all.ours.toFixed(3)}. The best score in the STELLA paper is{" "}
          {all.best_published.score.toFixed(3)}, by {all.best_published.model}. The two are not a
          like-for-like contest: the paper tested search models on their own, ours adds a second
          step that rereads the results, and about 30% of these documents helped choose our settings.
        </p>
        <p>
          STELLA&rsquo;s questions were written by a language model, not by students, and it
          searches a different set of documents from this app. Nobody has measured how well this
          app answers a rocket team&rsquo;s questions yet.
        </p>
        <p>
          <a
            href={`${REPO}/blob/main/docs/RESULTS.md`}
            className="text-pen underline underline-offset-4"
          >
            Read the full results, including what didn&rsquo;t work
          </a>
        </p>
      </div>
    </>
  );
}

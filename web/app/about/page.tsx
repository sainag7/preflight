import type { Metadata } from "next";
import type { ReactNode } from "react";

import corpus from "@/data/corpus.json";

export const metadata: Metadata = { title: "About" };

const n = (value: number) => value.toLocaleString("en-US");

export default function Page() {
  const { ntrs, standards } = corpus;
  return (
    <div className="max-w-[68ch] leading-relaxed">
      <h1 className="mt-6 text-3xl font-bold">About PreFlight</h1>
      <p className="mt-3">
        NASA has published thousands of reports on what broke, what worked and why. They are hard to
        search if you don&rsquo;t already know the right terms. PreFlight lets a student rocket team
        ask in plain words and takes them to the page.
      </p>

      <Heading>Use it safely</Heading>
      <p>
        PreFlight finds documents. It doesn&rsquo;t check your design, and a result can be old,
        written for a different vehicle, or beside the point. Read the source, and take decisions to
        your advisors and your range safety officer. NASA&rsquo;s standards are written for NASA
        programs, so your competition&rsquo;s rules still come first.
      </p>

      <Heading>What it searches</Heading>
      <ul className="list-disc space-y-2 pl-5">
        <li>
          {n(ntrs.documents)} records since 2000 about launch vehicles, launch operations,
          propulsion and power, from the{" "}
          <Out href="https://ntrs.nasa.gov">NASA Technical Reports Server</Out>. You can
          search inside {n(ntrs.documents_with_full_text)} of them. For the rest, you search the
          title and summary.
        </li>
        <li>
          {standards.documents} <Out href="https://standards.nasa.gov">NASA standards</Out> on
          structures, vibration, fasteners, materials and electronics. You can search the
          requirements of {standards.documents_with_full_text}, and only the scope of the others.
        </li>
      </ul>
      <p className="mt-4">
        We use a report&rsquo;s own text only when NASA&rsquo;s record says it is public and free of
        export limits, and when we find no publisher&rsquo;s copyright notice in it. Tables,
        equations and poor scans are often missing. Pages are counted from the start of the PDF, so
        they can differ from the number printed on the page.
      </p>

      <Heading>Written answers</Heading>
      <p>
        Some copies of PreFlight can also write a short answer from the passages they find. A
        language model writes it, and a second one checks each sentence against the passages it
        cites. Either can be wrong, so follow the numbers back to the source.
      </p>

      <Heading id="what-it-keeps">What it keeps</Heading>
      <p>
        PreFlight saves each question and review item, with what it found or wrote, and any feedback
        you give, so its mistakes can be studied. They are stored privately. A question or comment
        may later be quoted in the project&rsquo;s public write-up, without saying who wrote it.
      </p>
      <p className="mt-4">
        It doesn&rsquo;t ask for your name or save your network address. To stop one visitor from
        using up the free computing time, the search server remembers addresses for about an hour
        and then forgets them. Vercel, which serves this site, and Modal, which runs the search, may
        keep logs of their own. If you ask for a written answer, your question and the passages go
        to Anthropic, which runs the language models.
      </p>

      <Heading>Credits</Heading>
      <p>
        Reports come from NASA STI Compliance and Distribution Services, and standards from the NASA
        Technical Standards System. The benchmark is{" "}
        <Out href="https://huggingface.co/datasets/telepix/STELLA">STELLA</Out>. PreFlight is an
        independent student project. NASA didn&rsquo;t make it, review it or endorse it.
      </p>
      <p className="mt-4">
        <Out href="https://github.com/sainag7/preflight">See the code on GitHub</Out>
      </p>
    </div>
  );
}

function Heading({ id, children }: { id?: string; children: ReactNode }) {
  return <h2 id={id} className="mt-10 mb-2 text-xl font-bold">{children}</h2>;
}

function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} className="text-pen underline underline-offset-4">
      {children}
    </a>
  );
}

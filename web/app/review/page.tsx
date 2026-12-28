import type { Metadata } from "next";

import { Review } from "@/components/review";

export const metadata: Metadata = { title: "Design review" };

export default function Page() {
  return (
    <>
      <h1 className="mt-6 text-3xl font-bold">Design review</h1>
      <p className="mt-3 max-w-[68ch] leading-relaxed">
        Paste what you plan to discuss. For each item you get the three closest NASA documents, so
        someone can read up before the meeting.
      </p>
      <Review />
    </>
  );
}

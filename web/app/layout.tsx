import type { Metadata } from "next";
import { B612, Source_Serif_4 } from "next/font/google";
import type { ReactNode } from "react";

import { Nav } from "@/components/nav";

import "./globals.css";

const ours = B612({ subsets: ["latin"], weight: ["400", "700"], variable: "--font-b612" });
const theirs = Source_Serif_4({ subsets: ["latin"], variable: "--font-source-serif" });

export const metadata: Metadata = {
  title: { default: "PreFlight", template: "%s, PreFlight" },
  description: "Search public NASA reports and standards in plain words. Unofficial.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${ours.variable} ${theirs.variable}`}>
      <body className="flex min-h-dvh flex-col">
        <Nav />
        <main className="mx-auto w-full max-w-5xl flex-1 px-4 pb-20 sm:px-8">{children}</main>
        <footer className="border-t border-rule px-4 py-6 sm:px-8">
          <p className="mx-auto max-w-5xl text-sm leading-relaxed text-graphite">
            PreFlight is unofficial and is not affiliated with or endorsed by NASA. It points to
            public documents. It does not replace your team&rsquo;s safety review, your advisors or
            range safety rules. Reports come from NASA STI Compliance and Distribution Services.
          </p>
        </footer>
      </body>
    </html>
  );
}

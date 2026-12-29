"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [
  ["/", "Search"],
  ["/review", "Design review"],
  ["/benchmarks", "Benchmarks"],
  ["/about", "About"],
] as const;

export function Nav() {
  const path = usePathname();
  return (
    <header className="mx-auto flex w-full max-w-5xl flex-wrap items-baseline gap-x-8 gap-y-2 px-4 py-6 sm:px-8">
      <Link href="/" className="text-lg font-bold">
        PreFlight
      </Link>
      <nav aria-label="Pages" className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
        {PAGES.map(([href, name]) => (
          <Link
            key={href}
            href={href}
            aria-current={path === href ? "page" : undefined}
            className="py-1 text-graphite underline-offset-4 hover:underline aria-[current=page]:text-ink aria-[current=page]:underline aria-[current=page]:decoration-2"
          >
            {name}
          </Link>
        ))}
      </nav>
    </header>
  );
}

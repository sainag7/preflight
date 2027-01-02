import Link from "next/link";

/** Stands next to every box that gets saved. */
export function Notice() {
  return (
    <p className="mt-3 max-w-[68ch] text-sm text-graphite">
      We save what you ask, what it finds and your feedback, but not who you are. Leave out names
      and anything private.{" "}
      <Link href="/about#what-it-keeps" className="text-pen underline underline-offset-4">
        What we keep
      </Link>
    </p>
  );
}

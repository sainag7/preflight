/** Splits "clauses 4.1 to 4.3, PDF p. 17" into what a reader looks for first and the rest. */
export function splitPlace(
  locator: string | null,
  section: string | null,
): { main: string; detail: string | null } {
  if (!locator) return { main: section ?? "Summary", detail: null };
  const [first = locator, page] = locator.split(", ");
  if (!page) return { main: first, detail: null };
  return { main: first.replace(/^clauses? /, ""), detail: page };
}

export function year(date: string | null): string | null {
  return date ? date.slice(0, 4) : null;
}

export function people(authors: string[]): string | null {
  const [first, second] = authors.map(spoken);
  if (!first) return null;
  if (authors.length > 2) return `${first} and ${authors.length - 1} others`;
  return second ? `${first} and ${second}` : first;
}

/** NASA files "Burkhardt, Wendel M.", which is hard to tell apart in a list with commas. */
function spoken(name: string): string {
  const [last, given, ...rest] = name.split(", ");
  return given && rest.length === 0 ? `${given} ${last}` : name;
}

/** Long summaries are cut to passage length, so show that the sentence goes on. */
export function isCut(text: string): boolean {
  return !/[.!?:;)\]"\u201d]$/.test(text);
}

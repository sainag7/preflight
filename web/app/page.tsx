import { Search } from "@/components/search";
import { MAX_QUERY } from "@/lib/api";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { q } = await searchParams;
  const query = (Array.isArray(q) ? q[0] : q) ?? "";
  return <Search query={query.trim().slice(0, MAX_QUERY)} />;
}

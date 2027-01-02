import { forward } from "@/lib/forward";

// A sleeping search server can take most of a minute to start. Vercel gives up after this long.
export const maxDuration = 120;

type Context = { params: Promise<{ path: string[] }> };

export async function GET(request: Request, { params }: Context): Promise<Response> {
  return forward(request, (await params).path);
}

export async function POST(request: Request, { params }: Context): Promise<Response> {
  return forward(request, (await params).path);
}

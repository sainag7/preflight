import type { MetadataRoute } from "next";

/** Search engines may list the pages. The rest starts a server that costs money. */
export default function robots(): MetadataRoute.Robots {
  return { rules: { userAgent: "*", allow: "/", disallow: "/api/" } };
}

import type { NextConfig } from "next";

// The browser only ever talks to this site, which passes searches on to the Python API.
const api = process.env.PREFLIGHT_API ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  rewrites: async () => [{ source: "/api/:path*", destination: `${api}/:path*` }],
};

export default config;

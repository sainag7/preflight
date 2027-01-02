import type { NextConfig } from "next";

// Searches reach the Python server through app/api, which reads PREFLIGHT_API.
const config: NextConfig = { poweredByHeader: false };

export default config;

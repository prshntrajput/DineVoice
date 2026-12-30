import type { NextConfig } from "next";

// Only the server of Next.js uses this address. The browser always talks to our own site, so the
// cookies work without CORS. In production, Caddy does the same job.
const apiUrl = process.env.API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // For the Docker image: a small folder with only what the server needs.
  output: process.env.FOR_DOCKER ? "standalone" : undefined,
  // Both write an AGENTS.md into the project, and we don't want generated files there.
  agentRules: false,
  experimental: {
    agentUpgrade: false,
    // The assistant can need 50 seconds, and Next.js would give up after 30.
    proxyTimeout: 60_000,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async redirects() {
    return [{ source: "/", destination: "/dashboard", permanent: false }];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
  async headers() {
    // The Content-Security-Policy is new for every answer, so it is in src/proxy.ts.
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Permissions-Policy", value: "microphone=(self), camera=(), geolocation=()" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
        ],
      },
    ];
  },
};

export default nextConfig;

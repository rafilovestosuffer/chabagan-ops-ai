import type { NextConfig } from "next";

// The browser only talks to port 3000. /api/* is forwarded to the backend: one API instance in development
// (port 8000), or the load balancer in front of two instances for the R17 demo (API_URL=http://127.0.0.1:8080).
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;

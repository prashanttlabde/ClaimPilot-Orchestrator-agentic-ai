import type { NextConfig } from "next";

/**
 * Why: in dev, FastAPI runs as a separate uvicorn process on :8000, so Next
 * proxies /api/py/* to it. In production Vercel serves api/index.py itself and
 * vercel.json rewrites /api/py/* to it, so Next must NOT rewrite there.
 */
const nextConfig: NextConfig = {
  // A step can legitimately wait ~30 s for rate-limit quota (router last resort); the dev proxy default is 30 s.
  experimental: { proxyTimeout: 120_000 },
  async rewrites() {
    if (process.env.NODE_ENV !== "development") return [];
    return [
      {
        source: "/api/py/:path*",
        destination: "http://127.0.0.1:8000/api/py/:path*",
      },
    ];
  },
};

export default nextConfig;

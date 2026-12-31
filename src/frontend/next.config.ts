import type { NextConfig } from "next";

// Browser calls /api/* on the frontend origin; Next proxies them to FastAPI. The auth
// cookie is then same-origin: no CORS credentials, no SameSite=None (SAD-greenfield §13.3).
const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  // Rewrite mặc định ngắt sau 30s → 504, trong khi tải tài liệu/OCR/LLM ở backend được phép tới
  // 180s mỗi lượt (LLM_TIMEOUT_SECONDS). Chờ lâu hơn backend để lỗi thật do backend tự báo.
  experimental: { proxyTimeout: 300_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;

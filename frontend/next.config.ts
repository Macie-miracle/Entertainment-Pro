import path from "node:path";
import type { NextConfig } from "next";

// Read when the app is built, so set it before `npm run build`.
const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const csp = [
  "default-src 'self'",
  // Next.js puts its start-up data in inline scripts. Development builds also need eval.
  `script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'${process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "media-src 'self' blob:",
  "font-src 'self' data:",
  // The Khmer models come straight from Hugging Face to the user's device.
  "connect-src 'self' https://huggingface.co https://*.huggingface.co https://*.hf.co",
  "worker-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const config: NextConfig = {
  // Only the Docker image runs the self-contained build.
  output: process.env.STANDALONE ? "standalone" : undefined,
  outputFileTracingRoot: path.join(__dirname),
  turbopack: { root: __dirname },
  poweredByHeader: false,
  // The API enforces the real upload limit (VE_MAX_UPLOAD_MB). Next.js would otherwise cut uploads off at 10 MB.
  experimental: { proxyTimeout: 600_000, proxyClientMaxBodySize: "1gb" },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  async headers() {
    return [
      {
        // The API sets its own headers, and its documentation page loads scripts from a CDN.
        source: "/((?!api/).*)",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          // Together these let the Khmer models use more than one processor core.
          { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
          { key: "Cross-Origin-Embedder-Policy", value: "require-corp" },
          { key: "Referrer-Policy", value: "same-origin" },
          { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=(self)" },
        ],
      },
    ];
  },
};

export default config;

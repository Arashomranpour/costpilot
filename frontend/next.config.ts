import type { NextConfig } from "next";

const dev = process.env.NODE_ENV === "development";
const config: NextConfig = {
  // Static site for S3/CloudFront; in development, /api goes to the local backend.
  ...(dev
    ? { rewrites: async () => [{ source: "/api/:path*", destination: "http://127.0.0.1:8000/api/:path*" }] }
    : { output: "export" as const }),
};
export default config;

import type { NextConfig } from "next";

// A static site: `npm run build` writes out/, which any web server can host.
// Web Serial needs a secure page - https, or localhost while developing.
const nextConfig: NextConfig = {
  output: "export",
  devIndicators: false,
};

export default nextConfig;

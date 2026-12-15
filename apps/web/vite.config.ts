import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const repoRoot = fileURLToPath(new URL("../..", import.meta.url));

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@design": `${repoRoot}design` } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    fs: { allow: [repoRoot] }, // design/tokens.css lives at the repo root (single source of truth)
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
});

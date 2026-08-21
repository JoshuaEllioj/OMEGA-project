import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  clearScreen: false,
  server: {
    port: 1420,
    strictPort: true,
    proxy: {
      "/api": { target: "http://127.0.0.1:48291", changeOrigin: false }
    }
  },
  envPrefix: ["VITE_", "TAURI_"],
  build: { target: "chrome105", minify: "esbuild", sourcemap: false }
});

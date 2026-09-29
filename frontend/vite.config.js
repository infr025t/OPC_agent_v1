import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    watch: {
      // 忽略编辑器原子写入产生的临时文件，避免 Windows 上 EBUSY 崩溃
      ignored: ["**/.*.tmp", "**/.*.tmpdir/**"],
    },
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
});

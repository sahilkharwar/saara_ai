
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

export default defineConfig({
  plugins: [react()],

  resolve: {
    alias: {
      "@framework": path.resolve(
        __dirname,
        "src/lib/live2d/Framework"
      ),
    },
  },

  server: {
    host: "127.0.0.1",
    port: 5173,
  },
});

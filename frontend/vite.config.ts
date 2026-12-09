import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  // OP-05: a production build without the backend address fails instead of shipping a broken site.
  if (command === "build" && mode !== "test" && !env.VITE_API_URL) {
    throw new Error("VITE_API_URL is not set. Set it to the backend's public address before building.");
  }
  return {
    plugins: [react()],
    server: { port: 5173, host: "localhost", strictPort: true },
    test: { environment: "jsdom", setupFiles: ["./src/test-setup.ts"], globals: true },
  };
});

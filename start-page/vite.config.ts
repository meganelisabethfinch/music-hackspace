import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { viteSingleFile } from "vite-plugin-singlefile";

// Two single-file pages share this project: /start (index.html, the default build) and /complete
// (complete.html, `vite build --mode complete`). viteSingleFile inlines everything into one HTML file, which
// needs one entry per build, hence two builds. `npm run dev` serves both (/ and /complete.html).
export default defineConfig(({ mode }) => {
  const complete = mode === "complete";
  return {
    plugins: [react(), tailwindcss(), viteSingleFile()],
    // The complete page uses the photos the start build already copies to static/start/.
    publicDir: complete ? false : "public",
    build: complete ? { outDir: "dist/complete", rollupOptions: { input: "complete.html" } } : {},
    test: { include: ["tests/**/*.test.ts"] },
    // `npm run dev`: the API (e.g. /api/prompt, which writes the prompt the session sheet shows) is the Flask app's.
    server: { proxy: { "/api": `http://127.0.0.1:${process.env.PORT ?? "5001"}` } },
  };
});

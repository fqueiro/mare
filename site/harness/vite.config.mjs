// Builds the chart harness (index.html, entry.ts) into HARNESS_OUT with relative
// paths, so the test can serve it from a folder. Run by scripts/build_chart_harness.py
// in the build mirror, never in Dropbox.
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const out = process.env.HARNESS_OUT;
if (!out) throw new Error("set HARNESS_OUT to the folder the harness is built into");

export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  base: "./",
  logLevel: "warn",
  build: { outDir: out, emptyOutDir: true, assetsInlineLimit: 0, chunkSizeWarningLimit: 4000 },
});

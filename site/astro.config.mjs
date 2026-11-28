import { defineConfig } from "astro/config";

// Served by GitHub Pages at https://fqueiro.github.io/mare/.
export default defineConfig({
  site: "https://fqueiro.github.io",
  base: "/mare",
  trailingSlash: "ignore",
  compressHTML: true,
});

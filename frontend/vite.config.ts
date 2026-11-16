import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath, URL } from "node:url";

// Builds one script and one stylesheet into Django's static tree (static/dist/).
// Output names are fixed so templates can reference them with {% static %};
// cache busting is left to Django's manifest storage in the cloud image.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "./",
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: "../static/dist",
    emptyOutDir: true,
    sourcemap: false,
    manifest: false,
    rollupOptions: {
      input: fileURLToPath(new URL("./src/main.tsx", import.meta.url)),
      output: {
        entryFileNames: "app.js",
        chunkFileNames: "chunks/[name]-[hash].js",
        assetFileNames: (info) => {
          const name = info.names?.[0] ?? info.name ?? "";
          return name.endsWith(".css") ? "app.css" : "assets/[name]-[hash][extname]";
        },
      },
    },
  },
});

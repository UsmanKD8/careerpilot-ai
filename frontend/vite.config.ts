import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";
export default defineConfig({
  plugins: [tailwind()],
  base: "./", server:{proxy:{"/api":"http://127.0.0.1:8000"}},
  build: {
    assetsInlineLimit: 2000000,
    rolldownOptions: { output: { codeSplitting: false } },
  },
});


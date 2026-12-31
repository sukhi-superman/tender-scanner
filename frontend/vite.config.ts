import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Relative base, so the same build works on GitHub Pages (/repo-name/), a custom domain and FastAPI
export default defineConfig({ plugins: [react()], base: "./" });

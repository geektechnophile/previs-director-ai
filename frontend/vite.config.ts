import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The production build is served by the FastAPI backend under
// /studio-assets/ (see src/previs/api/studio_static.py); `base` must match
// that mount point. In local dev (`npm run dev`) the page is served by Vite
// on :5173 and API calls are proxied to the backend (VITE_DEV_API, default
// http://localhost:8000).
export default defineConfig({
  plugins: [react()],
  base: "/studio-assets/",
  server: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: true,
    proxy: {
      "/runs": {
        target: process.env.VITE_DEV_API ?? "http://localhost:8000",
        changeOrigin: true,
      },
      "/health": {
        target: process.env.VITE_DEV_API ?? "http://localhost:8000",
        changeOrigin: true,
      },
      "/capabilities": {
        target: process.env.VITE_DEV_API ?? "http://localhost:8000",
        changeOrigin: true,
      },
      "/studio/sys-metrics": {
        target: process.env.VITE_DEV_API ?? "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});

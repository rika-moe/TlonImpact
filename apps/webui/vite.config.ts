import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { devOriginAllowed } from "./devProxy";

const SERVER = "http://127.0.0.1:8080";

const API_PATHS = [
  "/identity",
  "/messages",
  "/inbox",
  "/members",
  "/sessions",
  "/events",
  "/agents",
  "/participants",
  "/config",
  "/admin",
  "/traces",
  "/metrics",
  "/logs",
  "/health",
];

export default defineConfig({
  plugins: [react(), {
    name: "tlon-dev-origin-boundary",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        if (!devOriginAllowed(request.headers.origin, request.headers.host)) {
          response.statusCode = 403;
          response.end("Cross-origin requests are not allowed");
          return;
        }
        next();
      });
    },
  }],
  base: "/ui/",
  build: {
    outDir: "dist",
  },
  server: {
    proxy: Object.fromEntries(
      API_PATHS.map((path) => [path, {
        target: SERVER,
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on("proxyReq", (request, incoming) => {
            if (incoming.headers.origin) request.setHeader("Origin", SERVER);
          });
        },
      }]),
    ),
  },
});

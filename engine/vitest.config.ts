import { defineConfig } from "vitest/config";
export default defineConfig({ test: { fileParallelism: false, testTimeout: 60000, environment: "jsdom", include: ["test/**/*.test.ts"] } });

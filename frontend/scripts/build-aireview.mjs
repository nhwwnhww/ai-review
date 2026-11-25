import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

// Keep the public subpath separate from the localhost root build.
const frontendRoot = fileURLToPath(new URL("../", import.meta.url));
const vite = fileURLToPath(new URL("../node_modules/vite/bin/vite.js", import.meta.url));
const result = spawnSync(
  process.execPath,
  [vite, "build", "--base", "/aireview/", "--outDir", "dist/aireview"],
  {
    cwd: frontendRoot,
    env: {
      ...process.env,
      VITE_API_BASE_URL: "/aireview/api",
      // Chat connects directly to the existing origin for WebSocket support.
      VITE_CHAT_BASE_URL: "https://api.nhwwnhww.xyz/aireview/api",
    },
    stdio: "inherit",
  }
);

if (result.error) throw result.error;
process.exit(result.status ?? 1);

import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { publishFigures } from "./lib/figures.mjs";
import { publishMapWorker } from "./lib/maplibre-worker.mjs";
import { publishSimulator } from "./lib/simulator-assets.mjs";

const APP_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const REPO_ROOT = resolve(APP_ROOT, "../..");

await publishFigures({ repoRoot: REPO_ROOT, appRoot: APP_ROOT });
await publishSimulator({ repoRoot: REPO_ROOT, appRoot: APP_ROOT });
publishMapWorker({ appRoot: APP_ROOT });

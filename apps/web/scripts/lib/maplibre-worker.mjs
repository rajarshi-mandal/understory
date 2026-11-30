import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";

const SOURCE = "node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs";
const TARGET = "public/vendor/maplibre-gl-worker.js";

export function publishMapWorker({ appRoot }) {
  const code = readFileSync(resolve(appRoot, SOURCE), "utf8").replace(/\n\/\/# sourceMappingURL=\S+\s*$/, "\n");
  const target = resolve(appRoot, TARGET);
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, code);
  console.log(`sync-data: MapLibre worker published to ${TARGET}`);
}

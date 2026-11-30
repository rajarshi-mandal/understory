import { existsSync, mkdirSync, statSync } from "node:fs";
import { dirname, resolve } from "node:path";
import sharp from "sharp";

const FIGURES = [
  ["research/simulator/figures/dispersal_kernels.png", "sim/dispersal-kernels.png"],
  ["research/habitat/figures/web/town_suitability.png", "habitat/town-suitability.png"],
  ["research/habitat/figures/web/map_turning-mill-pond.png", "habitat/turning-mill-pond.png"],
  ["research/invasion/figures/web/forecast_2027_map.png", "invasion/forecast-2027-map.png"],
  ["research/invasion/figures/web/new_towns_2026.png", "invasion/new-towns-2026.png"],
];

export async function publishFigures({ repoRoot, appRoot }) {
  let published = 0;
  for (const [from, to] of FIGURES) {
    const source = resolve(repoRoot, from);
    const target = resolve(appRoot, "assets/figures", to);
    if (!existsSync(source)) {
      if (!existsSync(target)) console.warn(`sync-data: figure ${from} not found`);
      continue;
    }
    if (existsSync(target) && statSync(target).mtimeMs >= statSync(source).mtimeMs) continue;
    mkdirSync(dirname(target), { recursive: true });
    await sharp(source)
      .resize({ width: 2000, withoutEnlargement: true })
      .png({ palette: true, quality: 90, effort: 8, compressionLevel: 9 })
      .toFile(target);
    published++;
  }
  console.log(`sync-data: ${published} figure(s) published`);
}

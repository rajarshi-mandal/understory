import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { gzipSync } from "node:zlib";

const MODULE_FILES = ["understory_sim.mjs", "understory_sim.wasm"];

function quantize(values) {
  const bytes = new Uint8Array(values.length);
  for (let i = 0; i < values.length; i++) bytes[i] = Math.round(Math.min(1, Math.max(0, values[i])) * 255);
  return gzipSync(bytes, { level: 9 });
}

function newerThan(file, inputs) {
  if (!existsSync(file)) return false;
  const built = statSync(file).mtimeMs;
  return inputs.every((input) => statSync(input).mtimeMs <= built);
}

const bundleFiles = (stem) => ({ sidecar_json: readFileSync(`${stem}.json`, "utf8"), npz: new Uint8Array(readFileSync(`${stem}.npz`)) });

export async function publishSimulator({ repoRoot, appRoot }) {
  const buildDir = resolve(repoRoot, "core/sim/build/wasm");
  if (!MODULE_FILES.every((file) => existsSync(join(buildDir, file)))) {
    console.log("sync-data: core/sim WebAssembly build not found, keeping public/sim");
    return;
  }
  let sim;
  try {
    const { default: createUnderstorySim } = await import(pathToFileURL(join(buildDir, "understory_sim.mjs")).href);
    sim = await createUnderstorySim();
  } catch (error) {
    console.warn(`sync-data: core/sim's WebAssembly build doesn't load (${error.message}); keeping public/sim`);
    return;
  }
  const moduleDir = resolve(appRoot, "public/sim");
  mkdirSync(moduleDir, { recursive: true });
  for (const file of MODULE_FILES) copyFileSync(join(buildDir, file), join(moduleDir, file));

  const dataDir = resolve(repoRoot, "data/processed/lexington");
  if (!existsSync(join(dataDir, "habitat"))) {
    console.log("sync-data: no habitat bundles, keeping public/data/sim");
    return;
  }
  const modelCard = join(dataDir, "habitat_sdm/model_card.json");
  const ids = readdirSync(join(dataDir, "habitat"))
    .filter((file) => file.endsWith(".npz"))
    .map((file) => file.slice(0, -".npz".length));
  let packed = 0;
  for (const id of ids) {
    const rulesStem = join(dataDir, "habitat", id);
    const learnedStem = join(dataDir, "habitat_sdm", id);
    const learned = existsSync(`${learnedStem}.npz`);
    const outDir = resolve(appRoot, "public/data/sim", id);
    const inputs = [`${rulesStem}.npz`, ...MODULE_FILES.map((file) => join(buildDir, file))];
    if (learned) inputs.push(`${learnedStem}.npz`, ...(existsSync(modelCard) ? [modelCard] : []));
    if (newerThan(join(outDir, "habitat.json"), inputs)) continue;

    const request = {
      ...bundleFiles(rulesStem),
      sdm: learned
        ? { ...bundleFiles(learnedStem), ...(existsSync(modelCard) && { model_card_json: readFileSync(modelCard, "utf8") }) }
        : null,
    };
    const sources = learned ? ["sdm", "rules"] : ["rules"];
    const loaded = Object.fromEntries(sources.map((source) => [source, sim.readProperty({ ...request, source })]));
    const best = request.sdm?.model_card_json ? sim.readProperty({ ...request, source: "best" }).species_sources : null;

    rmSync(outDir, { recursive: true, force: true });
    const habitat = {};
    for (const source of sources) {
      mkdirSync(join(outDir, source), { recursive: true });
      habitat[source] = {};
      for (const [species, values] of Object.entries(loaded[source].habitat)) {
        habitat[source][species] = `${source}/${species}.u8.gz`;
        writeFileSync(join(outDir, habitat[source][species]), quantize(values));
      }
    }
    const { grid, water } = loaded.rules;
    if (water) writeFileSync(join(outDir, "water.u8.gz"), quantize(water));
    const { origin, cell_m, width, height } = grid;
    writeFileSync(
      join(outDir, "habitat.json"),
      `${JSON.stringify({ property_id: id, grid: { origin, cell_m, width, height }, scale: 255, habitat, best, water: water ? "water.u8.gz" : null })}\n`,
    );
    packed++;
  }
  console.log(`sync-data: simulator module published, ${packed} of ${ids.length} habitat grid(s) repacked`);
}

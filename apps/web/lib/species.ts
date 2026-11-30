export type SpeciesGroup = "target" | "lookalike" | "invasive_other" | "native_background";

export interface SpeciesInfo {
  label: string;
  scientific: string;
  group: SpeciesGroup;
  color: string;
  accent?: string;
}

const SAFE = "#3FA37A";
const OTHER_INVASIVE = "#9A8F7C";

const SPECIES = {
  oriental_bittersweet: { label: "Oriental bittersweet", scientific: "Celastrus orbiculatus", group: "target", color: "#E8762B" },
  knotweed: { label: "Knotweed", scientific: "Reynoutria spp.", group: "target", color: "#8BAF3C" },
  burning_bush: { label: "Burning bush", scientific: "Euonymus alatus", group: "target", color: "#C8102E" },
  tree_of_heaven: { label: "Tree of heaven", scientific: "Ailanthus altissima", group: "target", color: "#E3B23C", accent: "#A35E1F" },
  slf_egg_mass: { label: "Lanternfly egg mass", scientific: "Lycorma delicatula", group: "target", color: "#D7263D", accent: "#111111" },
  slf_nymph: { label: "Lanternfly nymph", scientific: "Lycorma delicatula", group: "target", color: "#D7263D", accent: "#111111" },
  slf_adult: { label: "Lanternfly adult", scientific: "Lycorma delicatula", group: "target", color: "#D7263D", accent: "#111111" },

  american_bittersweet: { label: "American bittersweet", scientific: "Celastrus scandens", group: "lookalike", color: SAFE },
  staghorn_sumac: { label: "Staghorn sumac", scientific: "Rhus typhina", group: "lookalike", color: SAFE },
  smooth_sumac: { label: "Smooth sumac", scientific: "Rhus glabra", group: "lookalike", color: SAFE },
  black_walnut: { label: "Black walnut", scientific: "Juglans nigra", group: "lookalike", color: SAFE },
  white_ash: { label: "White ash", scientific: "Fraxinus americana", group: "lookalike", color: SAFE },
  highbush_blueberry: { label: "Highbush blueberry", scientific: "Vaccinium corymbosum", group: "lookalike", color: SAFE },
  virginia_creeper: { label: "Virginia creeper", scientific: "Parthenocissus quinquefolia", group: "lookalike", color: SAFE },
  poison_ivy: { label: "Poison ivy", scientific: "Toxicodendron radicans", group: "lookalike", color: SAFE },
  grape: { label: "Wild grape", scientific: "Vitis spp.", group: "lookalike", color: SAFE },
  greenbrier: { label: "Greenbrier", scientific: "Smilax rotundifolia", group: "lookalike", color: SAFE },
  spongy_moth_egg_mass: { label: "Spongy moth egg mass", scientific: "Lymantria dispar", group: "lookalike", color: SAFE },

  japanese_barberry: { label: "Japanese barberry", scientific: "Berberis thunbergii", group: "invasive_other", color: OTHER_INVASIVE },
  multiflora_rose: { label: "Multiflora rose", scientific: "Rosa multiflora", group: "invasive_other", color: OTHER_INVASIVE },
  glossy_buckthorn: { label: "Glossy buckthorn", scientific: "Frangula alnus", group: "invasive_other", color: OTHER_INVASIVE },
  common_buckthorn: { label: "Common buckthorn", scientific: "Rhamnus cathartica", group: "invasive_other", color: OTHER_INVASIVE },
  morrows_honeysuckle: { label: "Morrow's honeysuckle", scientific: "Lonicera morrowii", group: "invasive_other", color: OTHER_INVASIVE },
  garlic_mustard: { label: "Garlic mustard", scientific: "Alliaria petiolata", group: "invasive_other", color: OTHER_INVASIVE },
  black_swallowwort: { label: "Black swallow-wort", scientific: "Vincetoxicum nigrum", group: "invasive_other", color: OTHER_INVASIVE },
  porcelain_berry: { label: "Porcelain berry", scientific: "Ampelopsis glandulosa", group: "invasive_other", color: OTHER_INVASIVE },
  norway_maple: { label: "Norway maple", scientific: "Acer platanoides", group: "invasive_other", color: OTHER_INVASIVE },

  red_maple: { label: "Red maple", scientific: "Acer rubrum", group: "native_background", color: SAFE },
  sugar_maple: { label: "Sugar maple", scientific: "Acer saccharum", group: "native_background", color: SAFE },
  northern_red_oak: { label: "Northern red oak", scientific: "Quercus rubra", group: "native_background", color: SAFE },
  white_oak: { label: "White oak", scientific: "Quercus alba", group: "native_background", color: SAFE },
  eastern_white_pine: { label: "Eastern white pine", scientific: "Pinus strobus", group: "native_background", color: SAFE },
  black_cherry: { label: "Black cherry", scientific: "Prunus serotina", group: "native_background", color: SAFE },
  sassafras: { label: "Sassafras", scientific: "Sassafras albidum", group: "native_background", color: SAFE },
  witch_hazel: { label: "Witch hazel", scientific: "Hamamelis virginiana", group: "native_background", color: SAFE },
  gray_birch: { label: "Gray birch", scientific: "Betula populifolia", group: "native_background", color: SAFE },
  american_beech: { label: "American beech", scientific: "Fagus grandifolia", group: "native_background", color: SAFE },
  eastern_hemlock: { label: "Eastern hemlock", scientific: "Tsuga canadensis", group: "native_background", color: SAFE },
  cinnamon_fern: { label: "Cinnamon fern", scientific: "Osmundastrum cinnamomeum", group: "native_background", color: SAFE },
  goldenrod: { label: "Goldenrod", scientific: "Solidago spp.", group: "native_background", color: SAFE },
  silky_dogwood: { label: "Silky dogwood", scientific: "Cornus amomum", group: "native_background", color: SAFE },
  arrowwood: { label: "Arrowwood", scientific: "Viburnum dentatum", group: "native_background", color: SAFE },
  spicebush: { label: "Spicebush", scientific: "Lindera benzoin", group: "native_background", color: SAFE },

  other_native: { label: "Other native plant", scientific: "Not one of the model’s classes", group: "native_background", color: SAFE },
  other_invasive: { label: "Other invasive plant", scientific: "Not one of the model’s classes", group: "invasive_other", color: OTHER_INVASIVE },
} as const satisfies Record<string, SpeciesInfo>;

export type SpeciesKey = keyof typeof SPECIES;

export type SpeciesShape = "circle" | "triangle" | "diamond" | "square" | "hexagon";

export function speciesShape(key: string): SpeciesShape {
  switch (key) {
    case "knotweed":
      return "triangle";
    case "burning_bush":
      return "diamond";
    case "tree_of_heaven":
      return "square";
    case "slf_egg_mass":
    case "slf_nymph":
    case "slf_adult":
      return "hexagon";
    default:
      return "circle";
  }
}

export const SPECIES_KEYS = Object.keys(SPECIES) as SpeciesKey[];

export const GROUP_LABELS: Record<SpeciesGroup, string> = {
  target: "Invasive targets",
  lookalike: "Look-alikes — never pull",
  invasive_other: "Other invasives",
  native_background: "Natives",
};

export const TARGET_SPECIES = [
  "oriental_bittersweet",
  "knotweed",
  "burning_bush",
  "tree_of_heaven",
  "slf_egg_mass",
  "slf_nymph",
  "slf_adult",
] as const satisfies readonly SpeciesKey[];

const UNKNOWN: SpeciesInfo = {
  label: "Unknown species",
  scientific: "—",
  group: "invasive_other",
  color: OTHER_INVASIVE,
};

function isSpeciesKey(key: string): key is SpeciesKey {
  return Object.hasOwn(SPECIES, key);
}

export function speciesInfo(key: string): SpeciesInfo {
  return isSpeciesKey(key) ? SPECIES[key] : { ...UNKNOWN, label: key.replaceAll("_", " ") };
}

import type { SpeciesKey } from "@/lib/species";

const TYPICAL_AREA_M2: Partial<Record<SpeciesKey, number>> = {
  oriental_bittersweet: 40,
  knotweed: 30,
  tree_of_heaven: 20,
  burning_bush: 15,
  slf_egg_mass: 4,
  slf_nymph: 6,
  slf_adult: 6,
};

const FALLBACK_AREA_M2 = 20;

export function footprintM2(species: string, measured: number | null | undefined): number {
  return measured ?? TYPICAL_AREA_M2[species as SpeciesKey] ?? FALLBACK_AREA_M2;
}

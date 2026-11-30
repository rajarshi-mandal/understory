export type ViewBox = [x: number, y: number, width: number, height: number];

export interface StoryTown {
  name: string;
  county: string;
  year?: number;
  status?: "infested" | "individual";
  ma05?: "full" | "partial";
  pNext?: number;
  pNextCi90?: [number, number];
  c: [number, number];
  d: string;
}

export interface StoryForecast {
  year: number;
  atRisk: number;
  expectedNew: number;
  newCi90: [number, number];
  backtest: { auc: number; listed: number; towns: number };
}

export interface StoryData {
  snapshot: string;
  viewBox: ViewBox;
  years: number[];
  townsByYear: Record<string, number>;
  sightingsByYear: Record<string, number>;
  district: { towns: number; infested: number; box: [x0: number, y0: number, x1: number, y1: number] };
  forecast: StoryForecast;
  towns: StoryTown[];
  sightings: [number, number, number][];
}

export const MA_TOWN_COUNT = 351;

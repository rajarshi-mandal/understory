import type { LngLat } from "@/lib/geo/polygon";

export interface Stripe {
  index: number;
  path: LngLat[];
  offset: number;
}

export const pointKey = ([lng, lat]: LngLat) => `${lng.toFixed(7)},${lat.toFixed(7)}`;

const segmentKey = (a: LngLat, b: LngLat) => [pointKey(a), pointKey(b)].sort().join("|");

const M_PER_DEG = 111_320;
const ON_SEGMENT_M = 0.05;
const CELL_DEG = 0.0005;
const cellOf = (degrees: number) => Math.floor(degrees / CELL_DEG);

export function splitAt(lines: LngLat[][], points: LngLat[]): LngLat[][] {
  const grid = new Map<string, LngLat[]>();
  for (const point of new Map(points.map((p) => [pointKey(p), p])).values()) {
    const cell = `${cellOf(point[0])},${cellOf(point[1])}`;
    grid.set(cell, [...(grid.get(cell) ?? []), point]);
  }
  const margin = ON_SEGMENT_M / M_PER_DEG;
  return lines.map((line) =>
    line.flatMap((b, i) => {
      if (i === 0) return [b];
      const a = line[i - 1];
      const kx = Math.cos((a[1] * Math.PI) / 180) * M_PER_DEG;
      const [dx, dy] = [(b[0] - a[0]) * kx, (b[1] - a[1]) * M_PER_DEG];
      const length = Math.hypot(dx, dy);
      if (length <= 2 * ON_SEGMENT_M) return [b];
      const inside: { along: number; point: LngLat }[] = [];
      for (let x = cellOf(Math.min(a[0], b[0]) - margin); x <= cellOf(Math.max(a[0], b[0]) + margin); x++) {
        for (let y = cellOf(Math.min(a[1], b[1]) - margin); y <= cellOf(Math.max(a[1], b[1]) + margin); y++) {
          for (const point of grid.get(`${x},${y}`) ?? []) {
            const [px, py] = [(point[0] - a[0]) * kx, (point[1] - a[1]) * M_PER_DEG];
            const along = (px * dx + py * dy) / length;
            const across = Math.abs(px * dy - py * dx) / length;
            if (along > ON_SEGMENT_M && along < length - ON_SEGMENT_M && across <= ON_SEGMENT_M) inside.push({ along, point });
          }
        }
      }
      return [...inside.toSorted((p, q) => p.along - q.along).map(({ point }) => point), b];
    }),
  );
}

export function offRoute(trails: LngLat[][], routes: LngLat[][]): LngLat[][] {
  const walked = new Set(routes.flatMap((path) => path.slice(1).map((point, i) => segmentKey(path[i], point))));
  const lines: LngLat[][] = [];
  for (const trail of splitAt(trails, routes.flat())) {
    let line: LngLat[] = [trail[0]];
    for (let i = 1; i < trail.length; i++) {
      if (walked.has(segmentKey(trail[i - 1], trail[i]))) {
        if (line.length > 1) lines.push(line);
        line = [trail[i]];
      } else {
        line.push(trail[i]);
      }
    }
    if (line.length > 1) lines.push(line);
  }
  return lines;
}

export function routeStripes(routes: LngLat[][]): Stripe[] {
  const points = new Map<string, LngLat>();
  const segments = new Map<string, { a: string; b: string; groups: number[] }>();
  routes.forEach((path, index) => {
    for (let i = 1; i < path.length; i++) {
      const [from, to] = [pointKey(path[i - 1]), pointKey(path[i])];
      if (from === to) continue;
      points.set(from, path[i - 1]);
      points.set(to, path[i]);
      const [a, b] = from < to ? [from, to] : [to, from];
      const segment = segments.get(`${a}|${b}`) ?? { a, b, groups: [] };
      if (!segment.groups.includes(index)) segment.groups.push(index);
      segments.set(`${a}|${b}`, segment);
    }
  });

  const touching = new Map<string, string[]>();
  for (const [id, { a, b }] of segments) for (const point of [a, b]) touching.set(point, [...(touching.get(point) ?? []), id]);
  const signature = (id: string) => segments.get(id)!.groups.toSorted((x, y) => x - y).join();

  const visited = new Set<string>();
  const extend = (point: string, sig: string) => {
    const chain: string[] = [];
    for (let at = point; ; ) {
      const here = touching.get(at) ?? [];
      const next = here.filter((id) => !visited.has(id));
      if (here.length !== 2 || next.length !== 1 || signature(next[0]) !== sig) return chain;
      visited.add(next[0]);
      const { a, b } = segments.get(next[0])!;
      at = a === at ? b : a;
      chain.push(at);
    }
  };

  const stripes: Stripe[] = [];
  for (const [id, segment] of segments) {
    if (visited.has(id)) continue;
    visited.add(id);
    const sig = signature(id);
    const keys = [...extend(segment.a, sig).reverse(), segment.a, segment.b, ...extend(segment.b, sig)];
    const path = keys.map((key) => points.get(key)!);
    const groups = segment.groups.toSorted((x, y) => x - y);
    groups.forEach((index, lane) => stripes.push({ index, path, offset: lane - (groups.length - 1) / 2 }));
  }
  return stripes;
}

export function firstReached(routes: LngLat[][], distance: (a: LngLat, b: LngLat) => number): Map<string, number>[] {
  return routes.map((path) => {
    const cumulative = [0];
    for (let i = 1; i < path.length; i++) cumulative.push(cumulative[i - 1] + distance(path[i - 1], path[i]));
    const total = cumulative.at(-1) || 1;
    const reached = new Map<string, number>();
    path.forEach((point, i) => {
      const key = pointKey(point);
      if (!reached.has(key)) reached.set(key, cumulative[i] / total);
    });
    return reached;
  });
}


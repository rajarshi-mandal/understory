import type { MultiPolygon, Polygon, Position } from "geojson";

export type LngLat = [lng: number, lat: number];
export type BBox = [west: number, south: number, east: number, north: number];

export function polygonsOf(geometry: Polygon | MultiPolygon): Position[][][] {
  return geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
}

export function bboxOf(geometry: Polygon | MultiPolygon): BBox {
  const box: BBox = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [outer] of polygonsOf(geometry)) {
    for (const [x, y] of outer) {
      box[0] = Math.min(box[0], x);
      box[1] = Math.min(box[1], y);
      box[2] = Math.max(box[2], x);
      box[3] = Math.max(box[3], y);
    }
  }
  return box;
}

function inRing([x, y]: LngLat, ring: Position[]) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function containsPoint(geometry: Polygon | MultiPolygon, point: LngLat) {
  return polygonsOf(geometry).some(([outer, ...holes]) => inRing(point, outer) && !holes.some((h) => inRing(point, h)));
}

function distanceToSegmentSq([px, py]: LngLat, [ax, ay]: Position, [bx, by]: Position) {
  const dx = bx - ax, dy = by - ay;
  const t = dx || dy ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy))) : 0;
  const qx = ax + t * dx - px, qy = ay + t * dy - py;
  return qx * qx + qy * qy;
}

export function labelPoint(geometry: Polygon | MultiPolygon, samples = 24): LngLat {
  const [w, s, e, n] = bboxOf(geometry);
  const kx = Math.cos(((s + n) / 2) * (Math.PI / 180));
  const edges = polygonsOf(geometry).flat();
  let best: LngLat = [(w + e) / 2, (s + n) / 2];
  let bestClearance = -1;
  for (let i = 0; i <= samples; i++) {
    for (let j = 0; j <= samples; j++) {
      const point: LngLat = [w + ((e - w) * i) / samples, s + ((n - s) * j) / samples];
      if (!containsPoint(geometry, point)) continue;
      let clearance = Infinity;
      for (const ring of edges) {
        for (let k = 1; k < ring.length; k++) {
          const a = [ring[k - 1][0] * kx, ring[k - 1][1]];
          const b = [ring[k][0] * kx, ring[k][1]];
          clearance = Math.min(clearance, distanceToSegmentSq([point[0] * kx, point[1]], a, b));
        }
      }
      if (clearance > bestClearance) {
        bestClearance = clearance;
        best = point;
      }
    }
  }
  return best;
}

export function boundaryDistanceM(geometry: Polygon | MultiPolygon, point: LngLat) {
  const kx = Math.cos(point[1] * (Math.PI / 180));
  const scaled: LngLat = [point[0] * kx, point[1]];
  let best = Infinity;
  for (const ring of polygonsOf(geometry).flat()) {
    for (let k = 1; k < ring.length; k++) {
      best = Math.min(
        best,
        distanceToSegmentSq(scaled, [ring[k - 1][0] * kx, ring[k - 1][1]], [ring[k][0] * kx, ring[k][1]]),
      );
    }
  }
  return Math.sqrt(best) * (Math.PI / 180) * 6_371_008.8;
}

export function distanceM([lng1, lat1]: Position, [lng2, lat2]: Position) {
  const rad = Math.PI / 180;
  const x = (lng2 - lng1) * rad * Math.cos(((lat1 + lat2) / 2) * rad);
  const y = (lat2 - lat1) * rad;
  return Math.hypot(x, y) * 6_371_008.8;
}

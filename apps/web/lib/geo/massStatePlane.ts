const DEG = Math.PI / 180;

const A = 6_378_137;
const F_INV = 298.257222101;
const E2 = (2 - 1 / F_INV) / F_INV;
const E = Math.sqrt(E2);

const PHI_1 = (42 + 41 / 60) * DEG;
const PHI_2 = (41 + 43 / 60) * DEG;
const PHI_F = 41 * DEG;
const LAMBDA_F = -71.5 * DEG;
const EASTING_F = 200_000;
const NORTHING_F = 750_000;

const m = (phi: number) => Math.cos(phi) / Math.sqrt(1 - E2 * Math.sin(phi) ** 2);
const t = (phi: number) =>
  Math.tan(Math.PI / 4 - phi / 2) / ((1 - E * Math.sin(phi)) / (1 + E * Math.sin(phi))) ** (E / 2);

const N = (Math.log(m(PHI_1)) - Math.log(m(PHI_2))) / (Math.log(t(PHI_1)) - Math.log(t(PHI_2)));
const F = m(PHI_1) / (N * t(PHI_1) ** N);
const R_F = A * F * t(PHI_F) ** N;

export function toMassStatePlane([lng, lat]: readonly [number, number]): [number, number] {
  const r = A * F * t(lat * DEG) ** N;
  const theta = N * (lng * DEG - LAMBDA_F);
  return [EASTING_F + r * Math.sin(theta), NORTHING_F + R_F - r * Math.cos(theta)];
}

export function fromMassStatePlane([x, y]: readonly [number, number]): [number, number] {
  const dx = x - EASTING_F;
  const dy = R_F - (y - NORTHING_F);
  const r = Math.hypot(dx, dy);
  const tPrime = (r / (A * F)) ** (1 / N);
  const theta = Math.atan2(dx, dy);

  let phi = Math.PI / 2 - 2 * Math.atan(tPrime);
  for (let i = 0; i < 8; i++) {
    const s = E * Math.sin(phi);
    phi = Math.PI / 2 - 2 * Math.atan(tPrime * ((1 - s) / (1 + s)) ** (E / 2));
  }
  return [(theta / N + LAMBDA_F) / DEG, phi / DEG];
}

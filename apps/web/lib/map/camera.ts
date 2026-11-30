export interface Inset {
  top: number;
  right: number;
  bottom: number;
  left: number;
}

export const centerOffset = (inset: Inset): [number, number] => [
  (inset.left - inset.right) / 2,
  (inset.top - inset.bottom) / 2,
];

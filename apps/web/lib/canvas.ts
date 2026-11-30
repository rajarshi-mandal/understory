export function releaseCanvas(canvas: HTMLCanvasElement | OffscreenCanvas) {
  canvas.width = 0;
  canvas.height = 0;
}

export function readPixels(bitmap: ImageBitmap, width: number, height: number): Uint8ClampedArray {
  const canvas = new OffscreenCanvas(width, height);
  const context = canvas.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(bitmap, 0, 0);
  bitmap.close();
  const rgba = context.getImageData(0, 0, width, height).data;
  releaseCanvas(canvas);
  return rgba;
}

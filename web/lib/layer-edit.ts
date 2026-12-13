export interface EditLayer { name: string; pixels: Uint8ClampedArray; visible: boolean; opacity: number }
export interface EditHistory { past: EditLayer[][]; present: EditLayer[]; future: EditLayer[][] }

export function brushMask(mask: Uint8Array, width: number, height: number, x: number, y: number, radius: number, add: boolean) {
  for (let py = Math.max(0, Math.floor(y - radius)); py <= Math.min(height - 1, Math.ceil(y + radius)); py++) {
    for (let px = Math.max(0, Math.floor(x - radius)); px <= Math.min(width - 1, Math.ceil(x + radius)); px++) {
      if ((px - x) ** 2 + (py - y) ** 2 <= radius ** 2) mask[py * width + px] = add ? 1 : 0;
    }
  }
}
export function splitLayer(layer: EditLayer, mask: Uint8Array, name: string): [EditLayer, EditLayer] {
  const source = new Uint8ClampedArray(layer.pixels);
  const part = new Uint8ClampedArray(source.length);
  mask.forEach((selected, i) => {
    if (selected) { part.set(source.slice(i * 4, i * 4 + 4), i * 4); source.fill(0, i * 4, i * 4 + 4); }
  });
  return [{ ...layer, pixels: source }, { ...layer, name, pixels: part }];
}
export function mergeLayers(layers: EditLayer[], name: string): EditLayer {
  const pixels = new Uint8ClampedArray(layers[0].pixels.length);
  for (const layer of layers) {
    if (!layer.visible) continue;
    for (let i = 0; i < pixels.length; i += 4) {
      const a = layer.pixels[i + 3] / 255 * layer.opacity;
      const b = pixels[i + 3] / 255;
      const out = a + b * (1 - a);
      for (let c = 0; c < 3; c++) pixels[i + c] = out ? (layer.pixels[i + c] * a + pixels[i + c] * b * (1 - a)) / out : 0;
      pixels[i + 3] = out * 255;
    }
  }
  return { name, pixels, visible: true, opacity: 1 };
}
export function patchLayer(layer: EditLayer, mask: Uint8Array, rgba: number[]): EditLayer {
  const pixels = new Uint8ClampedArray(layer.pixels);
  mask.forEach((selected, i) => { if (selected) pixels.set(rgba, i * 4); });
  return { ...layer, pixels };
}
export function historyPush(state: EditHistory, present: EditLayer[]): EditHistory {
  return { past: [...state.past.slice(-19), state.present], present, future: [] };
}
export function undo(state: EditHistory): EditHistory {
  return state.past.length ? { past: state.past.slice(0, -1), present: state.past[state.past.length - 1], future: [state.present, ...state.future] } : state;
}
export function redo(state: EditHistory): EditHistory {
  return state.future.length ? { past: [...state.past, state.present], present: state.future[0], future: state.future.slice(1) } : state;
}

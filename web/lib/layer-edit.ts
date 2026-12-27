export interface EditLayer { name: string; pixels: Uint8ClampedArray; visible: boolean; opacity: number; source?: { name: string; url: string; sha256?: string } }
export interface EditHistory { past: EditLayer[][]; present: EditLayer[]; future: EditLayer[][] }

export function brushMask(mask: Uint8Array, width: number, height: number, x: number, y: number, radius: number, add: boolean) {
  for (let py = Math.max(0, Math.floor(y - radius)); py <= Math.min(height - 1, Math.ceil(y + radius)); py++) {
    for (let px = Math.max(0, Math.floor(x - radius)); px <= Math.min(width - 1, Math.ceil(x + radius)); px++) {
      if ((px - x) ** 2 + (py - y) ** 2 <= radius ** 2) mask[py * width + px] = add ? 1 : 0;
    }
  }
}
export function splitLayer(layer: EditLayer, mask: Uint8Array, name: string): [EditLayer, EditLayer] {
  if (layer.pixels.length !== mask.length*4) throw new Error('图层像素尚未加载完成');
  const source = new Uint8ClampedArray(layer.pixels);
  const part = new Uint8ClampedArray(source.length);
  mask.forEach((selected, i) => {
    if (selected) { part.set(source.slice(i * 4, i * 4 + 4), i * 4); source.fill(0, i * 4, i * 4 + 4); }
  });
  return [{ ...layer, pixels: source, source: undefined }, { ...layer, name, pixels: part, source: undefined }];
}
export function mergeLayers(layers: EditLayer[], name: string): EditLayer {
  if (!layers.length || !layers[0].pixels.length || layers.some(layer=>layer.pixels.length!==layers[0].pixels.length)) throw new Error('请等待待合并图层加载完成');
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
  if (layer.pixels.length !== mask.length*4) throw new Error('图层像素尚未加载完成');
  const pixels = new Uint8ClampedArray(layer.pixels);
  mask.forEach((selected, i) => { if (selected) pixels.set(rgba, i * 4); });
  return { ...layer, pixels, source: undefined };
}

export function hydrateSourceLayer(state: EditHistory, index: number, source: EditLayer['source'], pixels: Uint8ClampedArray): EditHistory {
  if (!source || state.present[index]?.source!==source || state.present[index].pixels.length) return state;
  return {...state,present:state.present.map((layer,i)=>i===index ? {...layer,pixels} :
    layer.source && layer.pixels.length ? {...layer,pixels:new Uint8ClampedArray(0)} : layer)};
}

export function maskHistoryPush(history: Uint8Array[], mask: Uint8Array, byteBudget=64*1024*1024): Uint8Array[] {
  const next=[...history,mask];
  let bytes=0;
  let start=next.length;
  while (start>0 && next.length-start<20 && bytes+next[start-1].byteLength<=byteBudget) bytes+=next[--start].byteLength;
  return next.slice(start);
}
export function historyPush(state: EditHistory, present: EditLayer[], byteBudget = 128 * 1024 * 1024): EditHistory {
  // Shared immutable buffers cost no additional undo memory.
  const buffers = new Set<ArrayBufferLike>(present.map(layer => layer.pixels.buffer));
  const candidates = [...state.past.slice(-19), state.present];
  let bytes = 0;
  const past: EditLayer[][] = [];
  for (let i = candidates.length - 1; i >= 0; i--) {
    const extra = new Set(candidates[i].map(layer => layer.pixels.buffer).filter(buffer => !buffers.has(buffer)));
    const size = [...extra].reduce((sum, buffer) => sum + buffer.byteLength, 0);
    if (bytes + size > byteBudget) break;
    bytes += size;
    extra.forEach(buffer => buffers.add(buffer));
    past.unshift(candidates[i]);
  }
  return { past, present, future: [] };
}
export function undo(state: EditHistory): EditHistory {
  return state.past.length ? { past: state.past.slice(0, -1), present: state.past[state.past.length - 1], future: [state.present, ...state.future] } : state;
}
export function redo(state: EditHistory): EditHistory {
  return state.future.length ? { past: [...state.past, state.present], present: state.future[0], future: state.future.slice(1) } : state;
}

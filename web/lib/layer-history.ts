import type { LayerInfo } from '../types';

/** 图层编辑历史的最大深度；超出后丢最旧的一步，避免长时间编辑把内存拖垮。 */
export const LAYER_HISTORY_LIMIT = 50;

export interface LayerHistory {
  past: LayerInfo[][];
  future: LayerInfo[][];
}

export const emptyLayerHistory = (): LayerHistory => ({ past: [], future: [] });

/** 记录一次编辑：把编辑前的图层快照压入 past，并清空 redo 栈。 */
export function recordEdit(
  history: LayerHistory,
  previous: LayerInfo[],
  limit: number = LAYER_HISTORY_LIMIT,
): LayerHistory {
  const past = [...history.past, previous];
  return {
    past: past.length > limit ? past.slice(past.length - limit) : past,
    future: [],
  };
}

export interface HistoryStep {
  history: LayerHistory;
  layers: LayerInfo[];
}

/** 撤销一步；没有可撤销的历史时返回 null（调用方据此保持原状，不制造空动作）。 */
export function undoEdit(
  history: LayerHistory,
  current: LayerInfo[],
  limit: number = LAYER_HISTORY_LIMIT,
): HistoryStep | null {
  if (history.past.length === 0) return null;
  const layers = history.past[history.past.length - 1];
  const future = [current, ...history.future];
  return {
    history: {
      past: history.past.slice(0, -1),
      future: future.length > limit ? future.slice(0, limit) : future,
    },
    layers,
  };
}

/** 重做一步；没有可重做的历史时返回 null。 */
export function redoEdit(
  history: LayerHistory,
  current: LayerInfo[],
  limit: number = LAYER_HISTORY_LIMIT,
): HistoryStep | null {
  if (history.future.length === 0) return null;
  const layers = history.future[0];
  const past = [...history.past, current];
  return {
    history: {
      past: past.length > limit ? past.slice(past.length - limit) : past,
      future: history.future.slice(1),
    },
    layers,
  };
}

export const canUndo = (history: LayerHistory): boolean => history.past.length > 0;
export const canRedo = (history: LayerHistory): boolean => history.future.length > 0;

/** 图层数组的内容签名，用于判断一次「编辑」是否真的改了东西。 */
export function layersSignature(layers: LayerInfo[]): string {
  return layers
    .map((layer) => `${layer.id}:${layer.visible ? 1 : 0}:${layer.opacity}:${layer.name}`)
    .join('|');
}

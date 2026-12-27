import { useEffect, useRef, useState } from 'react';

export type SelectionTool = 'add' | 'subtract' | 'patch' | 'sam-positive' | 'sam-negative' | 'sam-box';
export type PromptPoint = { x: number; y: number; label: 0 | 1 };
export type PromptBox = [number, number, number, number];
type Candidate = { id: number; pixels: number; predicted_iou: number; mask: string; data: Uint8Array };

export function usePromptedSelection(width: number, height: number, message: (text: string) => void) {
  const [points, setPoints] = useState<PromptPoint[]>([]);
  const [box, setBox] = useState<PromptBox | null>(null);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [candidate, setCandidate] = useState(0);
  const [local, setLocal] = useState(false);
  const [running, setRunning] = useState(false);
  const anchor = useRef<[number, number] | null>(null);
  const controller = useRef<AbortController | null>(null);
  const revision = useRef(0);
  useEffect(()=>()=>{revision.current++;controller.current?.abort();},[]);
  const reset = () => {
    revision.current++;
    controller.current?.abort();
    setRunning(false); setPoints([]); setBox(null); setCandidates([]); setCandidate(0); anchor.current = null;
  };
  const position = (event: React.PointerEvent<HTMLCanvasElement>): [number, number] => {
    const rect = event.currentTarget.getBoundingClientRect();
    return [Math.max(0, Math.min(width - 0.001, (event.clientX - rect.left) / rect.width * width)),
      Math.max(0, Math.min(height - 0.001, (event.clientY - rect.top) / rect.height * height))];
  };
  const down = (event: React.PointerEvent<HTMLCanvasElement>, tool: SelectionTool) => {
    const [x, y] = position(event);
    setCandidates([]);
    if (tool === 'sam-box') {
      anchor.current = [x, y]; setBox([x, y, x, y]); event.currentTarget.setPointerCapture(event.pointerId);
    } else if (tool === 'sam-positive' || tool === 'sam-negative') {
      if (points.length >= 64) { message('一次最多使用 64 个提示点，请清理部分提示'); return; }
      setPoints(old => [...old, { x, y, label: tool === 'sam-positive' ? 1 : 0 }]);
    }
  };
  const move = (event: React.PointerEvent<HTMLCanvasElement>) => {
    if (!anchor.current) return;
    const [x, y] = position(event), [sx, sy] = anchor.current;
    setBox([Math.min(x, sx), Math.min(y, sy), Math.max(x, sx), Math.max(y, sy)]);
  };
  const up = () => { anchor.current = null; };
  const generate = async (image: string) => {
    if (!points.some(p => p.label === 1) && !box) { message('请添加正选点，或拖出选框'); return; }
    if (box && (box[2] - box[0] < 2 || box[3] - box[1] < 2)) { message('选框至少需要 2 × 2 像素'); return; }
    const currentRevision = ++revision.current;
    const abort = new AbortController(); controller.current?.abort(); controller.current = abort;
    setRunning(true); message('正在本机计算精细选区，首次编码需要数秒…');
    try {
      let crop: PromptBox | undefined;
      if (local) {
        if (!box) throw Error('局部精修需要先框出目标区域，并将提示点放在框内');
        const pad = Math.max(16, Math.max(box[2] - box[0], box[3] - box[1]) * .35);
        crop = [Math.max(0, Math.floor(box[0] - pad)), Math.max(0, Math.floor(box[1] - pad)),
          Math.min(width, Math.ceil(box[2] + pad)), Math.min(height, Math.ceil(box[3] + pad))];
      }
      const base = (window as Window & { __LIVE2D_API_URL__?: string }).__LIVE2D_API_URL__ || '';
      const response = await fetch(base + '/api/layers/segment', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image, points, box, crop }), signal: AbortSignal.any([abort.signal, AbortSignal.timeout(180_000)]),
      });
      const result = await response.json();
      if (!response.ok || !Array.isArray(result.data?.candidates)) throw Error(result.message || '精细选区未完成');
      const decoded: Candidate[] = await Promise.all(result.data.candidates.map(async (item: Omit<Candidate, 'data'>) => {
        const bitmap = new Image(); bitmap.src = item.mask; await bitmap.decode();
        if (bitmap.width !== width || bitmap.height !== height) throw Error('选区尺寸与画布不匹配');
        const canvas = document.createElement('canvas'); canvas.width = width; canvas.height = height;
        const ctx = canvas.getContext('2d')!; ctx.drawImage(bitmap, 0, 0);
        const rgba = ctx.getImageData(0, 0, width, height).data, data = new Uint8Array(width * height);
        data.forEach((_, i) => { data[i] = rgba[i * 4] >= 128 ? 1 : 0; });
        return { ...item, data };
      }));
      if (currentRevision !== revision.current) return;
      setCandidates(decoded); setCandidate(0);
      const perf = result.data.performance;
      message('已得到 ' + decoded.length + ' 个可见区域候选 · ' + perf.wall_seconds.toFixed(2) + ' 秒' +
        (perf.feature_cache_hit ? ' · 已复用本地特征' : '') + '。请检查边界后使用蒙版，评分仅表示模型预测 IoU。');
    } catch (error) {
      if (currentRevision === revision.current) message(error instanceof Error ? error.message : '精细选区失败');
    } finally {
      if (currentRevision === revision.current) setRunning(false);
    }
  };
  const draw = (ctx: CanvasRenderingContext2D, scale: number) => {
    ctx.save();
    for (const point of points) {
      ctx.beginPath(); ctx.arc(point.x, point.y, 5 / scale, 0, Math.PI * 2);
      ctx.fillStyle = point.label ? '#55e4bd' : '#ff6d9f'; ctx.fill();
      ctx.lineWidth = 1.5 / scale; ctx.strokeStyle = '#151327'; ctx.stroke();
      ctx.fillStyle = '#151327'; ctx.font = `${10 / scale}px sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(point.label ? '+' : '−', point.x, point.y);
    }
    if (box) {
      ctx.strokeStyle = '#b89bff'; ctx.lineWidth = 1.5 / scale; ctx.setLineDash([6 / scale, 4 / scale]);
      ctx.strokeRect(box[0], box[1], box[2] - box[0], box[3] - box[1]);
    }
    ctx.restore();
  };
  return { points, box, candidates, candidate, setCandidate, local, setLocal, running, reset, down, move, up, generate, draw,
    undoPoint: () => { setPoints(old => old.slice(0, -1)); setCandidates([]); },
    removeBox: () => { setBox(null); setCandidates([]); }, preview: candidates[candidate]?.data };
}

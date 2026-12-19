import { useEffect, useRef, useState, type PointerEvent } from 'react';
import { PaintEditor, type PaintTool } from '../../lib/paint-editor';
import { apiClient, outputUrlFromPath } from '../../lib/api-client';

type ManualVersion = { id: string; kind: string; source: string; path: string; note?: string; created_at?: string };

export default function ArtworkEditor({ source, workId, projectId, initialTool = 'brush', onClose, onSaved }: { source: string; workId: string; projectId?: string; initialTool?: PaintTool; onClose: () => void; onSaved?: () => Promise<void> }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const editor = useRef<PaintEditor | null>(null);
  const pointer = useRef<number | null>(null);
  const [tool, setTool] = useState<PaintTool>(initialTool);
  const [color, setColor] = useState('#e791ba');
  const [size, setSize] = useState(12);
  const [note, setNote] = useState('');
  const [versions, setVersions] = useState<ManualVersion[]>([]);
  const [message, setMessage] = useState('');
  const [revision, setRevision] = useState(0);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const refresh = () => setRevision(value => value + 1);
  useEffect(() => { setTool(initialTool); }, [initialTool]);

  function load(url: string): Promise<void> {
    setReady(false);
    return new Promise((resolve, reject) => {
      const image = new Image();
      image.crossOrigin = 'anonymous';
      image.onload = () => {
        if (!canvas.current) { resolve(); return; }
        try {
          const engine = new PaintEditor(canvas.current);
          engine.load(image, image.naturalWidth, image.naturalHeight);
          editor.current = engine;
          setReady(true);
          setDirty(false);
          refresh();
          resolve();
        } catch { reject(new Error('图片无法读取像素，请检查图片服务的跨域设置。')); }
      };
      image.onerror = () => reject(new Error('图片读取失败，无法开始编辑。'));
      image.src = url;
    });
  }

  useEffect(() => {
    let active = true;
    async function open() {
      try {
        let saved: ManualVersion[] = [];
        if (projectId) {
          const project = await apiClient.getProject(projectId);
          if (!active) return;
          saved = (project.versions || []).filter((version): version is ManualVersion => {
            if (!version || typeof version !== 'object') return false;
            const value = version as Partial<ManualVersion>;
            return value.kind === 'manual_artwork' && value.source === source && typeof value.path === 'string' && typeof value.id === 'string';
          });
          setVersions(saved);
        }
        if (!active) return;
        await load(saved.length ? outputUrlFromPath(saved[saved.length - 1].path) : source);
        if (active && saved.length) setMessage('已恢复项目内最新手动版本，源图保持不变。');
      } catch (error) {
        if (active) setMessage(error instanceof Error ? error.message : '打开失败');
      }
    }
    void open();
    return () => { active = false; editor.current = null; };
  }, [source, projectId]);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty) { event.preventDefault(); event.returnValue = ''; } };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  function point(event: PointerEvent<HTMLCanvasElement>) {
    const element = canvas.current!;
    const bounds = element.getBoundingClientRect();
    return { x: Math.max(0, Math.min(element.width, (event.clientX - bounds.left) * element.width / bounds.width)), y: Math.max(0, Math.min(element.height, (event.clientY - bounds.top) * element.height / bounds.height)) };
  }

  function down(event: PointerEvent<HTMLCanvasElement>) {
    if (!ready || busy || pointer.current !== null || event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    pointer.current = event.pointerId;
    editor.current!.color = color;
    editor.current!.size = size;
    editor.current!.begin(tool, point(event));
    refresh();
  }
  function move(event: PointerEvent<HTMLCanvasElement>) {
    if (pointer.current !== event.pointerId) return;
    editor.current?.move(point(event));
    refresh();
  }
  function up(event: PointerEvent<HTMLCanvasElement>, cancel = false) {
    if (pointer.current !== event.pointerId) return;
    editor.current?.end(cancel);
    pointer.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    if (!cancel) setDirty(true);
    refresh();
  }

  function blob(): Promise<Blob> {
    return new Promise((resolve, reject) => canvas.current!.toBlob(value => value ? resolve(value) : reject(new Error('PNG 编码失败')), 'image/png'));
  }
  async function save() {
    if (!projectId) { setMessage('请先打开或创建项目，再保存手动版本。当前可导出 PNG。'); return; }
    setBusy(true);
    try {
      const form = new FormData();
      form.append('file', await blob(), 'manual.png');
      form.append('source', source);
      form.append('note', note);
      const base = (window as unknown as { __LIVE2D_API_URL__?: string }).__LIVE2D_API_URL__ || '';
      const response = await fetch(`${base}/api/projects/${encodeURIComponent(projectId)}/artwork`, { method: 'POST', body: form });
      const text = await response.text();
      let result: { success?: boolean; data?: ManualVersion; error?: string; message?: string; detail?: string } = {};
      try { result = text ? JSON.parse(text) : {}; } catch { /* non-JSON error body */ }
      if (!response.ok || !result.success || !result.data) throw new Error(result.error || result.message || result.detail || `保存手动版本失败（HTTP ${response.status}）`);
      setVersions(value => [...value, result.data!]);
      setDirty(false);
      setMessage('手动版本已写入项目，可重新打开恢复。原始立绘及生成结果未修改。');
      if (onSaved) await onSaved().catch(() => setMessage('手动版本已保存，项目面板刷新失败，重新打开可读取。'));
    } catch (error) { setMessage(error instanceof Error ? error.message : '保存失败'); }
    finally { setBusy(false); }
  }
  async function download() {
    try {
      const url = URL.createObjectURL(await blob());
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${workId.replace(/[^\w-]/g, '_').slice(-80)}-manual.png`;
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { setMessage(error instanceof Error ? error.message : '导出失败'); }
  }
  async function switchVersion(url: string) {
    if (dirty && !window.confirm('当前修改尚未保存，确定放弃并打开所选版本？')) return;
    setBusy(true);
    try { await load(url); setMessage('版本已打开。'); }
    catch (error) { setMessage(error instanceof Error ? error.message : '打开失败'); }
    finally { setBusy(false); }
  }
  function change(action: () => void) { action(); setDirty(true); refresh(); }
  const selection = editor.current?.selection || [];

  return <section className="absolute inset-0 z-30 flex flex-col bg-ink-950 p-3" aria-label="立绘手工编辑器" data-revision={revision}>
    <fieldset disabled={!ready || busy} className="flex flex-wrap items-center gap-2 text-xs">
      {([['brush', '画笔'], ['eraser', '橡皮'], ['lasso', '套索选区'], ['move', '移动'], ['crop', '裁剪框']] as const).map(([id, label]) => <button key={id} className="btn-soft" aria-pressed={tool === id} onClick={() => setTool(id)}>{label}</button>)}
      <input aria-label="画笔颜色" type="color" value={color} onChange={event => setColor(event.target.value)} />
      <label>笔宽 <input aria-label="笔宽" type="range" min="1" max="100" value={size} onChange={event => setSize(Number(event.target.value))} /> {size}</label>
      <button className="btn-soft" disabled={!editor.current?.canUndo} onClick={() => change(() => editor.current!.restore(-1))}>撤销</button>
      <button className="btn-soft" disabled={!editor.current?.canRedo} onClick={() => change(() => editor.current!.restore(1))}>重做</button>
      <button className="btn-soft" disabled={selection.length < 3} onClick={() => change(() => editor.current!.crop())}>应用裁剪</button>
      <button className="btn-soft" disabled={!selection.length} onClick={() => change(() => editor.current!.clearSelection())}>取消选区</button>
      <button className="btn-mint" onClick={() => void save()}>保存手动版本</button>
      <button className="btn-soft" onClick={() => void download()}>导出 PNG</button>
    </fieldset>
    <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
      <input aria-label="修改说明" maxLength={2000} value={note} onChange={event => setNote(event.target.value)} placeholder="修改说明" className="input-soft" />
      <select aria-label="打开立绘版本" value="" disabled={busy} onChange={event => { if (event.target.value) void switchVersion(event.target.value); }} className="input-soft">
        <option value="">打开源图或历史手动版本</option>
        <option value={source}>原始立绘</option>
        {versions.map((version, index) => <option key={version.id} value={outputUrlFromPath(version.path)}>手动版本 {index + 1} {version.note || version.created_at}</option>)}
      </select>
      <button className="btn-soft" disabled={busy} onClick={() => { if (!dirty || window.confirm('修改尚未保存，确定返回预览？')) onClose(); }}>返回预览</button>
    </div>
    <p role="status" className="py-2 text-xs text-haze-400">{busy ? '正在处理…' : message || '在原始分辨率编辑。套索限制绘制和移动，裁剪使用选区外接矩形。撤销历史最多 30 步，按像素内存限制保留。'} {dirty ? '有未保存修改' : ''}</p>
    <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto">
      <div className="relative inline-flex max-h-full max-w-full">
        <canvas ref={canvas} onPointerDown={down} onPointerMove={move} onPointerUp={event => up(event)} onPointerCancel={event => up(event, true)} className="max-h-full max-w-full touch-none object-contain" style={{ background: 'repeating-conic-gradient(#ddd 0% 25%, #fff 0% 50%) 0 / 16px 16px' }} />
        {selection.length > 1 && canvas.current && <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${canvas.current.width} ${canvas.current.height}`} preserveAspectRatio="none"><polygon points={selection.map(p => `${p.x},${p.y}`).join(' ')} fill="rgba(139,92,246,.12)" stroke="#8b5cf6" strokeWidth="1.5" vectorEffect="non-scaling-stroke" strokeDasharray="5 4" /></svg>}
      </div>
    </div>
  </section>;
}

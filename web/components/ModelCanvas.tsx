import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { Live2DPlayer } from '../lib/live2d-player';
import type { ParamMap, Model3Json } from '../types';

export interface ModelCanvasHandle {
  player: Live2DPlayer | null;
  loadModel: (url: string) => Promise<void>;
  setParameters: (params: ParamMap) => void;
  setExpression: (name: string) => void;
  getFps: () => number;
  resize: (w: number, h: number) => void;
  // Validation introspection (used by the Validate tab)
  readonly layersLoaded: number;
  readonly hasMeshGeometry: boolean;
  readonly paramsCount: number;
  readonly modelMeta: Model3Json | null;
  readonly triangleCount: number;
}

interface ModelCanvasProps {
  modelUrl?: string;
  className?: string;
  wireframe?: boolean;
  onReady?: (player: Live2DPlayer) => void;
  /** 模型本体与物理/动作/表情资源全部加载完成后触发（onReady 只代表实例就绪）。 */
  onLoaded?: () => void;
  onFrame?: () => void;
  /** 模型加载失败时把原因交给调用方展示，不再静默留一张空白画布。 */
  onError?: (message: string) => void;
}

const ModelCanvas = forwardRef<ModelCanvasHandle, ModelCanvasProps>(function ModelCanvas(
  { modelUrl, className = '', wireframe = false, onReady, onLoaded, onFrame, onError },
  ref,
) {
  const containerRef = useRef<HTMLDivElement>(null);
  const playerRef = useRef<Live2DPlayer | null>(null);
  const [loading, setLoading] = useState(false);
  const onReadyRef = useRef(onReady);
  const onLoadedRef = useRef(onLoaded);
  const onFrameRef = useRef(onFrame);
  const onErrorRef = useRef(onError);
  onReadyRef.current = onReady;
  onLoadedRef.current = onLoaded;
  onErrorRef.current = onError;
  onFrameRef.current = onFrame;

  useImperativeHandle(ref, () => ({
    get player() {
      return playerRef.current;
    },
    async loadModel(url: string) {
      if (!playerRef.current) return;
      await playerRef.current.loadModel(url);
      playerRef.current.start();
    },
    setParameters(params: ParamMap) {
      playerRef.current?.setParameters(params);
    },
    setExpression(name: string) {
      playerRef.current?.setExpression(name);
    },
    getFps() {
      return playerRef.current?.fps ?? 0;
    },
    resize(w: number, h: number) {
      playerRef.current?.resize(w, h);
    },
    // Validation introspection getters
    get layersLoaded() {
      return playerRef.current?.layersLoaded ?? 0;
    },
    get hasMeshGeometry() {
      return playerRef.current?.hasMeshGeometry ?? false;
    },
    get paramsCount() {
      return playerRef.current?.paramsCount ?? 0;
    },
    get modelMeta() {
      return playerRef.current?.modelMeta ?? null;
    },
    get triangleCount() {
      return playerRef.current?.triangleCount ?? 0;
    },
  }));

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    // 画布由播放器自己创建并持有：React 严格模式/热重载会把挂载效应跑两遍，
    // 复用同一个 <canvas> 时第二个 Pixi 渲染器拿到的是已被销毁的 WebGL 上下文
    // （报 checkMaxIfStatementsInShader(0)），预览就永久空白。
    const canvas = document.createElement('canvas');
    canvas.className = 'w-full h-full block';
    container.appendChild(canvas);
    const player = new Live2DPlayer(canvas, {
      backgroundAlpha: 0,
      autoStart: false,
    });
    playerRef.current = player;
    player.onRuntimeError(message => onErrorRef.current?.(message));
    player.setWireframe(wireframe);
    if (onFrameRef.current) {
      player.onFrame(onFrameRef.current);
    }
    onReadyRef.current?.(player);

    return () => {
      player.destroy();
      canvas.remove();
      playerRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!modelUrl || !playerRef.current) return;
    let cancelled = false;
    setLoading(true);
    playerRef.current
      .loadModel(modelUrl)
      .then(() => {
        if (!cancelled) {
          setLoading(false);
          playerRef.current?.start();
          onLoadedRef.current?.();
        }
      })
      .catch((err) => {
        if (cancelled) return;
        setLoading(false);
        onErrorRef.current?.(err instanceof Error ? err.message : '模型加载失败');
      });
    return () => {
      cancelled = true;
    };
  }, [modelUrl]);

  useEffect(() => {
    playerRef.current?.setWireframe(wireframe);
  }, [wireframe]);

  useEffect(() => {
    if (!containerRef.current || !playerRef.current) return;
    const ro = new ResizeObserver(() => {
      if (!containerRef.current || !playerRef.current) return;
      const r = containerRef.current.getBoundingClientRect();
      playerRef.current.resize(Math.floor(r.width), Math.floor(r.height));
    });
    ro.observe(containerRef.current);
    return () => ro.disconnect();
  }, []);

  return (
    <div
      ref={containerRef}
      className={`relative w-full h-full ${className}`}
      style={{
        backgroundImage:
          wireframe
            ? 'linear-gradient(rgba(139,92,246,0.08) 1px, transparent 1px), linear-gradient(90deg, rgba(139,92,246,0.08) 1px, transparent 1px)'
            : undefined,
        backgroundSize: wireframe ? '40px 40px' : undefined,
      }}
    >
      {/* 画布由播放器在挂载效应里创建并插入（见上方注释），React 不持有它。 */}
      {loading && <div role="status" className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center bg-[#141529]/70">
        <span className="rounded-xl border border-violet-400/20 bg-[#202038] px-4 py-3 text-xs text-violet-100">
          正在读取模型并启动渲染器…
        </span>
      </div>}
    </div>
  );
});

export default ModelCanvas;

import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import dynamic from 'next/dynamic';
import type { Live2DPlayer } from '../../lib/live2d-player';
import { defaultPetSettings, desktopInvoke, followPet, stepPet, type PetSettings, type PetSurface } from '../../lib/pet-runtime';
const ModelCanvas = dynamic(() => import('../ModelCanvas'), { ssr: false });
interface Cursor { x: number; y: number; width: number; height: number; windowX: number; windowY: number; left: number; top: number; right: number; bottom: number }
export default function PetRuntime({ model }: { model: string }) {
  const canvas = useRef<Live2DPlayer|null>(null);
  const host = useRef<HTMLDivElement>(null);
  const [mounted, setMounted] = useState(false);
  const [error, setError] = useState('');
  const cursor = useRef<Cursor | null>(null);
  const settings = useRef<PetSettings>(defaultPetSettings);
  const dragging = useRef(false);
  const velocity = useRef({ vx: 0, vy: 0 });
  const previous = useRef<{ x: number; y: number; time: number } | null>(null);
  const hit = useRef(true);
  const pointerStart = useRef<{ x: number; y: number } | null>(null);
  const jumpFloor = useRef<number | null>(null);
  useEffect(() => {
    setMounted(true);
    const bodyBackground = document.body.style.background;
    const htmlBackground = document.documentElement.style.background;
    document.body.style.background = 'transparent';
    document.documentElement.style.background = 'transparent';
    const load = () => { try { settings.current = { ...defaultPetSettings, ...JSON.parse(localStorage.getItem('pet-settings') || '{}') }; } catch { settings.current = defaultPetSettings; } };
    load(); window.addEventListener('storage', load);
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let pass = false;
    let surfaces: PetSurface[] = [];
    let surfacesAt = -Infinity;
    const poll = async () => {
      try {
        const point = await desktopInvoke<Cursor>('pet_cursor');
        if (stopped) return;
        cursor.current = point;
        const now = performance.now();
        const dt = previous.current ? Math.min(.05, (now - previous.current.time) / 1000) : .04;
        if (settings.current.windowDock && now - surfacesAt > 250) {
          surfacesAt = now;
          try { surfaces = await desktopInvoke<PetSurface[]>('pet_surfaces'); }
          catch (e) { surfaces = []; if (!stopped) setError(String(e)); }
          if (stopped) return;
        }
        if (dragging.current && previous.current) {
          const dt = Math.max(.01, (now - previous.current.time) / 1000);
          velocity.current = { vx: (point.windowX - previous.current.x) / dt, vy: (point.windowY - previous.current.y) / dt };
        }
        previous.current = { x: point.windowX, y: point.windowY, time: now };
        if (!dragging.current && (settings.current.followMouse || settings.current.gravity || settings.current.windowDock || jumpFloor.current !== null)) {
          const state = { x: point.windowX, y: point.windowY, ...velocity.current };
          const jumping = jumpFloor.current !== null;
          const bounds = jumping && !settings.current.gravity && !settings.current.windowDock ? { ...point, bottom: Math.min(point.bottom, jumpFloor.current!) } : point;
          const next = settings.current.followMouse && !jumping
            ? followPet(state, dt, point, point)
            : stepPet(state, dt, bounds, settings.current.windowDock ? { width: point.width, height: point.height, surfaces } : undefined);
          velocity.current = next;
          if (jumping && state.vy >= 0 && (next.vy <= 0 || next.y >= bounds.bottom)) {
            jumpFloor.current = null;
            if (!settings.current.gravity) velocity.current = { vx: 0, vy: 0 };
          }
          if (Math.round(next.x) !== point.windowX || Math.round(next.y) !== point.windowY) await desktopInvoke('pet_move', { x: Math.round(next.x), y: Math.round(next.y) });
        }
        const ignore = settings.current.passThrough && !dragging.current && !hit.current;
        if (ignore !== pass) { await desktopInvoke('pet_passthrough', { enabled: ignore }); pass = ignore; }
        if (settings.current.tracking) {
          const rect = host.current?.getBoundingClientRect();
          if (rect) canvas.current?.setGazePoint(
            rect.left + point.x / Math.max(1, point.width) * rect.width,
            rect.top + point.y / Math.max(1, point.height) * rect.height);
        } else canvas.current?.clearGazeTarget();
      } catch (e) { if (!stopped) setError(String(e)); }
      if (!stopped) timer = setTimeout(() => void poll(), 40);
    };
    void poll();
    const release = () => { dragging.current = false; pointerStart.current = null; };
    window.addEventListener('pointerup', release); window.addEventListener('blur', release);
    return () => {
      stopped = true; clearTimeout(timer); window.removeEventListener('storage', load);
      window.removeEventListener('pointerup', release); window.removeEventListener('blur', release);
      document.body.style.background = bodyBackground; document.documentElement.style.background = htmlBackground;
    };
  }, []);
  const sample = () => {
    const p = cursor.current;
    const el = host.current?.querySelector('canvas');
    if (!p || !el) return;
    if (p.x < 0 || p.y < 0 || p.x >= p.width || p.y >= p.height) { hit.current = false; return; }
    const rect = el.getBoundingClientRect();
    hit.current = Boolean(canvas.current?.hitTestPoint(
      rect.left + p.x / p.width * rect.width, rect.top + p.y / p.height * rect.height));
  };
  if (!mounted) return null;
  return createPortal(<div ref={host} style={{ position: 'fixed', inset: 0, zIndex: 2147483647, background: 'transparent', userSelect: 'none' }}
    onPointerDown={e => {
      if (e.button !== 0) return;
      pointerStart.current = { x: e.clientX, y: e.clientY };
      e.currentTarget.setPointerCapture(e.pointerId);
    }}
    onPointerMove={e => {
      const start = pointerStart.current;
      if (!start || dragging.current || Math.hypot(e.clientX - start.x, e.clientY - start.y) < 5) return;
      pointerStart.current = null;
      e.currentTarget.releasePointerCapture(e.pointerId);
      dragging.current = true; jumpFloor.current = null; velocity.current = { vx: 0, vy: 0 };
      void desktopInvoke('pet_drag').catch(e => { dragging.current = false; setError(String(e)); });
    }}
    onPointerCancel={() => { pointerStart.current = null; dragging.current = false; }}
    onDoubleClick={e => {
      const point = cursor.current;
      if (point) { dragging.current = false; jumpFloor.current = point.windowY; velocity.current = { vx: 0, vy: -480 }; }
      if (!settings.current.touch) return;
      const part = canvas.current?.hitTestPoint(e.clientX, e.clientY)?.part;
      if (!part) return;
      const head = /head|hair|face|eye|brow|ear/i.test(part);
      canvas.current?.setInputSource('touch',
        head ? { ParamAngleZ: -15, ParamEyeLOpen: .35, ParamEyeROpen: .35 } : { ParamBodyAngleZ: 10, ParamMouthOpenY: .7 },
        { priority: 80, ttl: 0.4, fadeIn: 0.1, fadeOut: 0.35 });
    }}>
    <style>{`body > #__next { visibility: hidden !important; }`}</style>
    <ModelCanvas onReady={player=>{canvas.current=player;}} modelUrl={model} onFrame={sample} onLoaded={() => { canvas.current?.setIdle(true); }} onError={setError} />
    {error && <div role="alert" style={{ position: 'absolute', bottom: 0, background: '#221d2b', color: 'white', padding: 8 }}>{error}</div>}
  </div>, document.body);
}

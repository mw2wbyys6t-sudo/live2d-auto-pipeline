export interface PetSettings { tracking: boolean; touch: boolean; gravity: boolean; passThrough: boolean; followMouse: boolean; windowDock: boolean }
export const defaultPetSettings: PetSettings = { tracking: true, touch: true, gravity: false, passThrough: true, followMouse: false, windowDock: false };
export interface PetSurface { left: number; right: number; top: number }
export function followPet(s: { x: number; y: number; vx: number; vy: number }, seconds: number, b: { left: number; top: number; right: number; bottom: number }, cursor: { x: number; y: number; width: number; height: number }) {
  const dx = cursor.x - cursor.width / 2;
  const dy = cursor.y - cursor.height / 2;
  const distance = Math.hypot(dx, dy);
  const ratio = distance > 24 ? Math.min(300 * Math.max(0, Math.min(seconds, .05)), distance - 24) / distance : 0;
  return { x: Math.max(b.left, Math.min(b.right, s.x + dx * ratio)), y: Math.max(b.top, Math.min(b.bottom, s.y + dy * ratio)), vx: 0, vy: 0 };
}
export interface PetManifest { schema_version: 1; name: string; model: string; settings: PetSettings }
export function safeAssetPath(path: string): string {
  if (!path || /[\\:#?\u0000-\u001f]/.test(path) || path.startsWith('/') || path.split('/').some(p => p === '..' || p === '.' || !p)) throw new Error(`模型资源路径不安全 ${path}`);
  return path;
}
export function stepPet(s: { x: number; y: number; vx: number; vy: number }, seconds: number, b: { left: number; top: number; right: number; bottom: number }, dock?: { width: number; height: number; surfaces: PetSurface[] }) {
  const dt = Math.max(0, Math.min(seconds, .05));
  let { x, y, vx, vy } = s;
  vy += 1000 * dt; x += vx * dt; y += vy * dt;
  if (x < b.left || x > b.right) { x = Math.max(b.left, Math.min(b.right, x)); vx *= -.65; }
  if (y < b.top) { y = b.top; vy = Math.abs(vy); }
  if (dock && vy >= 0) {
    const landing = dock.surfaces.filter(surface => x + dock.width > surface.left && x < surface.right && s.y + dock.height <= surface.top + 1 && y + dock.height >= surface.top && surface.top - dock.height >= b.top && surface.top - dock.height <= b.bottom).sort((a, b) => a.top - b.top)[0];
    if (landing) { y = landing.top - dock.height; vy = 0; vx = 0; }
  }
  if (y >= b.bottom) { y = b.bottom; vy = Math.abs(vy) < 50 ? 0 : -Math.abs(vy) * .5; vx *= .9; }
  return { x, y, vx, vy };
}
export function desktopInvoke<T>(command: string, args: Record<string, unknown> = {}): Promise<T> {
  const bridge = (window as unknown as { __TAURI__?: { core?: { invoke: <R>(c: string, a: Record<string, unknown>) => Promise<R> } } }).__TAURI__;
  if (!bridge?.core) return Promise.reject(new Error('此操作需要从 Tauri 桌面应用打开'));
  return bridge.core.invoke<T>(command, args);
}
export function hasDesktopBridge() { return typeof window !== 'undefined' && Boolean((window as unknown as { __TAURI__?: unknown }).__TAURI__); }

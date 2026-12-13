import type { ParameterBounds } from './live2d-params';

export type DebugTarget = { kind: 'layer' | 'parameter'; id: string } | { kind: 'keyframe'; id: string; time: number };
export interface DebugCheck {
  id: string;
  label: string;
  status: 'pass' | 'warning' | 'error' | 'unknown';
  detail: string;
  target?: DebugTarget;
}
export interface DebugSnapshot {
  modelUrl: string;
  active: boolean;
  loaded: boolean;
  hasMesh: boolean;
  params: Record<string, number>;
  bounds: Map<string, ParameterBounds>;
  layers: { id: string; name: string; width: number; height: number; opacity: number; isGroup: boolean }[];
  physicsLoaded: boolean;
  motionCount: number;
}

export function buildDebugChecks(s: DebugSnapshot): DebugCheck[] {
  const checks: DebugCheck[] = [
    { id: 'model', label: '浏览器模型载入', status: s.active && s.loaded ? 'pass' : 'unknown', detail: !s.modelUrl ? '尚未指定模型' : s.loaded && s.active ? '播放器已读取模型元数据' : '等待活动播放器完成加载' },
    { id: 'mesh', label: '网格几何', status: !s.loaded ? 'unknown' : s.hasMesh ? 'pass' : 'warning', detail: s.hasMesh ? '播放器提供真实网格' : '未确认网格几何' },
    { id: 'physics', label: '物理文件', status: s.loaded && s.physicsLoaded ? 'pass' : 'unknown', detail: s.physicsLoaded ? '浏览器已加载物理文件，摆动质量仍需观察' : '未加载，不判定物理效果' },
    { id: 'motions', label: '动作文件', status: s.loaded && s.motionCount > 0 ? 'pass' : 'unknown', detail: `${s.motionCount} 个动作，关键帧编辑需时间轴定位接口` },
    { id: 'external-host', label: '外部宿主验收', status: 'unknown', detail: '本面板仅检查浏览器预览，未执行 Cubism / VTube Studio 验收' },
    { id: 'visual', label: '视觉、口型延迟与色彩', status: 'unknown', detail: '未接入测量，需人工或专用工具验证' },
  ];
  if (s.loaded) for (const [id, value] of Object.entries(s.params)) {
    const bounds = s.bounds.get(id);
    if (!Number.isFinite(value) || (bounds && (value < bounds.min || value > bounds.max))) {
      checks.push({ id: `param-${id}`, label: id, status: 'error', detail: `参数值 ${value}${bounds ? `，允许范围 ${bounds.min}～${bounds.max}` : ' 不是有限数值'}`, target: { kind: 'parameter', id } });
    }
  }
  for (const layer of s.layers) {
    if ((!layer.isGroup && (!Number.isFinite(layer.width) || !Number.isFinite(layer.height) || layer.width <= 0 || layer.height <= 0)) || !Number.isFinite(layer.opacity) || layer.opacity < 0 || layer.opacity > 1) {
      checks.push({ id: `layer-${layer.id}`, label: layer.name, status: 'error', detail: '图层尺寸或透明度无效', target: { kind: 'layer', id: layer.id } });
    }
  }
  return checks;
}

export function mouseDebugParams(x: number, y: number, bounds: Map<string, ParameterBounds>, ids: string[]): Record<string, number> {
  const raw: Record<string, number> = {
    ParamEyeBallX: Math.max(-1, Math.min(1, x)),
    ParamEyeBallY: Math.max(-1, Math.min(1, -y)),
    ParamAngleX: Math.max(-30, Math.min(30, x * 20)),
    ParamAngleY: Math.max(-30, Math.min(30, -y * 20)),
  };
  const next: Record<string, number> = {};
  for (const id of ids) if (id in raw) {
    const b = bounds.get(id);
    next[id] = b ? Math.min(b.max, Math.max(b.min, raw[id])) : raw[id];
  }
  return next;
}

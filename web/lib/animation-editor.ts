import { parseCurve, type MotionPoint } from './live2d-motion';

export interface Frame {
  time: number;
  value: number;
  /** 从上一帧到此帧的段类型。 */
  type: number;
  handles?: MotionPoint[];
}
export interface Track { id: string; frames: Frame[] }
export interface Clip {
  duration: number;
  loop: boolean;
  tracks: Track[];
  source?: MotionDocument;
}
interface MotionDocument {
  Version?: number;
  Meta: { Duration: number; Loop?: boolean; AreBeziersRestricted?: boolean; Fps?: number };
  Curves: { Target: string; Id: string; Segments: number[] }[];
  UserData?: { Time: number; Value: string }[];
}

export function editFrame(track: Track, index: number, frame?: Frame): Track {
  const frames = track.frames.slice();
  if (index >= 0) frames.splice(index, 1);
  if (frame) {
    if (!Number.isFinite(frame.time) || frame.time < 0 || !Number.isFinite(frame.value)) throw Error('时间或值无效');
    if (frames.some(f => f.time === frame.time)) throw Error('此处已有关键帧');
    frames.push(frame);
    frames.sort((a, b) => a.time - b.time);
  }
  // 只重建端点发生变化的贝塞尔段，保留其它导入手柄。
  const previous = new Map(track.frames.map((f, i) => [f, track.frames[i - 1]]));
  return { ...track, frames: frames.map((f, i) => {
    if (!i) return { time: f.time, value: f.value, type: 0 };
    if (f !== frame && previous.get(f) === frames[i - 1]) return f;
    return { ...f, handles: undefined };
  }) };
}

export function readClip(text: string): Clip {
  const source: MotionDocument = JSON.parse(text.replace(/^\uFEFF/, ''));
  const duration = source?.Meta?.Duration;
  if ((source?.Version ?? 3) !== 3 || !Number.isFinite(duration) || duration <= 0 || !Array.isArray(source.Curves)) {
    throw Error('需要有效的 motion3.json 和正数时长');
  }
  const ids = new Set<string>();
  const tracks: Track[] = [];
  for (const { Target, Id, Segments } of source.Curves) {
    if (typeof Id !== 'string' || !Id.trim() || Id in Object.prototype || !Array.isArray(Segments) || !Segments.every(Number.isFinite)) {
      throw Error('曲线 ID 或数据无效');
    }
    const curve = parseCurve(Id, Segments);
    if (curve.start[0] < 0 || curve.duration > duration + 1e-5 || curve.segments.some(s => s.endTime <= s.start[0])) {
      throw Error(`${Id} 时间越界或未严格递增`);
    }
    if (Target !== 'Parameter') continue;
    if (ids.has(Id)) throw Error(`重复轨道 ${Id}`);
    ids.add(Id);
    const frames: Frame[] = [{ time: curve.start[0], value: curve.start[1], type: 0 }];
    for (const s of curve.segments) {
      const [time, value] = s.points[s.points.length - 1];
      frames.push({ time, value, type: s.type, handles: s.type === 1 ? s.points.slice(0, 2) : undefined });
    }
    tracks.push({ id: Id, frames });
  }
  if (!tracks.length) throw Error('文件没有参数轨道');
  return { duration, loop: source.Meta.Loop !== false, tracks, source };
}

export function encodeClip({ source, tracks, duration, loop }: Clip, draft = false) {
  if (!Number.isFinite(duration) || duration <= 0) throw Error('时长必须大于零');
  if (!tracks.length) throw Error('请先添加参数轨道');
  const originals = new Map(source?.Curves.filter(c => c.Target === 'Parameter').map(c => [c.Id, c]));
  const others = source?.Curves.filter(c => c.Target !== 'Parameter') ?? [];
  const Curves = tracks.map(({ id, frames }) => {
    const first = frames[0];
    const Segments = [first.time, first.value];
    if (!draft && first.time > 0) Segments.unshift(0, first.value, 0);
    for (let i = 1; i < frames.length; i++) {
      const a = frames[i - 1], b = frames[i];
      Segments.push(b.type);
      if (b.type === 1) {
        const dt = (b.time - a.time) / 3;
        const handles = b.handles ?? [[a.time + dt, a.value], [b.time - dt, b.value]];
        for (const [x, y] of handles) Segments.push(x, y);
      }
      Segments.push(b.time, b.value);
    }
    const last = frames[frames.length - 1];
    if (!draft && last.time < duration) Segments.push(0, duration, last.value);
    return { ...originals.get(id), Target: 'Parameter', Id: id, Segments };
  });
  // Cubism 按 Model、Parameter、PartOpacity 顺序遍历。
  Curves.unshift(...others.filter(c => c.Target === 'Model'));
  Curves.push(...others.filter(c => c.Target !== 'Model'));
  let TotalSegmentCount = 0, TotalPointCount = Curves.length;
  for (const curve of Curves) {
    const parsed = parseCurve(curve.Id, curve.Segments);
    if (parsed.duration > duration + 1e-5) throw Error('时长不能短于最后一帧');
    TotalSegmentCount += parsed.segments.length;
    for (const s of parsed.segments) TotalPointCount += s.points.length;
  }
  const UserData = source?.UserData ?? [];
  if (UserData.some(event => event.Time > duration)) throw Error('时长不能短于最后一个事件');
  return { ...source, Version: 3, Meta: {
    Fps: 30, AreBeziersRestricted: false, ...(source ? source.Meta : { FadeInTime: 0, FadeOutTime: 0 }),
    Duration: duration, Loop: loop, CurveCount: Curves.length, TotalSegmentCount, TotalPointCount,
    UserDataCount: UserData.length, TotalUserDataSize: UserData.reduce((n, e) => n + new TextEncoder().encode(e.Value).length, 0),
  }, Curves, UserData };
}

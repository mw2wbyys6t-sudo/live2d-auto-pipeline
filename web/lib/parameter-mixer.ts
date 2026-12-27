import type { ParameterDef } from '../types';

export type InputBlend = 'replace' | 'add' | 'multiply';
export interface InputOptions {
  priority?: number;
  weight?: number;
  blend?: InputBlend;
  ttl?: number;
  fadeIn?: number;
  fadeOut?: number;
  mask?: readonly string[];
}
interface Source {
  values: Map<string, number>;
  priority: number;
  weight: number;
  blend: InputBlend;
  started: number;
  expires: number;
  fadeIn: number;
  fadeOut: number;
}
export interface MixerDiagnostics {
  sources: string[];
  conflicts: Array<{ parameter: string; sources: string[]; priority: number }>;
  rejectedValues: number;
}
const unit = (x: number) => Math.max(0, Math.min(1, x));

/** Per-frame input arbitration. All values are rebuilt from the unmodified base. */
export class ParameterMixer {
  private definitions = new Map<string, ParameterDef>();
  private sources = new Map<string, Source>();
  private rejectedValues = 0;
  diagnostics: MixerDiagnostics = { sources: [], conflicts: [], rejectedValues: 0 };

  configure(definitions: readonly ParameterDef[]) {
    this.clear();
    this.definitions = new Map(definitions.map(p => [p.id, p]));
  }

  publish(name: string, values: Record<string, number>, now: number, options: InputOptions = {}) {
    if (!/^[a-zA-Z0-9_.-]{1,64}$/.test(name) || !Number.isFinite(now)) throw new Error('无效的参数输入源');
    if (!this.sources.has(name) && this.sources.size >= 32) throw new Error('参数输入源数量超过限制');
    const filtered = new Map<string, number>();
    const mask = options.mask ? new Set(options.mask) : null;
    for (const [id, value] of Object.entries(values)) {
      if (!this.definitions.has(id) || (mask && !mask.has(id))) continue;
      if (!Number.isFinite(value)) { this.rejectedValues++; continue; }
      filtered.set(id, value);
    }
    const old = this.sources.get(name);
    const ttl = options.ttl ?? 0.4;
    if (!(ttl >= 0) || !Number.isFinite(options.weight ?? 1) ||
        !Number.isFinite(options.priority ?? 50) ||
        !Number.isFinite(options.fadeIn ?? 0.08) || !Number.isFinite(options.fadeOut ?? 0.16) ||
        !['replace', 'add', 'multiply'].includes(options.blend ?? 'replace')) throw new Error('无效的输入源配置');
    this.sources.set(name, {
      values: filtered, priority: options.priority ?? 50,
      weight: unit(options.weight ?? 1), blend: options.blend ?? 'replace',
      started: old && now <= old.expires + old.fadeOut ? old.started : now,
      expires: ttl === Infinity ? Infinity : now + ttl,
      fadeIn: Math.max(0, options.fadeIn ?? 0.08),
      fadeOut: Math.max(0, options.fadeOut ?? 0.16),
    });
  }

  release(name: string, now: number) {
    const source = this.sources.get(name);
    if (source) source.expires = Math.min(source.expires, now);
  }

  clear() {
    this.sources.clear();
    this.diagnostics = { sources: [], conflicts: [], rejectedValues: this.rejectedValues };
  }

  controls(id: string, now: number): boolean {
    for (const source of this.sources.values()) {
      if (source.weight > 0 && source.values.has(id) && now < source.expires + source.fadeOut) return true;
    }
    return false;
  }

  sample(base: ReadonlyMap<string, number>, now: number, excluded: ReadonlySet<string> = new Set()): Map<string, number> {
    const active: Array<{ name: string; source: Source; weight: number }> = [];
    for (const [name, source] of this.sources) {
      const fadeIn = source.fadeIn ? unit((now - source.started) / source.fadeIn) : 1;
      const fadeOut = now <= source.expires ? 1 : source.fadeOut ? unit(1 - (now - source.expires) / source.fadeOut) : 0;
      if (!fadeOut) { this.sources.delete(name); continue; }
      if (source.weight * fadeIn * fadeOut > 0)
        active.push({ name, source, weight: source.weight * fadeIn * fadeOut });
    }
    active.sort((a, b) => a.source.priority - b.source.priority || a.name.localeCompare(b.name));
    const values = new Map<string, number>();
    const conflicts: MixerDiagnostics['conflicts'] = [];
    const ids = new Set(active.flatMap(a => [...a.source.values.keys()]));
    for (const id of ids) {
      if (excluded.has(id)) continue;
      const def = this.definitions.get(id)!;
      let value = base.get(id) ?? def.default;
      const levels = new Map<number, typeof active>();
      for (const a of active) {
        if (!a.source.values.has(id)) continue;
        const level = levels.get(a.source.priority) ?? [];
        level.push(a); levels.set(a.source.priority, level);
      }
      for (const [priority, entries] of levels) {
        const replace = entries.filter(e => e.source.blend === 'replace');
        const total = replace.reduce((n, e) => n + e.weight, 0);
        if (total > 0) {
          const target = replace.reduce((n, e) => n + e.weight * e.source.values.get(id)!, 0) / total;
          value += (target - value) * Math.min(1, total);
        }
        if (replace.length > 1) conflicts.push({ parameter: id, sources: replace.map(e => e.name), priority });
        for (const e of entries) {
          if (e.source.blend === 'add') value += e.source.values.get(id)! * e.weight;
          if (e.source.blend === 'multiply') value *= 1 + (e.source.values.get(id)! - 1) * e.weight;
        }
      }
      values.set(id, Math.max(def.min, Math.min(def.max, value)));
    }
    this.diagnostics = { sources: active.map(a => a.name), conflicts, rejectedValues: this.rejectedValues };
    return values;
  }
}

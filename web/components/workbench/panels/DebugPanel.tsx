import { useCallback, useEffect, useRef, useState } from 'react';
import { useWorkbench } from '../../../lib/workbench-context';
import { usePreviewRuntime } from '../../../lib/preview-runtime';
import { apiClient } from '../../../lib/api-client';
import { clampToBounds, resolveBounds, resolveParameters } from '../../../lib/live2d-params';
import { buildDebugChecks, mouseDebugParams, type DebugCheck, type DebugTarget } from '../../../lib/debug-checks';
import ParameterSlider from '../../ParameterSlider';

export interface DebugPanelProps {
  active?: boolean;
  onLocate?: (target: DebugTarget) => void;
  issues?: DebugCheck[];
}

type InputSource = 'manual' | 'mouse' | 'tracking';
const STATUS = { pass: '通过', warning: '提示', error: '错误', unknown: '未测' };

export function useDebugChecks() {
  const rt = usePreviewRuntime();
  const { layers } = useWorkbench();
  const player = rt.playerRef.current;
  return buildDebugChecks({ modelUrl: rt.modelUrl, active: rt.active,
    loaded: !!player?.modelMeta && player.layersLoaded > 0, hasMesh: player?.hasMeshGeometry ?? false,
    params: rt.params, bounds: resolveBounds(player?.modelMeta), layers,
    physicsLoaded: rt.physicsLoaded, motionCount: rt.motionCount });
}

export default function DebugPanel({ active = true, onLocate, issues = [] }: DebugPanelProps) {
  const rt = usePreviewRuntime();
  const wb = useWorkbench();
  const localChecks = useDebugChecks();
  const [environment, setEnvironment] = useState<DebugCheck[]>([]);
  const [checking, setChecking] = useState(false);
  const [source, setSource] = useState<InputSource>('manual');
  const [switching, setSwitching] = useState(false);
  const [selectedParam, setSelectedParam] = useState('');
  const [logs, setLogs] = useState<{ at: string; level: string; text: string }[]>([]);
  const runtime = useRef(rt);
  runtime.current = rt;
  const session = useRef(0);
  const paramElements = useRef(new Map<string, HTMLDivElement>());
  const parameters = resolveParameters(rt.playerRef.current?.modelMeta);
  const bounds = resolveBounds(rt.playerRef.current?.modelMeta);
  const append = useCallback((level: string, text: string) => {
    setLogs((prev) => [...prev.slice(-99), { at: new Date().toLocaleTimeString(), level, text }]);
  }, []);

  useEffect(() => {
    if (!active) return;
    append('信息', '调试已激活，日志仅保留当前面板最近 100 条事件');
    const fail = (e: ErrorEvent) => append('错误', e.message || '浏览器运行错误');
    const reject = (e: PromiseRejectionEvent) => append('错误', e.reason instanceof Error ? e.reason.message : '异步任务失败');
    window.addEventListener('error', fail);
    window.addEventListener('unhandledrejection', reject);
    return () => {
      window.removeEventListener('error', fail);
      window.removeEventListener('unhandledrejection', reject);
    };
  }, [active, append]);

  useEffect(() => {
    if (active && rt.error) append('错误', rt.error);
  }, [active, rt.error, append]);
  useEffect(() => {
    if (active) append('信息', rt.modelUrl ? '预览模型资源发生变化' : '未选择预览模型');
    setEnvironment([]);
    setSelectedParam('');
  }, [active, rt.modelUrl, append]);
  useEffect(() => {
    if (!active) return;
    const state = runtime.current;
    state.stopInputs();
    state.setIdle(false);
    state.playerRef.current?.clearParameterHolds();
    setSource('manual');
    return () => {
      session.current++;
      runtime.current.stopInputs();
      runtime.current.playerRef.current?.clearParameterHolds();
      runtime.current.setIdle(state.idle);
    };
  }, [active]);

  useEffect(() => {
    if (!active) return;
    const move = (event: PointerEvent) => {
      if (!(event.target instanceof Element)) return;
      const frame = event.target.closest('.stage-frame');
      if (!frame) return;
      event.stopPropagation();
      const state = runtime.current;
      if (source !== 'mouse' || state.trackingOn || state.micOn) return;
      const rect = frame.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const player = state.playerRef.current;
      const values = mouseDebugParams((event.clientX - rect.left) / rect.width * 2 - 1,
        (event.clientY - rect.top) / rect.height * 2 - 1, resolveBounds(player?.modelMeta),
        Object.keys(player?.getAllParameters() ?? {}));
      player?.setParameters(values);
      state.publishParams(values);
    };
    document.addEventListener('pointermove', move, true);
    return () => document.removeEventListener('pointermove', move, true);
  }, [active, source]);

  const changeSource = async (next: InputSource) => {
    if (next === source && (next !== 'tracking' || rt.trackingOn)) return;
    const token = ++session.current;
    setSwitching(true);
    rt.stopInputs();
    rt.playerRef.current?.clearParameterHolds();
    rt.setIdle(false);
    setSource(next);
    append('信息', `输入源切换为${next === 'manual' ? '手动' : next === 'mouse' ? '鼠标' : '面捕'}，已停止其他设备输入`);
    try {
      if (next === 'tracking') {
        // toggleTracking 使用渲染时状态，正在采集时停止后不能再次调用旧闭包。
        if (rt.trackingOn) {
          setSource('manual');
          append('提示', '面捕已停止，请重新选择面捕启动');
        } else await rt.toggleTracking();
      }
    } catch (error) {
      append('错误', error instanceof Error ? error.message : '输入切换失败');
      setSource('manual');
    } finally {
      if (token === session.current) setSwitching(false);
    }
  };

  const inspect = async () => {
    setChecking(true);
    append('信息', '开始后端环境检查');
    try {
      const report = await apiClient.getDiagnostics();
      const rows: DebugCheck[] = report ? report.checks.map((c) => ({ id: `env-${c.key}`, label: c.label,
        status: c.ok ? 'pass' : 'error', detail: [c.detail, ...(c.issues ?? [])].filter(Boolean).join('；') }))
        : [{ id: 'env-request', label: '环境检查请求', status: 'unknown', detail: '接口未返回报告，可能连接失败或超时，原因未由接口公开' }];
      setEnvironment(rows);
      append(report ? '信息' : '错误', report ? `环境检查返回 ${rows.length} 项` : '环境检查失败，结果未知');
    } catch (error) {
      append('错误', error instanceof Error ? error.message : '检查失败');
    } finally { setChecking(false); }
  };

  const locate = (target: DebugTarget) => {
    if (target.kind === 'layer') {
      wb.setSelectedLayerId(target.id);
      wb.setInspector('layers');
    }
    if (target.kind === 'parameter') {
      setSelectedParam(target.id);
      wb.setInspector('params');
      const element = paramElements.current.get(target.id);
      element?.scrollIntoView({ block: 'nearest' });
      element?.focus();
    }
    onLocate?.(target);
    append('信息', `定位${target.kind === 'layer' ? '图层' : target.kind === 'parameter' ? '参数' : '关键帧'} ${target.id}${target.kind === 'keyframe' ? ` @ ${target.time}s` : ''}`);
  };
  const checks = [...localChecks, ...environment, ...issues];
  const errors = [rt.error, wb.layersError, wb.segmentation.error, wb.exportState.error, wb.generation.error].filter(Boolean);

  return (
    <section className="space-y-3 text-[11px]" aria-label="调试面板">
      <fieldset disabled={!active || switching || !rt.active || !rt.playerRef.current?.modelMeta}>
        <legend className="section-label mb-1">输入源</legend>
        <div className="flex gap-1">
          {(['manual', 'mouse', 'tracking'] as const).map((value) => <button key={value} type="button"
            aria-pressed={source === value} className={`btn-ghost px-2 py-1 disabled:opacity-50 ${source === value ? 'bg-iris-500/10 text-iris-700' : ''}`}
            onClick={() => void changeSource(value)}>{value === 'manual' ? '手动' : value === 'mouse' ? '鼠标' : '面捕'}</button>)}
        </div>
      </fieldset>
      <p className="text-haze-500" role="status">{switching ? '正在切换输入…' : source === 'tracking' ? (rt.trackingOn ? '面捕采集中' : '面捕未启动成功或已停止，请查看设备与错误') : source === 'mouse' ? '在现有预览画布内移动鼠标' : '使用下方参数滑杆手动驱动'}。调试期间关闭程序化待机。</p>
      <button type="button" className="btn-ghost w-full py-1" disabled={checking || !active} onClick={() => void inspect()}>{checking ? '环境检查中…' : '运行环境检查'}</button>
      <ul className="space-y-2" aria-label="真实检查结果">
        {checks.map((check) => <li key={check.id} className="rounded border border-black/[0.06] p-1.5">
          <div className="flex justify-between gap-1"><span>{check.label}</span><span className={check.status === 'error' ? 'text-rose-600' : check.status === 'pass' ? 'text-mint-600' : 'text-haze-500'}>{STATUS[check.status]}</span></div>
          <p className="break-words text-[10px] text-haze-500">{check.detail}</p>
          {check.target && <button type="button" className="text-iris-700 disabled:opacity-50" disabled={check.target.kind === 'keyframe' && !onLocate} onClick={() => locate(check.target!)}>定位{check.target.kind === 'keyframe' && !onLocate ? '（时间轴未接入）' : ''}</button>}
        </li>)}
      </ul>
      {errors.length > 0 && <div role="alert" className="space-y-1 break-words text-rose-600">{errors.map((error, index) => <p key={index}>{error}</p>)}</div>}
      {selectedParam && <p role="status" className="text-iris-700">已定位参数 {selectedParam}，当前值 {String(rt.params[selectedParam] ?? '未读取')}</p>}
      <fieldset disabled={!active || source !== 'manual' || !rt.active || !rt.playerRef.current?.modelMeta}>
        <legend className="section-label mb-2">模型参数</legend>
        <button type="button" className="btn-ghost mb-2" onClick={() => {
          const defaults = Object.fromEntries(parameters.map((p) => [p.id, p.default]));
          rt.playerRef.current?.clearParameterHolds();
          rt.playerRef.current?.setParameters(defaults, Infinity);
          rt.publishParams(defaults);
          append('信息', '手动参数已复位到模型默认值');
        }}>复位参数</button>
        <div className="space-y-3">
          {parameters.map((param) => <div key={param.id} tabIndex={-1}
            ref={(element) => { if (element) paramElements.current.set(param.id, element); else paramElements.current.delete(param.id); }}
            className={selectedParam === param.id ? 'rounded border border-iris-500/40 p-1' : ''}>
            <span className="font-mono text-[10px] text-haze-500">{param.id}</span>
            <ParameterSlider param={param} value={rt.params[param.id] ?? param.default} onChange={(value) => {
              const next = { [param.id]: clampToBounds(value, bounds.get(param.id)) };
              rt.playerRef.current?.setParameters(next, Infinity);
              rt.publishParams(next);
            }} />
          </div>)}
        </div>
      </fieldset>
      <div className="flex justify-between"><span className="section-label">运行日志</span><button type="button" onClick={() => setLogs([])}>清空</button></div>
      <ol role="log" aria-live="polite" className="max-h-48 space-y-1 overflow-auto break-words text-[10px] text-haze-500">
        {logs.map((log, index) => <li key={index} className={log.level === '错误' ? 'text-rose-600' : ''}>{log.at} [{log.level}] {log.text}</li>)}
      </ol>
      <p className="text-[10px] text-haze-500">日志来自本次浏览器会话。后端原始日志与外部宿主结果未接入，空日志不代表验收通过。</p>
    </section>
  );
}

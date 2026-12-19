import { useMemo } from 'react';
import { RotateCcw } from 'lucide-react';
import { usePreviewRuntime } from '../../../lib/preview-runtime';
import { clampToBounds, resolveBounds, resolveParameters } from '../../../lib/live2d-params';
import ParameterSlider from '../../ParameterSlider';
import RigEditorPanel from '../../rig-editor-panel';

/**
 * 手动参数滑杆（草稿 s05 底部 / s07 右栏「参数实时值」）。
 * 从 ParamsPanel 原样抽出，供建模 .bot 与调试右 dock 复用；
 * 滑杆写值仍走 setParameters(Infinity) + publishParams 的实时预览通道。
 */
export default function ManualParams({ className = '' }: { className?: string }) {
  const rt = usePreviewRuntime();
  const meta = rt.playerRef.current?.modelMeta ?? null;
  const params = useMemo(() => resolveParameters(meta), [meta]);
  const bounds = useMemo(() => resolveBounds(meta), [meta]);

  const setManualParam = (id: string, value: number) => {
    const next = clampToBounds(value, bounds.get(id));
    // 只按住被拖的这一个参数，待机继续跑（沿用 ParamsPanel 的既有行为）。
    rt.playerRef.current?.setParameters({ [id]: next }, Infinity);
    rt.publishParams({ [id]: next });
  };

  const resetParams = () => {
    const defaults: Record<string, number> = {};
    for (const param of params) defaults[param.id] = param.default;
    // 先解除手动保持再写默认值，否则这些参数仍被钉住，动作接管不了。
    rt.playerRef.current?.clearParameterHolds();
    rt.playerRef.current?.setParameters(defaults, 0);
    rt.publishParams(defaults);
    rt.setIdle(true);
  };

  return (
    <section className={className}>
      <RigEditorPanel />
      <div className="mb-2 mt-4 flex items-center justify-between">
        <div className="section-label">手动参数</div>
        <button
          onClick={resetParams}
          className="inline-flex items-center gap-1 text-[10px] text-haze-500 transition-colors hover:text-haze-200"
        >
          <RotateCcw className="h-3 w-3" /> 复位
        </button>
      </div>
      {!rt.modelUrl ? (
        <p className="text-[11px] text-haze-600">模型加载后显示参数表。</p>
      ) : (
        <div className="space-y-3">
          {!meta && <p className="text-[11px] text-haze-600">正在读取模型参数…</p>}
          {params.map((param) => (
            <ParameterSlider
              key={param.id}
              param={param}
              value={rt.params[param.id] ?? param.default}
              onChange={(value) => setManualParam(param.id, value)}
            />
          ))}
        </div>
      )}
    </section>
  );
}

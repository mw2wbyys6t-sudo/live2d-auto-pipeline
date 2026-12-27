import { useEffect, useRef, useState } from 'react';
import { Camera, CameraOff, Loader2, Mic, MicOff, RefreshCw, Sparkles, Upload } from 'lucide-react';
import { apiClient } from '../../../lib/api-client';
import { useWorkbench } from '../../../lib/workbench-context';
import { usePreviewRuntime } from '../../../lib/preview-runtime';
import { EXPRESSIONS, PREVIEW_BACKGROUNDS as BACKGROUNDS } from '../../../lib/catalog';
import ManualParams from './ManualParams';

export default function ParamsPanel({ showParams = true }: { showParams?: boolean }) {
  const { current, setStage } = useWorkbench();
  const rt = usePreviewRuntime();
  const [tick, setTick] = useState(0);
  const importInput = useRef<HTMLInputElement>(null);
  const [importing, setImporting] = useState(false);
  const [importMessage, setImportMessage] = useState('');
  const importModel = async (file?: File) => {
    if (!file || importing) return;
    setImporting(true); setImportMessage(''); rt.setError(null);
    try {
      if (file.size > 128 * 1024 * 1024) throw Error('请选择不超过 128 MiB 的模型 ZIP');
      const result = await apiClient.importCubismModel(file);
      await rt.refreshModels();
      rt.setManualModelUrl(result.models[0].model3_url);
      setImportMessage(`已导入 ${result.models.length} 个模型并通过包结构与 Core 一致性检查。请继续检查动作和视觉质量。`);
    } catch (error) { rt.setError(error instanceof Error ? error.message : '模型包导入失败'); }
    finally { setImporting(false); if (importInput.current) importInput.current.value = ''; }
  };

  // 播放器是命令式实例，指标只能轮询读取（没有响应式通知）。
  useEffect(() => {
    const id = setInterval(() => setTick((value) => value + 1), 1000);
    return () => clearInterval(id);
  }, []);

  const fps = rt.playerRef.current?.fps ?? rt.fps;
  const layersLoaded = rt.playerRef.current?.layersLoaded ?? 0;
  const triangleCount = rt.playerRef.current?.triangleCount ?? 0;
  const hasMesh = rt.playerRef.current?.hasMeshGeometry ?? false;
  const paramsCount = rt.playerRef.current?.paramsCount ?? 0;
  const nativeRenderer = rt.playerRef.current?.rendererBackend === 'cubism_native';

  const currentModel = (current?.model3Url || '').split('?')[0];
  const modelValue = (rt.manualModelUrl || currentModel).split('?')[0];
  // 本作品的模型排在前面，其余已导出模型放在后面，避免同名作品串台。
  const workModels = current?.models ?? [];
  const workModelUrls = new Set(workModels.map((model) => model.model3_url || '').filter(Boolean));
  const otherModels = rt.models.filter((model) => !workModelUrls.has(model.model3_url));

  const toggleCard = (active: boolean) =>
    `inline-flex items-center justify-center gap-1 rounded-lg border px-1 py-1.5 text-[11px] transition-colors ${
      active
        ? 'border-mint-400/40 bg-mint-400/10 text-mint-600'
        : 'border-black/[0.08] bg-black/[0.02] text-haze-400 hover:border-black/[0.16] hover:text-haze-200'
    }`;

  return (
    <div className="space-y-5">
      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <div className="section-label">模型</div>
          <button
            onClick={rt.reloadModel}
            className="inline-flex items-center gap-1 text-[10px] text-haze-500 transition-colors hover:text-haze-200"
            title="强制重新加载当前模型"
          >
            <RefreshCw className="h-3 w-3" /> 重载
          </button>
        </div>
        <select
          value={modelValue}
          onChange={(e) => rt.setManualModelUrl(e.target.value === currentModel ? '' : e.target.value)}
          className="field"
        >
          {currentModel && <option value={currentModel}>当前作品模型</option>}
          {workModels.length > 0 && (
            <optgroup label="本作品模型">
              {workModels.map((model) => (
                <option key={model.id} value={model.model3_url || ''}>
                  {model.name}
                </option>
              ))}
            </optgroup>
          )}
          {otherModels.length > 0 && (
            <optgroup label="全部已导出模型">
              {otherModels.map((model) => (
                <option key={model.model3_json} value={model.model3_url}>
                  {model.name}
                </option>
              ))}
            </optgroup>
          )}
          {!currentModel && rt.models.length === 0 && <option value="">暂无已导出模型</option>}
        </select>
        <input ref={importInput} type="file" accept=".zip" className="hidden" aria-label="选择 Live2D 模型 ZIP" onChange={event => void importModel(event.target.files?.[0])} />
        <button disabled={importing} onClick={() => importInput.current?.click()} className="btn-soft flex w-full items-center justify-center gap-2 py-2">
          {importing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
          {importing ? '正在校验并导入…' : '导入 Live2D 模型 ZIP'}
        </button>
        {importMessage && <p role="status" className="text-[11px] leading-5 text-mint-500">{importMessage}</p>}
        {!currentModel && (
          <button onClick={() => setStage('export')} className="btn-ghost w-full py-2">
            当前作品还没有模型 —— 去导出
          </button>
        )}
      </section>

      <section>
        <div className="section-label mb-2">表情</div>
        <div className="grid grid-cols-4 gap-1">
          {EXPRESSIONS.map((emotion) => (
            <button
              key={emotion.id}
              onClick={() => rt.applyExpression(emotion.id)}
              className={`rounded-lg border py-1.5 text-[11px] transition-colors ${
                rt.expression === emotion.id
                  ? 'border-sakura-500/40 bg-sakura-500/10 text-sakura-600'
                  : 'border-black/[0.08] bg-black/[0.02] text-haze-400 hover:border-black/[0.16] hover:text-haze-200'
              }`}
            >
              {emotion.label}
            </button>
          ))}
        </div>
      </section>

      {rt.motionGroups.length > 0 && (
        <section>
          <div className="mb-2 flex items-center justify-between">
            <div className="section-label">动作</div>
            <span className="text-[10px] tabular-nums text-haze-600">{rt.motionCount} 个动作</span>
          </div>
          <div className="flex flex-wrap gap-1">
            {rt.motionGroups.map((group) => (
              <button
                key={group}
                onClick={() => rt.playMotion(group)}
                title={`播放 ${group} 动作组`}
                className="chip px-2 py-1 text-[11px]"
              >
                {group}
              </button>
            ))}
          </div>
        </section>
      )}

      <section>
        <div className="section-label mb-2">输入</div>
        <div className="grid grid-cols-3 gap-1">
          <button onClick={() => void rt.toggleTracking()} className={toggleCard(rt.trackingOn)}>
            {rt.trackingOn ? <Camera className="h-3.5 w-3.5" /> : <CameraOff className="h-3.5 w-3.5" />}
            面捕
          </button>
          <button onClick={() => void rt.toggleMic()} className={toggleCard(rt.micOn)}>
            {rt.micOn ? <Mic className="h-3.5 w-3.5" /> : <MicOff className="h-3.5 w-3.5" />}
            麦克风
          </button>
          <button
            onClick={() => rt.setIdle(!rt.idle)}
            className={`inline-flex items-center justify-center gap-1 rounded-lg border px-1 py-1.5 text-[11px] transition-colors ${
              rt.idle
                ? 'border-iris-500/40 bg-iris-500/10 text-iris-600'
                : 'border-black/[0.08] bg-black/[0.02] text-haze-400 hover:border-black/[0.16] hover:text-haze-200'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            待机
          </button>
        </div>
        {rt.error && (
          <p className="mt-2 rounded-xl border border-amber-400/30 bg-amber-400/10 px-2.5 py-2 text-[11px] text-amber-700/90">
            {rt.error}
          </p>
        )}
      </section>

      <section>
        <div className="section-label mb-2">背景</div>
        <div className="grid grid-cols-4 gap-1">
          {BACKGROUNDS.map((bg) => (
            <button
              key={bg.id}
              onClick={() => rt.setBg(bg.id)}
              className={`h-8 rounded-lg border text-[10px] transition-colors ${bg.css} ${
                bg.id === 'light' || bg.id === 'sky' ? 'text-gray-700' : 'text-haze-200'
              } ${rt.bg === bg.id ? 'border-sakura-500/70 shadow-glow-sakura' : 'border-black/[0.08]'}`}
            >
              {bg.label}
            </button>
          ))}
        </div>
      </section>

      <section className="card p-2.5">
        <div className="grid grid-cols-2 gap-y-1 text-[11px]">
          <span className="text-haze-500">渲染器</span>
          <span className="text-right text-haze-200">{nativeRenderer ? '本机 Cubism Core' : rt.usesBindings ? '可编辑网格' : '图层预览'}</span>
          <span className="text-haze-500">帧率</span>
          <span className="text-right tabular-nums text-haze-200">{fps.toFixed(0)} FPS</span>
          <span className="text-haze-500">图层 / 参数</span>
          <span className="text-right tabular-nums text-haze-200">
            {layersLoaded} / {paramsCount}
          </span>
          <span className="text-haze-500">三角面</span>
          <span className="text-right tabular-nums text-haze-200">{nativeRenderer ? '由原生内核管理' : triangleCount.toLocaleString()}</span>
          <span className="text-haze-500">网格几何</span>
          <span className={`text-right ${hasMesh ? 'text-mint-600' : 'text-amber-600'}`}>
            {hasMesh ? '就绪' : '缺失'}
          </span>
          <span className="text-haze-500">物理</span>
          <span className={`text-right tabular-nums ${rt.physicsLoaded ? 'text-mint-600' : 'text-amber-600'}`}>
            {rt.physicsLoaded ? `${rt.physicsChains} 条链` : '未加载'}
          </span>
          <span className="text-haze-500">动作</span>
          <span className={`text-right tabular-nums ${rt.motionCount > 0 ? 'text-mint-600' : 'text-amber-600'}`}>
            {rt.motionCount > 0 ? `${rt.motionCount} 个` : '无（用程序化待机）'}
          </span>
        </div>
        <span className="hidden">{tick}</span>
      </section>
      {nativeRenderer && <p className="text-[11px] leading-5 text-haze-400">标准 MOC3 使用本机 Cubism Core 渲染。参数、动作和物理可用，编译后的网格保持只读。帧率按实际收到的渲染帧统计。</p>}

      {showParams && <ManualParams />}

      {rt.modelUrl && !hasMesh && (
        <p className="flex items-center gap-1.5 text-[11px] text-amber-600/90">
          <Loader2 className="h-3 w-3 animate-spin" /> 正在加载模型几何…
        </p>
      )}
    </div>
  );
}

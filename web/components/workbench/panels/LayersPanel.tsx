import { useRef, useState } from 'react';
import { FileArchive, ImagePlus, Loader2, Scissors } from 'lucide-react';
import { useWorkbench } from '../../../lib/workbench-context';
import { LAYER_PRESETS as PRESETS } from '../../../lib/catalog';
import ImageUploader from '../../ImageUploader';
import LayerList from './LayerList';
import { PRIVATE_FIXTURES_ENABLED } from '../../../lib/private-fixtures';

/**
 * 自动分层面板（草稿 s04 右栏「自动分层/选中层属性/导出 PSD」）。
 * showList=false 时省略部件列表（左 dock 已用 LayerList 复用呈现）。
 */
export default function LayersPanel({ showList = true }: { showList?: boolean }) {
  const [sampleError,setSampleError]=useState('');
  const {
    current,
    sourceUpload,
    setSourceFile,
    segmentation,
    setSegmentationMethod,
    setImportPreset,
    runSegmentation,
    importPSD,
    importPNGs,
    layers,
    layersLoading,
    layersError,
    selectedLayer,
    updateLayer,
    saveLayers,
    layerSaveState,
  } = useWorkbench();

  const psdRef = useRef<HTMLInputElement>(null);
  const pngRef = useRef<HTMLInputElement>(null);
  const canSegment = !!sourceUpload || !!current?.imagePath;
  const busy = segmentation.running || segmentation.importing;
  const canvasBounds = selectedLayer && selectedLayer.bounds.x === 0 && selectedLayer.bounds.y === 0
    && selectedLayer.bounds.width === (current?.width || selectedLayer.width)
    && selectedLayer.bounds.height === (current?.height || selectedLayer.height);

  return (
    <div className="space-y-5">
      <section className="space-y-2">
        <div className="section-label">分层来源</div>
        {PRIVATE_FIXTURES_ENABLED && <button className="btn-soft w-full" disabled={busy} onClick={async()=>{
          try{
            const r=await fetch('/nova-source.png');
            if(!r.ok)throw Error('示例立绘读取失败');
            setSourceFile(new File([await r.blob()],'Nova.png',{type:'image/png'}));
            setSampleError('');
          }catch(e){setSampleError(String(e));}
        }}>载入 Nova 原画 · 重新拆层</button>}
        {sampleError&&<p role="alert">{sampleError}</p>}
        <ImageUploader
          value={sourceUpload?.url || current?.imageUrl || null}
          onChange={setSourceFile}
          useExternalPreview
          label="拖入或点击上传立绘（不选则用当前作品主图）"
        />
        <div className="grid grid-cols-2 gap-1 rounded-xl border border-black/[0.07] bg-ink-950/50 p-1">
          {(['semantic_auto', 'portrait', 'semantic', 'kmeans'] as const).map((method) => (
            <button
              key={method}
              onClick={() => setSegmentationMethod(method)}
              className={`flex-1 rounded-lg py-1.5 text-xs transition-colors ${
                segmentation.method === method || (method === 'portrait' && segmentation.method.startsWith('portrait_'))
                  ? 'bg-sakura-500/15 text-sakura-600 ring-1 ring-inset ring-sakura-500/30'
                  : 'text-haze-400 hover:bg-black/[0.04] hover:text-haze-200'
              }`}
            >
              {method === 'semantic_auto' ? 'AI 自动分层' : method === 'portrait' ? '人像精拆' : method === 'semantic' ? '自定义模型' : '颜色聚类'}
            </button>
          ))}
        </div>
        {segmentation.method === 'semantic_auto' && <p className="text-[11px] leading-relaxed text-haze-400">使用本地前景模型、人像解析及部件细分生成候选图层。隐藏区域的补画与复杂发束需要逐项检查，可用 AI 选区继续精修。</p>}
        {segmentation.method.startsWith('portrait') && (
          <fieldset className="space-y-1.5" disabled={busy}>
            <legend className="text-[11px] text-haze-300">拆分精度</legend>
            <div className="grid grid-cols-3 gap-1 rounded-lg bg-ink-950/60 p-1">
              {([['portrait_basic', '基础'], ['portrait_standard', '标准建模'], ['portrait', '高精度']] as const).map(([value, label]) => (
                <button type="button" key={value} aria-pressed={segmentation.method === value}
                  onClick={() => setSegmentationMethod(value)}
                  className="rounded-md py-1.5 text-xs text-haze-300 transition-colors hover:bg-white/5 aria-pressed:bg-violet-400/25 aria-pressed:text-violet-200">
                  {label}
                </button>
              ))}
            </div>
            <p className="text-[11px] leading-relaxed text-haze-400">
              {segmentation.method === 'portrait_basic' ? '保留左右眼及四肢整体，适合快速核对轮廓。'
                : segmentation.method === 'portrait_standard' ? '拆分眼球、前后发和四肢关节，检查弯曲接缝。'
                : '按可见结构细分瞳孔、高光、唇线、发束、衣领和袖口。'}
            </p>
          </fieldset>
        )}
        <button onClick={() => void runSegmentation()} disabled={!canSegment || busy} className="btn-primary w-full py-2">
          {segmentation.running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Scissors className="h-4 w-4" />}
          {segmentation.running ? '正在分层…' : sourceUpload ? '对上传图片分层' : '重新分层当前立绘'}
        </button>
        {!canSegment && <p className="text-[10px] text-haze-600">先在「生成」产出一张立绘，或上传一张图片。</p>}
        {segmentation.error && (
          <p className="rounded-xl border border-amber-400/30 bg-amber-400/10 px-2.5 py-2 text-[11px] text-amber-700/90">
            {segmentation.error}
          </p>
        )}
      </section>

      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <div className="section-label">导入已有分层</div>
          <div className="flex gap-1">
            {PRESETS.map((preset) => (
              <button
                key={preset.id}
                onClick={() => setImportPreset(preset.id)}
                className={`rounded-full border px-1.5 py-0.5 text-[10px] transition-colors ${
                  segmentation.importPreset === preset.id
                    ? 'border-iris-500/40 bg-iris-500/10 text-iris-600'
                    : 'border-black/[0.08] bg-black/[0.02] text-haze-500 hover:text-haze-300'
                }`}
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          <button onClick={() => psdRef.current?.click()} disabled={segmentation.importing} className="btn-ghost py-2">
            {segmentation.importing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <FileArchive className="h-3.5 w-3.5" />
            )}
            导入 PSD
          </button>
          <button onClick={() => pngRef.current?.click()} disabled={segmentation.importing} className="btn-ghost py-2">
            {segmentation.importing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <ImagePlus className="h-3.5 w-3.5" />
            )}
            导入 PNG
          </button>
        </div>
        <input
          ref={psdRef}
          type="file"
          accept=".psd"
          className="hidden"
          onChange={(e) => {
            void importPSD(e.target.files?.[0] || null);
            e.target.value = '';
          }}
        />
        <input
          ref={pngRef}
          type="file"
          accept="image/png"
          multiple
          className="hidden"
          onChange={(e) => {
            void importPNGs(e.target.files);
            e.target.value = '';
          }}
        />
        {segmentation.importSummary && (
          <p className="text-[10px] text-haze-500">{segmentation.importSummary}</p>
        )}
      </section>

      {segmentation.manifest && (
        <section className="card space-y-1 p-2.5 text-[11px]">
          <div className="flex items-center justify-between text-haze-400">
            <span>分层清单</span>
            <span className={segmentation.manifest.rigReady ? 'text-mint-600' : 'text-amber-600'}>
              {segmentation.manifest.rigReady ? '可绑定' : '缺少必需部位'}
            </span>
          </div>
          <p className="text-haze-600">
            {segmentation.manifest.parser && <span className="block">
              {segmentation.manifest.parser==='schp-lip-20-int8'?'SCHP · 20 类人体解析':'规则分层'} · 修正 {segmentation.manifest.refinedPixels} 像素
              <br/>LaMa 补画 {segmentation.manifest.learnedFills??0} 层
            </span>}
            来源 {segmentation.manifest.source || '—'}
            {segmentation.manifest.qualityReady !== undefined && (
              <>
                {' · '}
                <span className={segmentation.manifest.qualityReady ? 'text-mint-600' : 'text-amber-600'}>
                  质量门：{segmentation.manifest.qualityReady ? '通过' : '待复核'} · 几何检查 {segmentation.manifest.geometryStatus || '待复核'}
                </span>
              </>
            )}
            {segmentation.manifest.missing.length > 0 && ` · 缺少：${segmentation.manifest.missing.join('、')}`}
          </p>
          {segmentation.manifest.manualRequired && segmentation.manifest.manualRequired.length > 0 && (
            <p className="text-amber-600/90">待人工确认：{segmentation.manifest.manualRequired.join('、')}</p>
          )}
          {segmentation.manifest.derivedParts && segmentation.manifest.derivedParts.length > 0 && (
            <p className="text-haze-500">派生层：{segmentation.manifest.derivedParts.join('、')}</p>
          )}
          {segmentation.manifest.geometryReasons && segmentation.manifest.geometryReasons.length > 0 && (
            <p className="text-amber-600/90">几何问题：{segmentation.manifest.geometryReasons.join('；')}</p>
          )}
          {segmentation.manifest.warnings.length > 0 && (
            <p className="text-amber-600/80">提醒：{segmentation.manifest.warnings.join('；')}</p>
          )}
          {segmentation.manifest.url && (
            <a href={segmentation.manifest.url} target="_blank" rel="noreferrer" className="text-sakura-600 hover:underline">
              查看 manifest
            </a>
          )}
        </section>
      )}

      {showList && <LayerList />}
      {selectedLayer && (
        <section className="card space-y-2 p-2.5">
          <div className="flex items-center justify-between text-[11px]">
            <span className="truncate text-haze-200" title={selectedLayer.name}>
              {selectedLayer.name}
            </span>
            <span className="tabular-nums text-haze-500">{Math.round(selectedLayer.opacity * 100)}%</span>
          </div>
          <input
            type="range"
            min={0}
            max={1}
            step={0.01}
            value={selectedLayer.opacity}
            onChange={(e) => updateLayer(selectedLayer.id, { opacity: Number(e.target.value) })}
            aria-label="图层不透明度"
            className="w-full accent-sakura-500"
          />
          <dl className="grid grid-cols-2 gap-1 text-[10px] tabular-nums text-haze-500">
            <dt>{canvasBounds ? '画布范围坐标' : '图层范围坐标'}</dt>
            <dd>{selectedLayer.bounds.x}, {selectedLayer.bounds.y} px</dd>
            <dt>{canvasBounds ? '画布范围尺寸' : '图层范围尺寸'}</dt>
            <dd>{selectedLayer.bounds.width} × {selectedLayer.bounds.height} px</dd>
            <dt>PNG 尺寸</dt>
            <dd>{selectedLayer.width} × {selectedLayer.height} px</dd>
            <dt>图层偏移</dt>
            <dd>{selectedLayer.offsetX}, {selectedLayer.offsetY} px</dd>
          </dl>
          {canvasBounds && <p className="text-[10px] text-haze-500">当前范围覆盖整幅画布，部件非透明区域边界待提供。</p>}
          {selectedLayer.imageUrl && (
            <a href={selectedLayer.imageUrl} download={`${selectedLayer.name}.png`} className="btn-ghost w-full py-2">
              下载单层 PNG
            </a>
          )}
        </section>
      )}

      {layers.length > 0 && (
        <section className="space-y-2">
          <button onClick={() => void saveLayers()} disabled={layerSaveState.busy || busy || layersLoading} className="btn-primary w-full py-2">
            {layerSaveState.busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {layerSaveState.busy ? '正在保存…' : '保存图层编辑'}
          </button>
          {layerSaveState.message && <p role="status" className="text-[11px] text-haze-500">{layerSaveState.message}</p>}
        </section>
      )}

      {current?.psdUrl && (
        <a href={current.psdUrl} download className="btn-mint w-full py-2">
          下载 PSD
        </a>
      )}
    </div>
  );
}

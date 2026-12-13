import { useState } from 'react';
import { ArrowDown, ArrowUp, Eye, EyeOff, Loader2 } from 'lucide-react';
import { useWorkbench } from '../../../lib/workbench-context';

/**
 * 部件列表（草稿 s04 左栏）：真实层序 + 显隐 + 搜索 + 选中 + 上下移。
 * 从 LayersPanel 抽出，供工作台左 dock 与右 dock（LayersPanel 内）复用。
 */
export default function LayerList({ className = '' }: { className?: string }) {
  const {
    layers,
    layersLoading,
    layersError,
    selectedLayer,
    setSelectedLayerId,
    toggleLayerVisibility,
    moveLayer,
  } = useWorkbench();
  const [search, setSearch] = useState('');
  const filteredLayers = [...layers].reverse().filter((layer) =>
    layer.name.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()),
  );

  return (
    <section className={className}>
      <div className="mb-2 flex items-center justify-between">
        <div className="section-label">图层（顶层在上）</div>
        <span className="text-[10px] tabular-nums text-haze-600">{layers.length} 层</span>
      </div>
      <input
        type="search"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder="搜索图层名称"
        aria-label="搜索图层名称"
        className="mb-2 w-full rounded-lg border border-black/[0.08] bg-white/70 px-2.5 py-2 text-xs text-haze-200 outline-none focus:border-sakura-500/40"
      />
      {layersLoading ? (
        <p className="flex items-center gap-2 text-[11px] text-haze-500">
          <Loader2 className="h-3.5 w-3.5 animate-spin" /> 正在读取图层…
        </p>
      ) : layersError ? (
        <p className="text-[11px] text-rose-600">{layersError}</p>
      ) : layers.length === 0 ? (
        <p className="text-[11px] text-haze-600">尚未分层：运行分层或导入 PSD/PNG。</p>
      ) : (
        <ul className="space-y-1">
          {filteredLayers.length === 0 && <li className="py-2 text-[11px] text-haze-500">没有匹配名称的图层</li>}
          {filteredLayers.map((layer) => {
            const position = layers.findIndex((item) => item.id === layer.id);
            const active = selectedLayer?.id === layer.id;
            return (
              <li
                key={layer.id}
                className={`flex cursor-pointer items-center gap-1.5 rounded-lg border px-2 py-1.5 text-[11px] transition-colors ${
                  active
                    ? 'border-sakura-500/40 bg-sakura-500/[0.08] text-haze-100'
                    : 'border-transparent bg-black/[0.02] text-haze-400 hover:bg-black/[0.05]'
                }`}
                onClick={() => setSelectedLayerId(layer.id)}
              >
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    toggleLayerVisibility(layer.id);
                  }}
                  className="text-haze-500 transition-colors hover:text-haze-100"
                  title={layer.visible ? '隐藏图层' : '显示图层'}
                >
                  {layer.visible ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                </button>
                <button
                  onClick={() => setSelectedLayerId(layer.id)}
                  aria-label={`选择图层 ${layer.name}`}
                  aria-pressed={active}
                  className="flex min-w-0 flex-1 items-center gap-2 text-left"
                >
                  <span
                    className="h-10 w-10 shrink-0 overflow-hidden rounded border border-black/[0.08]"
                    style={{ backgroundImage: 'repeating-conic-gradient(#fff 0% 25%, #e5dfed 0% 50%)', backgroundSize: '10px 10px' }}
                  >
                    {layer.imageUrl ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={layer.imageUrl} alt={`${layer.name} RGBA 缩略图`} className="h-full w-full object-contain" loading="lazy" />
                    ) : <span className="text-[9px] text-haze-500">无 PNG</span>}
                  </span>
                  <span className={`truncate ${layer.visible ? '' : 'line-through opacity-50'}`} title={layer.name}>
                    {layer.name}
                  </span>
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    const above = layers[position + 1];
                    if (above) moveLayer(layer.id, above.id);
                  }}
                  disabled={position === layers.length - 1}
                  className="text-haze-600 transition-colors hover:text-haze-100 disabled:opacity-30"
                  title="上移一层"
                >
                  <ArrowUp className="h-3.5 w-3.5" />
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    const below = layers[position - 1];
                    if (below) moveLayer(layer.id, below.id);
                  }}
                  disabled={position === 0}
                  className="text-haze-600 transition-colors hover:text-haze-100 disabled:opacity-30"
                  title="下移一层"
                >
                  <ArrowDown className="h-3.5 w-3.5" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

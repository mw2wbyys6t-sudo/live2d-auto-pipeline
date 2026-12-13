import { useWorkbench } from '../../lib/workbench-context';
import ConnectionStatus from '../ConnectionStatus';
import { usePreviewRuntime } from '../../lib/preview-runtime';

/**
 * 状态栏（草稿第 4 行 26px）：项目 / 选中 / 错误状态 + 后端连接。
 * 显卡等无真实数据源的数值不显示。
 */
export default function StatusBar() {
  const { currentProject, projectError, loadError, worksError, current, selectedLayer, layerSaveState, generation } = useWorkbench();
  const rt = usePreviewRuntime();
  const error = [projectError, loadError, worksError && `刷新作品失败（${worksError}）`, rt.active && rt.error].filter(Boolean).join('；');

  return (
    <footer className="flex h-full min-w-0 items-center gap-3 overflow-x-auto whitespace-nowrap border-t border-black/[0.08] bg-ink-900/80 px-3 text-[10px] text-haze-500">
      <span className="shrink-0">
        项目：<span className="text-haze-300">{currentProject ? currentProject.name : '尚未打开项目'}</span>
      </span>
      <span className="hidden shrink-0 sm:inline">
        作品：<span className="text-haze-300">{current ? current.name || '未命名' : '未选择'}</span>
      </span>
      <span className="hidden shrink-0 md:inline">
        选中层：<span className="text-haze-300">{selectedLayer ? selectedLayer.name : '—'}</span>
      </span>
      <span className="min-w-0 flex-1 truncate text-center">
        {error ? (
          <span role="alert" className="text-rose-600">{error}</span>
        ) : layerSaveState.message ? (
          <span className="text-haze-400">{layerSaveState.message}</span>
        ) : generation.running ? (
          <span className="text-sakura-600">生成进行中…</span>
        ) : null}
      </span>
      <ConnectionStatus className="shrink-0" />
    </footer>
  );
}

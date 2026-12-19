import { useEffect, useRef, useState } from 'react';
import { useWorkbench } from '../../lib/workbench-context';
import { usePreviewRuntime } from '../../lib/preview-runtime';
import type { WorkspaceMode } from './StageBar';
import ManualParams from './panels/ManualParams';
import AnimationEditor from './animation-editor';
export default function BottomBar({ mode, className = '' }: { mode: WorkspaceMode; className?: string }) {
  const { works, current, selectWork, generation } = useWorkbench();
  const rt = usePreviewRuntime();
  const [expanded, setExpanded] = useState(false);
  const modelingRef = useRef<HTMLDivElement>(null);
  const recent = [...works].sort((a, b) => (a.createdAt < b.createdAt ? 1 : -1)).slice(0, 12);

  useEffect(() => {
    const openRig = () => {
      setExpanded(true);
      requestAnimationFrame(() => {
        modelingRef.current?.querySelector<HTMLElement>('button, select, input')?.focus();
        modelingRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
      });
    };
    const focusAnim = () => {
      document.querySelector<HTMLInputElement>('input[aria-label="播放位置"]')?.focus();
    };
    window.addEventListener('pygmalion:open-rig-editor', openRig);
    window.addEventListener('pygmalion:focus-animation-editor', focusAnim);
    return () => {
      window.removeEventListener('pygmalion:open-rig-editor', openRig);
      window.removeEventListener('pygmalion:focus-animation-editor', focusAnim);
    };
  }, []);

  if (mode === 'creation') {
    return (
      <div className={`shrink-0 border-t border-black/[0.07] bg-ink-900/50 px-3 py-2 ${className}`}>
        <div className="mb-1.5 flex items-center justify-between">
          <div className="section-label">生成历史</div>
          <span className="text-[10px] text-haze-600">点击卡片切换作品（真实记录）</span>
        </div>
        {recent.length === 0 ? (
          <p className="py-1 text-[11px] text-haze-600">还没有生成记录。</p>
        ) : (
          <ul className="flex gap-2 overflow-x-auto pb-1">
            {recent.map((work) => (
              <li key={work.id}>
                <button
                  onClick={() => selectWork(work.id)}
                  title={`${work.name}（${new Date(work.createdAt).toLocaleString('zh-CN')}）`}
                  className={`block w-[84px] shrink-0 rounded-lg border p-1 text-left transition-colors ${
                    current?.id === work.id ? 'border-sakura-500/50 bg-sakura-500/[0.08]' : 'border-black/[0.08] hover:border-black/20'
                  }`}
                >
                  {work.imageUrl ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={work.imageUrl} alt={work.name} className="h-[52px] w-full rounded object-cover" loading="lazy" />
                  ) : (
                    <span className="flex h-[52px] items-center justify-center rounded bg-black/[0.04] text-[10px] text-haze-500">无图</span>
                  )}
                  <span className="mt-1 block truncate text-[10px] text-haze-500">{work.name || '未命名'}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }

  if (mode === 'modeling') {
    return (
      <div
        ref={modelingRef}
        className={`${expanded ? 'h-[420px] max-h-[55vh]' : 'h-[168px]'} shrink-0 overflow-y-auto border-t border-black/[0.07] bg-ink-900/50 px-3 py-2 transition-[height] ${className}`}
      >
        <div className="mb-1.5 flex items-center justify-between">
          <span className="section-label">手工建模与参数</span>
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
            className="text-[10px] text-haze-500 hover:text-haze-200"
          >
            {expanded ? '收起高度' : '展开高度'}
          </button>
        </div>
        <ManualParams />
      </div>
    );
  }

  if (mode === 'animation') {
    const storageKey = JSON.stringify(['animation-editor-v1', current?.id, rt.modelUrl]);
    return <AnimationEditor key={storageKey} storageKey={storageKey} className={className} />;
  }

  // debug：运行日志
  const lines = generation.steps.slice(-8);
  return (
    <div className={`h-[112px] shrink-0 overflow-y-auto border-t border-black/[0.07] bg-ink-900/60 px-3 py-2 font-mono text-[10px] leading-relaxed ${className}`} role="log">
      <div className="section-label mb-1 font-sans">运行日志</div>
      {lines.length === 0 && !generation.message && !generation.error ? (
        <p className="text-haze-600">暂无日志：先在创作模式跑一次生成，或到调试工具栏开面捕。</p>
      ) : (
        <>
          {lines.map((step) => (
            <p key={step.id + step.label} className={step.status === 'error' ? 'text-rose-500' : step.status === 'done' ? 'text-mint-600' : 'text-haze-400'}>
              [{step.status}] {step.label} {step.progress > 0 ? `${step.progress}%` : ''} {step.message || ''}
            </p>
          ))}
          {generation.message && <p className="text-iris-600">{generation.message}</p>}
          {generation.error && <p className="text-rose-500">{generation.error}</p>}
        </>
      )}
    </div>
  );
}

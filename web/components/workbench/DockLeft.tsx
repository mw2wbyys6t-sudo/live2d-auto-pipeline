import {useState} from 'react';
import { Plus } from 'lucide-react';
import { useWorkbench } from '../../lib/workbench-context';
import { usePreviewRuntime } from '../../lib/preview-runtime';
import { EXPRESSIONS } from '../../lib/catalog';
import type { WorkspaceMode } from './StageBar';
import PromptSetup from './panels/PromptSetup';
import LayerList from './panels/LayerList';
import { useDebugChecks } from './panels/DebugPanel';

function Grp({ title, meta, children }: { title: string; meta?: string; children: React.ReactNode }) {
  return (
    <section className="border-b border-black/[0.06] px-2.5 py-2.5">
      <div className="mb-1.5 flex items-center justify-between">
        <div className="section-label">{title}</div>
        {meta && <span className="text-[10px] tabular-nums text-haze-600">{meta}</span>}
      </div>
      {children}
    </section>
  );
}

/**
 * 左 dock（草稿 s03–s07 中间区左侧 200px）：按模式给真实数据面板。
 * 创作=角色设定+原始立绘；图层=部件列表；建模=结构树；
 * 动画=动作与表情；调试=检查清单+运行条件。
 */
export default function DockLeft({ mode, className = '' }: { mode: WorkspaceMode; className?: string }) {
  const { current, works } = useWorkbench();
  const rt = usePreviewRuntime();
  const checks = useDebugChecks();
  const [search,filter]=useState('');
  const [mesh,choose]=useState('');
  const tree=mode==='modeling'?rt.playerRef.current?.listArtMeshes()??[]:[];

  return (
    <aside className={`flex-col overflow-y-auto border-r border-black/[0.08] bg-ink-900/45 text-xs ${className}`} aria-label="左侧面板">
      {mode === 'creation' && (
        <>
          <Grp title="角色设定" meta={`${works.length} 个作品`}>
            <PromptSetup />
          </Grp>
          <Grp title="原始立绘">
            {current?.imageUrl ? (
              <div className="space-y-1.5">
                <div className="overflow-hidden rounded-lg border border-black/[0.08] bg-white/60">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={current.imageUrl} alt={`${current.name || '当前作品'} 立绘`} className="max-h-[220px] w-full object-contain" />
                </div>
                <p className="text-[10px] tabular-nums text-haze-500">
                  {current.width} × {current.height}px · 来源 {current.source}
                </p>
              </div>
            ) : (
              <p className="text-[11px] leading-relaxed text-haze-600">尚无立绘：在上方写好提示词后点「开始生成」，或在作品库选择已有作品。</p>
            )}
          </Grp>
        </>
      )}

      {mode === 'layers' && (
        <div className="px-0 py-1">
          <LayerList className="px-2.5" />
        </div>
      )}

      {mode === 'modeling' && (
        <Grp title="结构树">
          {tree.length>0?<div className="space-y-1">
            <input className="field" placeholder="搜索网格或变形器" value={search} onChange={e=>filter(e.target.value)}/>
            <button className="btn-soft w-full" onClick={()=>{choose('');rt.playerRef.current?.inspectMesh('');rt.setBindingsOverlay(true)}}>全部变形器 · {tree.length} 个网格</button>
            {tree.filter(t=>(t.owner+' '+t.id).toLowerCase().includes(search.toLowerCase())).map(t=>
              <button key={t.id} title={t.owner} aria-pressed={mesh===t.id} className="block w-full rounded px-2 py-1 text-left text-xs"
                onClick={()=>{choose(t.id);rt.setBindingsOverlay(true);rt.playerRef.current?.inspectMesh(t.id)}}>
                ◇ {t.id} <small className="float-right">{t.count} 点</small>
              </button>)}
          </div>:current?.model3Url ? (
            <ul className="space-y-1 text-[11px]">
              <li className="truncate text-haze-200" title={current.name}>Model · {current.name || '未命名作品'}</li>
              {(current.models || []).map((model) => (
                <li key={model.id} className="flex items-center gap-1 pl-3 text-haze-400">
                  <span className="h-1 w-1 rounded-full bg-mint-500/60" />
                  <span className="truncate" title={model.model3_url || ''}>{model.name}</span>
                </li>
              ))}
              {current.modelDir && <li className="truncate pl-3 text-[10px] text-haze-600" title={current.modelDir}>{current.modelDir}</li>}
              <li className="pl-3 text-haze-500">变形器 / 网格层级：可在底部「手工建模」面板读取与编辑独立版本，并在预览中开启绑骨覆盖层</li>
            </ul>
          ) : (
            <p className="text-[11px] leading-relaxed text-haze-600">当前作品尚未导出模型：在右 dock「自动绑定」打开导出对话框构建模型包后，这里显示真实模型层级。</p>
          )}
        </Grp>
      )}

      {mode === 'animation' && (
        <>
          <Grp title="表情" meta={`当前 ${rt.expression}`}>
            <div className="grid grid-cols-4 gap-1">
              {EXPRESSIONS.map((emotion) => (
                <button
                  key={emotion.id}
                  onClick={() => rt.applyExpression(emotion.id)}
                  className={`rounded-lg border py-1 text-[10px] transition-colors ${
                    rt.expression === emotion.id
                      ? 'border-sakura-500/40 bg-sakura-500/10 text-sakura-600'
                      : 'border-black/[0.08] bg-black/[0.02] text-haze-400 hover:text-haze-200'
                  }`}
                >
                  {emotion.label}
                </button>
              ))}
            </div>
          </Grp>
          <Grp title="动作" meta={`${rt.motionCount} 个`}>
            {rt.motionGroups.length > 0 ? (
              <div className="flex flex-wrap gap-1">
                {rt.motionGroups.map((group) => (
                  <button key={group} onClick={() => rt.playMotion(group)} title={`播放 ${group} 动作组`} className="chip px-2 py-0.5 text-[11px]">
                    {group}
                  </button>
                ))}
              </div>
            ) : (
              <p className="text-[11px] text-haze-600">当前模型没有自带动作文件，播放时走程序化待机。</p>
            )}
            <button className="mt-2 btn-soft w-full" onClick={() => document.querySelector<HTMLInputElement>('input[aria-label="播放位置"]')?.focus()}>
              <Plus className="h-3 w-3" /> 编辑动作
            </button>
          </Grp>
        </>
      )}

      {mode === 'debug' && (
        <>
          <Grp title="检查清单">
            <ul className="space-y-1 text-[11px]">
              {checks.map((row) => (
                <li key={row.id} className="flex items-center justify-between gap-2" title={row.detail}>
                  <span className="truncate text-haze-500">{row.label}</span>
                  <span className={row.status === 'error' ? 'shrink-0 text-rose-600' : row.status === 'pass' ? 'shrink-0 text-mint-600' : 'shrink-0 text-haze-600'}>
                    {{ pass: '通过', warning: '提示', error: '错误', unknown: '未测' }[row.status]}
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-1.5 text-[10px] leading-relaxed text-haze-600">「未测」表示该项检查尚未接入自动验证，不代表通过。</p>
          </Grp>
          <Grp title="运行条件">
            <ul className="space-y-1 text-[11px] text-haze-500">
              <li className="flex justify-between"><span>面捕采集</span><span className={rt.trackingOn ? 'text-mint-600' : ''}>{rt.trackingOn ? '开' : '关'}</span></li>
              <li className="flex justify-between"><span>麦克风</span><span className={rt.micOn ? 'text-mint-600' : ''}>{rt.micOn ? '开' : '关'}</span></li>
              <li className="flex justify-between"><span>程序化待机</span><span className={rt.idle ? 'text-mint-600' : ''}>{rt.idle ? '开' : '关'}</span></li>
              <li className="flex justify-between"><span>绑骨线</span><span>{rt.bindingsOverlay ? '显示' : '隐藏'}</span></li>
              <li className="flex justify-between"><span>预览宿主</span><span className={rt.active ? 'text-mint-600' : 'text-haze-600'}>{rt.active ? '已挂载' : '未激活'}</span></li>
            </ul>
            {rt.error && <p className="mt-1.5 text-[10px] text-amber-700/90">{rt.error}</p>}
          </Grp>
        </>
      )}
    </aside>
  );
}

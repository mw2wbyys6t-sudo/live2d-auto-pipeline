import { Loader2 } from 'lucide-react';
import { useWorkbench } from '../../lib/workbench-context';
import { usePreviewRuntime } from '../../lib/preview-runtime';
import type { WorkspaceMode } from './StageBar';
import type { ViewMode } from './MenuBar';
import PromptPanel from './panels/PromptPanel';
import LayersPanel from './panels/LayersPanel';
import ParamsPanel from './panels/ParamsPanel';
import DebugPanel, { type DebugPanelProps } from './panels/DebugPanel';

function Grp({ id, title, meta, children }: { id?: string; title: string; meta?: string; children: React.ReactNode }) {
  return (
    <section id={id} className="border-b border-black/[0.06] px-2.5 py-2.5">
      <div className="mb-1.5 flex items-center justify-between">
        <div className="section-label">{title}</div>
        {meta && <span className="text-[10px] text-haze-600">{meta}</span>}
      </div>
      {children}
    </section>
  );
}

const DisabledNote = () => <p className="mt-1 text-[10px] leading-relaxed text-haze-600">该分组为草稿排版占位，功能未接入，置灰不可点。</p>;

interface DockRightProps {
  mode: WorkspaceMode;
  viewMode: ViewMode;
  onOpenExport: () => void;
  className?: string;
  debugProps?: Omit<DebugPanelProps, 'active'>;
}

/**
 * 右 dock（草稿 s03–s07 中间区右侧 236px）：复用现有面板组件。
 * AI 引导模式下折叠高级/占位分组，只给「下一步」提示；专业模式全展开。
 */
export default function DockRight({ mode, viewMode, onOpenExport, className = '', debugProps }: DockRightProps) {
  const { prompt, generation, current, layers, exportState } = useWorkbench();
  const rt = usePreviewRuntime();
  const pro = viewMode === 'pro';
  const busyExport = !!exportState.job && (exportState.job.status === 'pending' || exportState.job.status === 'processing');

  const aiNext = (() => {
    if (mode === 'creation') {
      if (!prompt.trim()) return '① 在左 dock「角色设定」写好提示词';
      if (generation.running) return '生成进行中：可在生成面板里取消，或等待候选图出现';
      if (!current) return '② 点左 dock 的「生成立绘」出图';
      if (layers.length === 0) return '③ 切到「图层」模式运行自动分层';
      return '④ 切到「建模」模式，用「自动绑定」构建模型包';
    }
    if (mode === 'layers') {
      return layers.length === 0 ? '点「开始分层」（或导入 PSD/PNG）得到部件' : '在左侧列表核对部件、调好显隐后「保存图层编辑」';
    }
    if (mode === 'modeling') return '点「自动绑定」打开导出对话框，构建入口在导出面板内';
    if (mode === 'animation') return '在左 dock 点动作 / 表情试听效果';
    return '选择调试输入源，核对真实检查结果并定位问题';
  })();

  return (
    <aside className={`flex-col overflow-y-auto border-l border-black/[0.08] bg-ink-900/45 text-xs ${className}`} aria-label="右侧面板">
      {!pro && (
        <div className="border-b border-black/[0.06] bg-iris-500/[0.06] px-2.5 py-2 text-[11px] leading-relaxed text-iris-700/90">
          下一步：{aiNext}
        </div>
      )}

      {mode === 'creation' && (
        <>
          <Grp id="dockgroup-generate" title="生成" meta={generation.running ? '进行中' : undefined}>
            <PromptPanel showSetup={false} />
          </Grp>
          {pro && (
            <Grp title="质量检测">
              <p className="text-[10px] leading-relaxed text-haze-600">
                自动质量检测未接入：不会替你判定构图、手部或面部瑕疵，请人工查看左栏立绘与候选图。
              </p>
              <button disabled className="btn-ghost mt-1.5 w-full cursor-not-allowed py-1.5 opacity-50" title="未实现：质量检测未接入">运行检测</button>
              <DisabledNote />
            </Grp>
          )}
        </>
      )}

      {mode === 'layers' && (
        <>
          <Grp id="dockgroup-autolayer" title="自动分层" meta="引擎：统一分层模型（自研）">
            <LayersPanel showList={false} />
            {layers.length > 0 && <p className="mt-1.5 text-[10px] tabular-nums text-haze-500">结果：{layers.length} 个部件（真实数量）</p>}
          </Grp>
          {pro && (
            <>
              <Grp title="手工拆分">
                <button
                  onClick={() => window.dispatchEvent(new CustomEvent('pygmalion:open-layer-editor'))}
                  disabled={!current?.layersDir || layers.length === 0}
                  className="btn-ghost w-full py-1.5 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  打开手工图层编辑
                </button>
                <p className="mt-1.5 text-[10px] leading-relaxed text-haze-600">使用蒙版加减选拆分为新层、向下合并相邻层、重命名或颜色修补。</p>
              </Grp>
              <Grp title="遮挡补全">
                <p className="text-[10px] leading-relaxed text-haze-600">语义分层自动执行经典补全（Telea / Laplace）并记录 boundary_rgb_mae；学习式权重推理（pix2gestalt）暂未接入。</p>
              </Grp>
            </>
          )}
        </>
      )}

      {mode === 'modeling' && (
        <>
          <Grp id="dockgroup-bind" title="自动绑定">
            <button onClick={onOpenExport} aria-haspopup="dialog" className="btn-primary w-full py-2">
              打开导出构建…
            </button>
            {busyExport && (
              <p className="mt-1.5 flex items-center gap-1.5 text-[10px] text-sakura-600"><Loader2 className="h-3 w-3 animate-spin" /> 构建进行中</p>
            )}
            {exportState.error && <p className="mt-1.5 text-[10px] text-rose-600">{exportState.error}</p>}
            <p className="mt-1.5 text-[10px] leading-relaxed text-haze-600">
              构建入口收敛在「导出与交付」对话框内（唯一启动按钮在导出面板）；自动绑定质量仍需你在真实宿主里验收。
            </p>
          </Grp>
          <Grp title="模型与预览">
            <ParamsPanel showParams={false} />
          </Grp>
          {pro && (
            <>
              <Grp title="建模工具">
                <button
                  onClick={() => window.dispatchEvent(new CustomEvent('pygmalion:open-rig-editor'))}
                  disabled={!rt.modelUrl}
                  className="btn-ghost w-full py-1.5 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  展开手工建模面板
                </button>
                <p className="mt-1.5 text-[10px] leading-relaxed text-haze-600">可编辑网格顶点、变形器层级与关键形状并重编译 .moc3。</p>
              </Grp>
              <Grp title="检查">
                <p className="text-[10px] leading-relaxed text-haze-600">
                  逐层结构检查未接入自动化：请在预览里手动验证变形、穿帮与物理摆动，未验证项不视为通过。
                </p>
              </Grp>
            </>
          )}
        </>
      )}

      {mode === 'animation' && (
        <>
          <Grp title="动作属性">
            <ul className="space-y-1 text-[11px] text-haze-500">
              <li className="flex justify-between"><span>当前表情</span><span className="text-haze-300">{rt.expression}</span></li>
              <li className="flex justify-between"><span>动作组 / 动作数</span><span className="tabular-nums text-haze-300">{rt.motionGroups.length} 组 · {rt.motionCount} 个</span></li>
              <li className="flex justify-between"><span>待机驱动</span><span className={rt.idle ? 'text-mint-600' : ''}>{rt.idle ? '开' : '关'}</span></li>
            </ul>
            <button onClick={() => rt.setIdle(!rt.idle)} className="btn-ghost mt-1.5 w-full py-1.5">{rt.idle ? '关闭待机' : '开启待机'}</button>
            <p className="mt-1.5 text-[10px] leading-relaxed text-haze-600">动作播放与表情切换入口在左 dock；模型与预览设置在「建模」右 dock。</p>
          </Grp>
          {pro && (
            <Grp title="关键帧属性">
              <button className="btn-ghost w-full py-1.5" onClick={() => document.querySelector<HTMLInputElement>('input[aria-label="播放位置"]')?.focus()}>定位到时间轴</button>
            </Grp>
          )}
        </>
      )}

      {mode === 'debug' && (
        <>
          <Grp id="dockgroup-params" title="调试与问题定位">
            <DebugPanel {...debugProps} active={mode === 'debug'} />
          </Grp>
        </>
      )}
    </aside>
  );
}

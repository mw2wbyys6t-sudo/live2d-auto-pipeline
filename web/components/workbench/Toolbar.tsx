import Link from 'next/link';
import type { LucideIcon } from 'lucide-react';
import {
  Box, Bug, Camera, Crop, Download, Eraser, Film, KeyRound, Layers, Lasso,
  LayoutPanelLeft, MousePointer2, Move, Paintbrush, PanelLeft, PanelRight,
  Plus, RefreshCw, Scissors, StopCircle, Wand2,
} from 'lucide-react';
import { useWorkbench } from '../../lib/workbench-context';
import { usePreviewRuntime } from '../../lib/preview-runtime';
import { WORKSPACE_MODES, type WorkspaceMode } from './StageBar';

const MODE_ICONS = { creation: Wand2, layers: Layers, modeling: Box, animation: Film, debug: Bug } as const;

interface ToolbarProps {
  mode: WorkspaceMode;
  onSwitchMode: (mode: WorkspaceMode) => void;
  onOpenExport: () => void;
  onOpenRail: () => void;
  onToggleLeft: () => void;
  onToggleRight: () => void;
  className?: string;
}

function TBtn({ icon: Icon, label, onClick, disabled, title, active, className = '' }: {
  icon: LucideIcon; label: string; onClick?: () => void; disabled?: boolean; title?: string; active?: boolean; className?: string;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      title={title || (disabled ? '未实现：该工具尚未接入' : undefined)}
      className={`flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-[11px] transition-colors ${
        active ? 'bg-mint-500/10 text-mint-600' : 'text-haze-400 hover:bg-black/[0.05] hover:text-haze-200'
      } disabled:cursor-not-allowed disabled:opacity-35 ${className}`}
    >
      <Icon className="h-3.5 w-3.5" />
      {label}
    </button>
  );
}

const Div = () => <span className="mx-0.5 h-4 w-px shrink-0 bg-black/[0.08]" />;

/**
 * 工具栏（草稿第 2 行 36px）：模式切换 + 按模式工具组。
 * 草稿里的选择/画笔类工具照列但置灰，只有真实存在的动作可点。
 */
export default function Toolbar({ mode, onSwitchMode, onOpenExport, onOpenRail, onToggleLeft, onToggleRight, className = '' }: ToolbarProps) {
  const { prompt, generation, generate, current, sourceUpload, layers, segmentation, runSegmentation } = useWorkbench();
  const rt = usePreviewRuntime();
  const canSegment = (!!sourceUpload || !!current?.imagePath) && !segmentation.running && !segmentation.importing;
  const canEditArtwork = !!current?.imageUrl;
  const canEditLayers = !!current?.layersDir && layers.length > 0;
  const canEditRig = !!rt.modelUrl;
  const preferredMotion = rt.motionGroups.find((group) => group !== 'idle') || rt.motionGroups[0];
  const openArtwork = (tool: 'brush' | 'eraser' | 'lasso' | 'crop') => {
    window.dispatchEvent(new CustomEvent('pygmalion:open-artwork-editor', { detail: { tool } }));
  };
  const openLayerEditor = () => window.dispatchEvent(new CustomEvent('pygmalion:open-layer-editor'));
  const openRigEditor = () => window.dispatchEvent(new CustomEvent('pygmalion:open-rig-editor'));
  const focusTimeline = () => window.dispatchEvent(new CustomEvent('pygmalion:focus-animation-editor'));

  return (
    <div className={`studio-tabs flex h-full items-center gap-1 overflow-x-auto border-b border-black/[0.08] bg-ink-900/60 px-2 backdrop-blur ${className}`}>
      {WORKSPACE_MODES.map((item,index) => {
        const Icon = MODE_ICONS[item.id];
        const active = mode === item.id;
        return (
          <button
            key={item.id}
            onClick={() => onSwitchMode(item.id)}
            title={item.hint}
            aria-current={active ? 'step' : undefined}
            className={`flex shrink-0 items-center gap-1.5 rounded-lg px-2 py-1 text-[11px] font-medium transition-colors ${
              active ? 'bg-black/[0.06] text-haze-100 ring-1 ring-inset ring-mint-500/30' : 'text-haze-500 hover:bg-black/[0.04] hover:text-haze-200'
            }`}
          >
            <span className="font-mono">{index+1}</span><Icon className="h-3.5 w-3.5" />
            {item.label}
          </button>
        );
      })}
      {/* 中间工具组独立横向滚动，模式标签与右端按钮保持可见 */}
      <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
      <Div />
      {mode === 'creation' && (
        <>
          <TBtn icon={Paintbrush} label="画笔" disabled={!canEditArtwork} onClick={() => openArtwork('brush')} title={canEditArtwork ? '打开立绘手工编辑器并切换到画笔' : '请先生成或上传立绘'} />
          <TBtn icon={Eraser} label="橡皮" disabled={!canEditArtwork} onClick={() => openArtwork('eraser')} title={canEditArtwork ? '打开立绘手工编辑器并切换到橡皮' : '请先生成或上传立绘'} />
          <TBtn icon={Lasso} label="套索" disabled={!canEditArtwork} onClick={() => openArtwork('lasso')} title={canEditArtwork ? '打开立绘手工编辑器并切换到套索选区' : '请先生成或上传立绘'} />
          <TBtn icon={Crop} label="裁剪" disabled={!canEditArtwork} onClick={() => openArtwork('crop')} title={canEditArtwork ? '打开立绘手工编辑器并切换到裁剪框' : '请先生成或上传立绘'} />
          <Div />
          <TBtn
            icon={Wand2}
            label={generation.running ? '生成中…' : '生成立绘'}
            onClick={() => void generate()}
            disabled={generation.running || !prompt.trim()}
            title={prompt.trim() ? '按当前提示词开始生成' : '先在左 dock 写好角色设定提示词'}
            active={!generation.running && !!prompt.trim()}
          />
          <Link href="/characters" className="flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-[11px] text-haze-400 hover:bg-black/[0.05] hover:text-haze-200">
            <Plus className="h-3.5 w-3.5" /> 角色库
          </Link>
        </>
      )}
      {mode === 'layers' && (
        <>
          <TBtn icon={Plus} label="蒙版拆分" disabled={!canEditLayers} onClick={openLayerEditor} title={canEditLayers ? '展开手工图层编辑（蒙版加减选、拆为新层）' : '请先完成分层或导入 PSD'} />
          <TBtn icon={Layers} label="合并图层" disabled={!canEditLayers} onClick={openLayerEditor} title={canEditLayers ? '展开手工图层编辑（向下合并相邻层）' : '请先完成分层或导入 PSD'} />
          <TBtn icon={Lasso} label="颜色修补" disabled={!canEditLayers} onClick={openLayerEditor} title={canEditLayers ? '展开手工图层编辑（画笔颜色修补）' : '请先完成分层或导入 PSD'} />
          <Div />
          <button
            onClick={() => void runSegmentation()}
            disabled={!canSegment}
            title={canSegment ? '用统一分层模型（自研）对当前立绘重新分层' : '先在「生成」产出一张立绘，或上传一张图片'}
            className="flex shrink-0 items-center gap-1 rounded-lg bg-sakura-500/10 px-2 py-1 text-[11px] text-sakura-600 transition-colors hover:bg-sakura-500/20 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Scissors className={`h-3.5 w-3.5 ${segmentation.running ? 'animate-pulse' : ''}`} /> 自动分层
          </button>
        </>
      )}
      {mode === 'modeling' && (
        <>
          <TBtn icon={Crop} label="编辑网格顶点" disabled={!canEditRig} onClick={openRigEditor} title={canEditRig ? '展开底部手工建模编辑器修改网格顶点' : '请先构建或选择模型'} />
          <TBtn icon={Move} label="变形器编辑" disabled={!canEditRig} onClick={openRigEditor} title={canEditRig ? '展开底部手工建模编辑器调整变形器层级与关键形状' : '请先构建或选择模型'} />
          <Div />
          <TBtn icon={Box} label="自动绑定" onClick={onOpenExport} title="自动绑定入口 = 打开「导出与交付」对话框，构建模型包（唯一启动按钮在导出面板内）" active />
        </>
      )}
      {mode === 'animation' && (
        <>
          <TBtn icon={KeyRound} label="关键帧" onClick={focusTimeline} title="定位到下方时间轴添加/编辑关键帧" />
          <TBtn icon={Film} label="插值与导出" onClick={focusTimeline} title="定位到下方时间轴调整入段插值并导出 motion3.json" />
          <Div />
          <TBtn
            icon={Film}
            label="播放动作"
            onClick={() => preferredMotion && rt.playMotion(preferredMotion)}
            disabled={!preferredMotion}
            title={preferredMotion ? `播放动作组「${preferredMotion}」` : '当前模型没有自带动作文件'}
            active={!!preferredMotion}
          />
        </>
      )}
      {mode === 'debug' && (
        <>
          <TBtn icon={Camera} label="面捕" onClick={() => void rt.toggleTracking()} active={rt.trackingOn} title="开关摄像头面部追踪" />
          <TBtn icon={RefreshCw} label="麦克风" onClick={() => void rt.toggleMic()} active={rt.micOn} title="开关麦克风口型驱动" />
          <TBtn icon={StopCircle} label="停止输入" onClick={rt.stopInputs} disabled={!rt.trackingOn && !rt.micOn} title="停止面捕与麦克风采集" />
          <Div />
          <TBtn icon={RefreshCw} label="重载模型" onClick={rt.reloadModel} title="强制重新加载当前预览模型" />
        </>
      )}
      </div>
      <TBtn icon={LayoutPanelLeft} label="设定" onClick={onToggleLeft} title="显示/收起左侧 dock（窄屏可用）" className="lg:hidden" />
      <TBtn icon={PanelLeft} label="作品" onClick={onOpenRail} title="打开作品库" className="min-[1700px]:hidden" />
      <TBtn icon={PanelRight} label="面板" onClick={onToggleRight} title="显示/收起右侧 dock（窄屏可用）" className="xl:hidden" />
      <Div />
      <Link className="btn-soft shrink-0 text-xs" href="/pet">桌宠</Link>
      <button onClick={onOpenExport} aria-haspopup="dialog" className="btn-mint flex shrink-0 items-center gap-1 px-2.5 py-1 text-[11px]">
        <Download className="h-3.5 w-3.5" /> 导出
      </button>
    </div>
  );
}

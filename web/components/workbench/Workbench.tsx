import { useEffect, useRef, useState, type ReactNode } from 'react';
import Head from 'next/head';
import { useRouter } from 'next/router';
import { Loader2 } from 'lucide-react';
import { APP_NAME } from '../../lib/brand';
import { useWorkbench } from '../../lib/workbench-context';
import { type StageId, type InspectorTab, activeStepLabel, overallProgress } from '../../lib/workbench';
import WorkpieceRail from './WorkpieceRail';
import { WORKSPACE_MODES, type WorkspaceMode } from './StageBar';
import MenuBar, { type ViewMode } from './MenuBar';
import SideNav from './SideNav';
import Toolbar from './Toolbar';
import StatusBar from './StatusBar';
import DockLeft from './DockLeft';
import DockRight from './DockRight';
import BottomBar from './BottomBar';
import GenerateStage from './stages/GenerateStage';
import LayersStage from './stages/LayersStage';
import PreviewStage from './stages/PreviewStage';
import ExportStage from './stages/ExportStage';
import ExportPanel from './panels/ExportPanel';

const ROUTE_STAGES: StageId[] = ['generate', 'layers', 'preview', 'export'];
const ROUTE_TABS: InspectorTab[] = ['prompt', 'layers', 'params', 'export'];

/** 各模式的诚实提示（原文沿用旧版 Workbench，搬进 .chead 芯片行，不删除）。 */
const MODE_NOTES: Record<WorkspaceMode, string> = {
  creation: '选择立绘后点击「手工修图」，可使用画笔、橡皮和选区工具，保留原图。',
  layers: '内置精拆适合正面单人立绘。检查图层边缘与遮挡后进入绑定。自研模型需另配权重。',
  modeling: '从导出面板构建模型后，可在参数面板编辑绑定。手工版本与原模型分开保存，预览效果需单独验证。',
  animation: '在下方时间轴编辑参数关键帧，预览并导出动作。草稿按作品和模型分别保存。',
  debug: '检查模型、网格、参数、动作与物理状态，切换输入源可排查驱动冲突。外部宿主需要单独验证。',
};

function StageShell({ active, children }: { active: boolean; children: ReactNode }) {
  return (
    <div
      className={`absolute inset-0 ${active ? 'stage-enter' : 'invisible pointer-events-none'}`}
      aria-hidden={!active}
    >
      {children}
    </div>
  );
}

export default function Workbench() {
  const router = useRouter();
  const {
    hydrated,
    currentProject,
    projectError,
    setProjectStage,
    worksLoading,
    loadError,
    retryLoad,
    worksError,
    works,
    refreshWorks,
    selectWork,
    startNew,
    stage,
    setStage,
    setInspector,
    generation,
    undo,
    redo,
    saveLayers,
  } = useWorkbench();
  const routeApplied = useRef('');
  const [railOpen, setRailOpen] = useState(false);
  const [mode, setMode] = useState<WorkspaceMode>('creation');
  const [exportOpen, setExportOpen] = useState(false);
  const [viewMode, setViewMode] = useState<ViewMode>('pro');
  const [leftOpen, setLeftOpen] = useState(false);
  const [rightOpen, setRightOpen] = useState(false);
  const exportDialog = useRef<HTMLDialogElement>(null);
  const previousStage = useRef<StageId>('generate');
  const restoredProject = useRef<string | null>(null);
  const requestedProjectMode = useRef<{ projectId?: string; mode: WorkspaceMode } | null>(null);

  const changeMode = (next: WorkspaceMode) => {
    setMode(next);
    const target = WORKSPACE_MODES.find((item) => item.id === next)!;
    setStage(target.stage);
    setInspector(next === 'creation' ? 'prompt' : next === 'layers' ? 'layers' : 'params');
    void setProjectStage(next).catch(() => undefined);
  };

  const previewExport = () => {
    setExportOpen(false);
    changeMode('modeling');
  };

  // 空状态「去写提示词」：宽屏直接聚焦左 dock 的提示词框；窄屏先打开左抽屉再聚焦。
  const focusPrompt = () => {
    setInspector('prompt');
    const focusVisiblePrompt = () => {
      const inputs = Array.from(document.querySelectorAll<HTMLTextAreaElement>('#prompt-input'));
      const target = inputs.find((el) => el.offsetParent !== null);
      if (!target) return false;
      target.focus();
      target.scrollIntoView({ block: 'center' });
      return true;
    };
    if (!focusVisiblePrompt()) {
      setLeftOpen(true);
      window.setTimeout(focusVisiblePrompt, 60);
    }
  };

  // 帮助与图层编辑的键盘入口。只拦本工作台用得到的组合键：
  // 在输入框里按 Ctrl+Z 仍交给浏览器做文本撤销，不抢用户的光标历史。
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'F1') {
        event.preventDefault();
        void router.push('/help');
        return;
      }
      if (!(event.ctrlKey || event.metaKey)) return;
      const target = event.target as HTMLElement | null;
      const typing =
        !!target && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName));
      const key = event.key.toLowerCase();
      if (key === 'z') {
        if (typing) return;
        event.preventDefault();
        if (event.shiftKey) redo();
        else undo();
        return;
      }
      if (key === 'y') {
        if (typing) return;
        event.preventDefault();
        redo();
        return;
      }
      if (key === 's') {
        event.preventDefault();
        void saveLayers();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [router, undo, redo, saveLayers]);

  useEffect(() => {
    if (stage === 'export') {
      setExportOpen(true);
      setStage(previousStage.current);
      return;
    }
    previousStage.current = stage;
    setMode((currentMode) => {
      if (stage === 'generate') return 'creation';
      if (stage === 'layers') return 'layers';
      return ['modeling', 'animation', 'debug'].includes(currentMode) ? currentMode : 'modeling';
    });
  }, [stage, setStage]);

  useEffect(() => {
    const dialog = exportDialog.current;
    if (exportOpen && dialog && !dialog.open) dialog.showModal();
    if (!exportOpen && dialog?.open) dialog.close();
  }, [exportOpen]);

  // 消费工作区入口参数，保留 Provider 使用的 project 和其他未知参数。
  useEffect(() => {
    if (!router.isReady || !hydrated || (router.query.work && worksLoading)) return;
    const routeKey = JSON.stringify(['project', 'mode', 'stage', 'tab', 'work', 'new'].map((key) => router.query[key]));
    if (routeApplied.current === routeKey) return;
    routeApplied.current = routeKey;
    const rawStage = router.query.stage;
    const rawMode = router.query.mode;
    const modeValue = Array.isArray(rawMode) ? rawMode[0] : rawMode;
    const rawTab = router.query.tab;
    const rawWork = router.query.work;
    const rawNew = router.query.new;
    const stageValue = Array.isArray(rawStage) ? rawStage[0] : rawStage;
    const tabValue = Array.isArray(rawTab) ? rawTab[0] : rawTab;
    const workValue = Array.isArray(rawWork) ? rawWork[0] : rawWork;
    const newValue = Array.isArray(rawNew) ? rawNew[0] : rawNew;

    if (newValue === '1') {
      startNew();
    } else if (workValue) {
      const target = works.find((work) => work.id === workValue);
      if (target) selectWork(target.id);
    }
    const requestedMode = WORKSPACE_MODES.find((item) => item.id === modeValue);
    if (requestedMode) {
      const rawProject = router.query.project;
      requestedProjectMode.current = {
        projectId: Array.isArray(rawProject) ? rawProject[0] : rawProject,
        mode: requestedMode.id,
      };
      if (currentProject && restoredProject.current === currentProject.project_id
        && (!requestedProjectMode.current.projectId || requestedProjectMode.current.projectId === currentProject.project_id)) {
        void setProjectStage(requestedMode.id).catch(() => undefined);
        requestedProjectMode.current = null;
      }
    }
    if (stageValue === 'export' || tabValue === 'export') {
      setExportOpen(true);
      if (requestedMode) {
        setMode(requestedMode.id);
        setStage(requestedMode.stage);
      }
    } else if (requestedMode) {
      setMode(requestedMode.id);
      setStage(requestedMode.stage);
    } else if (stageValue && ROUTE_STAGES.includes(stageValue as StageId)) {
      setStage(stageValue as StageId);
    } else if (tabValue && ROUTE_TABS.includes(tabValue as InspectorTab)) {
      setInspector(tabValue as InspectorTab);
    }
    if (stageValue || tabValue || workValue || newValue || modeValue) {
      const query = { ...router.query };
      for (const key of ['stage', 'tab', 'work', 'new', 'mode']) delete query[key];
      void router.replace({ pathname: '/studio', query }, undefined, { shallow: true, scroll: false });
    }
  }, [router, hydrated, works, worksLoading, selectWork, startNew, setStage, setInspector, currentProject, setProjectStage]);

  useEffect(() => {
    if (!router.isReady || !hydrated || !currentProject) return;
    if (restoredProject.current === currentProject.project_id) return;
    const rawProject = router.query.project;
    const projectId = Array.isArray(rawProject) ? rawProject[0] : rawProject;
    if (projectId && projectId !== currentProject.project_id) return;
    restoredProject.current = currentProject.project_id;
    const requested = requestedProjectMode.current;
    const explicitMode = requested && (!requested.projectId || requested.projectId === currentProject.project_id)
      ? requested.mode
      : undefined;
    const next = explicitMode ?? currentProject.stage;
    requestedProjectMode.current = null;
    setMode(next);
    setStage(WORKSPACE_MODES.find((item) => item.id === next)!.stage);
    if (explicitMode) void setProjectStage(next).catch(() => undefined);
  }, [router, hydrated, currentProject, setStage, setProjectStage]);

  const modeLabel = WORKSPACE_MODES.find((item) => item.id === mode)?.label ?? '';

  return (
    <div className="studio-dark app-bg grid h-screen w-full grid-cols-[minmax(0,1fr)] grid-rows-[36px_44px_minmax(0,1fr)_26px] overflow-hidden font-sans text-haze-300 lg:grid-cols-[76px_minmax(0,1fr)]">
      <Head>
        <title>{`${APP_NAME} · 工作台`}</title>
      </Head>
      {/* 键盘用户第一个 Tab 就该能跳过作品栏与工具条直达画布。 */}
      <a
        href="#workbench-main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:text-xs focus:shadow-card"
      >
        跳到主画布
      </a>

      <MenuBar
        viewMode={viewMode}
        onViewModeChange={setViewMode}
        onOpenExport={() => setExportOpen(true)}
        onOpenRail={() => setRailOpen(true)}
        onSwitchMode={changeMode}
      />

      <SideNav className="lg:col-start-1 lg:row-start-2 lg:row-end-5" />

      <Toolbar
        className="col-start-1 row-start-2 lg:col-start-2"
        mode={mode}
        onSwitchMode={changeMode}
        onOpenExport={() => setExportOpen(true)}
        onOpenRail={() => setRailOpen(true)}
        onToggleLeft={() => setLeftOpen(true)}
        onToggleRight={() => setRightOpen(true)}
      />

      <div className="col-start-1 row-start-3 flex min-h-0 min-w-0 lg:col-start-2">
        {/* 作品栏在超宽屏内联，其余宽度走抽屉；入口按钮在工具栏。 */}
        <WorkpieceRail className="hidden min-[1700px]:flex" />
        <DockLeft mode={mode} className="hidden w-[224px] shrink-0 lg:flex" />

        <div className="flex min-w-0 flex-1 flex-col">
          {/* .chead：模式 / 项目 / 进度 + 各模式的诚实提示（文案沿用旧版）。 */}
          <div className="flex shrink-0 items-center gap-2 overflow-x-auto border-b border-black/[0.07] bg-ink-900/40 px-3 py-1.5 text-[11px]">
            <span className="shrink-0 rounded-md bg-black/[0.06] px-1.5 py-0.5 text-haze-200">{modeLabel}</span>
            {currentProject ? (
              <span className="hidden shrink-0 text-haze-500 sm:inline">
                {currentProject.name} <span className="font-mono text-[10px] text-haze-600">{currentProject.project_id}</span>
              </span>
            ) : (
              <span className="hidden shrink-0 text-haze-500 sm:inline">尚未打开项目</span>
            )}
            {generation.running && (
              <span className="flex shrink-0 items-center gap-1.5 text-sakura-600" title={activeStepLabel(generation.steps)}>
                <Loader2 className="h-3 w-3 animate-spin" />
                {activeStepLabel(generation.steps)} {overallProgress(generation.steps)}%
              </span>
            )}
            <p role="status" className="min-w-0 flex-1 truncate text-haze-500" title={MODE_NOTES[mode]}>
              {MODE_NOTES[mode]}
            </p>
          </div>

          {projectError && (
            <p role="alert" className="shrink-0 border-b border-black/[0.07] bg-ink-900/40 px-3 py-1 text-[11px] text-rose-600">
              {projectError}
            </p>
          )}
          {(loadError || worksError) && (
            <div role="alert" className="flex shrink-0 items-center gap-3 border-b border-black/[0.07] bg-ink-900 px-3.5 py-2 text-xs text-sakura-600">
              <span className="min-w-0 flex-1">{[loadError, worksError && `刷新作品失败（${worksError}）`].filter(Boolean).join('；')}</span>
              <button
                className="btn-soft shrink-0 px-2.5 py-1.5"
                disabled={worksLoading}
                onClick={() => {
                  if (loadError) retryLoad();
                  else void refreshWorks();
                }}
              >
                {worksLoading ? '正在重试…' : '重试读取'}
              </button>
            </div>
          )}

          <main id="workbench-main" className="relative min-h-0 flex-1 bg-ink-950/30">
            <StageShell active={stage === 'generate'}>
              <GenerateStage onWritePrompt={focusPrompt} />
            </StageShell>
            <StageShell active={stage === 'layers'}>
              <LayersStage />
            </StageShell>
            <StageShell active={stage === 'preview'}>
              <PreviewStage mode={mode} />
            </StageShell>

            <dialog
              ref={exportDialog}
              onCancel={() => setExportOpen(false)}
              onClose={() => setExportOpen(false)}
              aria-labelledby="workbench-export-title"
              className="h-[85vh] w-[min(1100px,95vw)] max-w-none rounded-2xl border border-black/10 bg-ink-900 p-0 text-haze-300 shadow-2xl backdrop:bg-black/40"
            >
              <div className="flex h-full min-h-0 flex-col">
                <div className="flex shrink-0 items-center justify-between border-b border-black/[0.07] px-4 py-2">
                  <h2 id="workbench-export-title" className="text-sm font-medium">导出与交付</h2>
                  <button onClick={() => setExportOpen(false)} className="btn-soft px-3 py-1.5">关闭导出</button>
                </div>
                <div className="flex min-h-0 flex-1 flex-col overflow-y-auto md:flex-row">
                  <div className="min-h-[320px] min-w-0 flex-1"><ExportStage readOnly onPreview={previewExport} /></div>
                  <div className="w-full shrink-0 overflow-y-auto border-l border-black/[0.07] p-3 md:w-[320px]"><ExportPanel onPreview={previewExport} /></div>
                </div>
              </div>
            </dialog>

            {!hydrated && (
              <div className="absolute inset-0 z-10 flex items-center justify-center bg-ink-950/80 backdrop-blur-sm">
                <span className="flex items-center gap-2 text-xs text-haze-400">
                  <Loader2 className="h-4 w-4 animate-spin text-sakura-600" /> 正在恢复工作台…
                </span>
              </div>
            )}
          </main>

          {mode !== 'layers' && <BottomBar mode={mode} />}
        </div>

        <DockRight
          mode={mode}
          viewMode={viewMode}
          onOpenExport={() => setExportOpen(true)}
          className="hidden w-[268px] shrink-0 xl:flex"
        />
      </div>

      <div className="col-start-1 row-start-4 min-w-0 lg:col-start-2">
        <StatusBar />
      </div>

      {/* 窄屏抽屉：作品库 / 左 dock / 右 dock（对应工具栏三个入口）。 */}
      {railOpen && (
        <>
          <div
            className="fixed inset-0 z-30 bg-[#241634]/25 backdrop-blur-sm min-[1700px]:hidden"
            onClick={() => setRailOpen(false)}
            aria-hidden="true"
          />
          <WorkpieceRail
            className="fixed inset-y-0 left-0 z-40 shadow-2xl shadow-black/20 min-[1700px]:hidden"
            onNavigate={() => setRailOpen(false)}
          />
        </>
      )}
      {leftOpen && (
        <>
          <div
            className="fixed inset-0 z-30 bg-[#241634]/25 backdrop-blur-sm lg:hidden"
            onClick={() => setLeftOpen(false)}
            aria-hidden="true"
          />
          <div className="fixed inset-y-0 left-0 z-40 flex w-[264px] flex-col bg-ink-950/95 shadow-2xl shadow-black/20 lg:hidden">
            <div className="flex shrink-0 items-center justify-between border-b border-black/[0.08] px-2.5 py-1.5 text-[11px] text-haze-400">
              {modeLabel} · 左侧面板
              <button onClick={() => setLeftOpen(false)} className="btn-soft px-2 py-1">收起</button>
            </div>
            <DockLeft mode={mode} className="min-h-0 flex-1 border-r-0" />
          </div>
        </>
      )}
      {rightOpen && (
        <>
          <div
            className="fixed inset-0 z-30 bg-[#241634]/25 backdrop-blur-sm xl:hidden"
            onClick={() => setRightOpen(false)}
            aria-hidden="true"
          />
          <div className="fixed inset-y-0 right-0 z-40 flex w-[264px] flex-col bg-ink-950/95 shadow-2xl shadow-black/20 xl:hidden">
            <div className="flex shrink-0 items-center justify-between border-b border-black/[0.08] px-2.5 py-1.5 text-[11px] text-haze-400">
              {modeLabel} · 右侧面板
              <button onClick={() => setRightOpen(false)} className="btn-soft px-2 py-1">收起</button>
            </div>
            <DockRight mode={mode} viewMode={viewMode} onOpenExport={() => setExportOpen(true)} className="min-h-0 flex-1 border-l-0" />
          </div>
        </>
      )}
    </div>
  );
}

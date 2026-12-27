import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { useRouter } from 'next/router';
import type {
  Project,
  Character,
  ExportDownload,
  ExportFormat,
  ExportJob,
  GenerationRequest,
  GenerationResult,
  GenerationStep,
  GenerationTaskRecord,
  LayerInfo,
  SegmentationMethod,
} from '../types';
import { canvasPresetOf, canvasSize, type CanvasPresetId } from './catalog';
import {
  APIError,
  apiClient,
  getBackendWsUrl,
  modelUrlFromPath,
  outputUrlFromPath,
  progressMessageToStep,
  type ImportResult,
  type SegmentResult,
} from './api-client';

import {
  appendPromptTag as appendPromptTagRaw,
  makeInitialSteps,
  exportProgress,
  settleGenerationSteps,
  readDraft,
  stageForTab,
  tabForStage,
  toLayerInfo,
  workFromRecord,
  workFromResult,
  writeDraft,
  type InspectorTab,
  type StageId,
  type Workpiece,
} from './workbench';
import {
  canRedo as historyCanRedo,
  canUndo as historyCanUndo,
  emptyLayerHistory,
  layersSignature,
  recordEdit,
  redoEdit,
  undoEdit,
  type LayerHistory,
} from './layer-history';
import {
  clearActiveGeneration,
  clearInvalidActiveGeneration,
  createGenerationTaskId,
  INTERRUPTED_GENERATION_MESSAGE,
  pollGenerationTaskRecovery,
  readActiveGeneration,
  requestWithNewTaskId,
  writeActiveGeneration,
} from './generation-task-recovery';

export interface SourceUpload {
  file: File;
  url: string;
  width: number;
  height: number;
}

export interface SegmentationManifest {
  version: string;
  source: string;
  rigReady: boolean;
  qualityReady?: boolean;
  previewReady: boolean;
  missing: string[];
  manualRequired?: string[];
  derivedParts?: string[];
  parser?: string;
  learnedFills?: number;
  refinedPixels?: number;
  geometryStatus?: string;
  geometryReasons?: string[];
  warnings: string[];
  customModels: string[];
  url: string;
}

export interface GenerationState {
  running: boolean;
  steps: GenerationStep[];
  message: string;
  error: string | null;
  /** 当前 HTTP/轮询正在等待的任务 ID；停止等待后仍保留供查询。 */
  taskId?: string;
  /** 失败、中断或停止等待后可原参数重试的请求。 */
  retryableRequest?: GenerationRequest;
  interrupted?: boolean;
  /** 用户主动停止本地等待，不代表后端任务已取消。 */
  waitingStopped?: boolean;
  recovered?: boolean;
}

export interface SegmentationState {
  running: boolean;
  importing: boolean;
  method: SegmentationMethod;
  importPreset: 'minimal' | 'default' | 'full';
  error: string | null;
  manifest: SegmentationManifest | null;
  importSummary: string;
}

export interface ExportState {
  formats: ExportFormat[];
  job: ExportJob | null;
  packingFormat: string | null;
  error: string | null;
  blocker: string;
}

export interface PetState {
  busy: boolean;
  message: string | null;
  running?: boolean;
}

interface WorkbenchValue {
  currentProject: Project | null;
  projectError: string | null;
  openProject: (id: string) => Promise<void>;
  refreshProject: () => Promise<void>;
  setProjectStage: (stage: Project['stage']) => Promise<void>;
  hydrated: boolean;
  works: Workpiece[];
  worksLoading: boolean;
  loadError: string | null;
  retryLoad: () => void;
  worksError: string | null;
  current: Workpiece | null;
  characters: Character[];
  refreshWorks: () => Promise<void>;
  selectWork: (id: string) => void;
  startNew: () => void;
  /** 作品改名（写入后端记录，模型库与左栏共用） */
  renameWork: (id: string, name: string) => Promise<void>;
  /** 设置作品分类（空串 = 未分类） */
  setWorkCategory: (id: string, category: string) => Promise<void>;
  /** 登记一份"已有图片"的作品并跳到分层阶段 */
  startFromImage: (imagePath: string, name?: string, category?: string) => Promise<Workpiece | null>;

  stage: StageId;
  inspector: InspectorTab;
  setStage: (stage: StageId) => void;
  setInspector: (tab: InspectorTab) => void;

  prompt: string;
  setPrompt: (value: string) => void;
  negativePrompt: string;
  setNegativePrompt: (value: string) => void;
  /** 画幅预设（默认竖版 1024×1536，见 catalog.CANVAS_PRESETS）。 */
  canvasPreset: CanvasPresetId;
  setCanvasPreset: (value: CanvasPresetId) => void;
  /** 多候选择优：1 = 关闭。 */
  candidates: number;
  setCandidates: (value: number) => void;
  /** pollinations 随机种子；0 = 每次随机。 */
  pollinationsSeed: number;
  setPollinationsSeed: (value: number) => void;
  consistency: boolean;
  setConsistency: (value: boolean) => void;
  characterId: string;
  setCharacterId: (value: string) => void;
  /** 生图引擎；'auto' = 由后端按优先级自动选择。 */
  engine: string;
  setEngine: (value: string) => void;
  /** 本地引擎底模 / LoRA 文件名；仅 engine 为 comfyui / sd_webui 时生效。 */
  imageModel: string;
  setImageModel: (value: string) => void;
  lora: string;
  setLora: (value: string) => void;
  appendPromptTag: (tag: string) => void;

  generation: GenerationState;
  generate: () => Promise<void>;
  retryGenerate: () => Promise<void>;
  cancelGenerate: () => void;

  layers: LayerInfo[];
  layersLoading: boolean;
  layersError: string | null;
  layersPreviewUrl: string;
  selectedLayerId: string | null;
  selectedLayer: LayerInfo | null;
  setSelectedLayerId: (id: string | null) => void;
  updateLayer: (id: string, patch: Partial<LayerInfo>) => void;
  toggleLayerVisibility: (id: string) => void;
  moveLayer: (fromId: string, toId: string) => void;
  /** 图层编辑撤销/重做：覆盖图层顺序、显隐与透明度，不含像素级编辑 */
  canUndo: boolean;
  canRedo: boolean;
  undo: () => void;
  redo: () => void;
  saveLayers: () => Promise<void>;
  layerSaveState: { busy: boolean; message: string | null };
  sourceUpload: SourceUpload | null;
  setSourceFile: (file: File | null) => void;

  segmentation: SegmentationState;
  setSegmentationMethod: (method: SegmentationMethod) => void;
  setImportPreset: (preset: 'minimal' | 'default' | 'full') => void;
  runSegmentation: () => Promise<void>;
  importPSD: (file: File | null) => Promise<void>;
  importPNGs: (files: FileList | null) => Promise<void>;

  exportState: ExportState;
  toggleExportFormat: (format: ExportFormat) => void;
  /** 导出模型；modelName 决定同一作品下多个模型各自的目录与显示名。 */
  startExport: (modelName?: string) => Promise<void>;
  downloadExport: (download: ExportDownload) => Promise<void>;
  resetExport: () => void;

  pet: PetState;
  launchPet: () => Promise<void>;
}

const WorkbenchContext = createContext<WorkbenchValue | null>(null);

function isWorkpiece(value: Workpiece | null): value is Workpiece {
  return value !== null;
}

function byCreatedDesc(a: Workpiece, b: Workpiece): number {
  return (Date.parse(b.createdAt) || 0) - (Date.parse(a.createdAt) || 0);
}

/** 远端记录是权威元数据，但本地已导出的模型字段不能被它清空。 */
function mergeRemote(local: Workpiece | undefined, remote: Workpiece): Workpiece {
  if (!local) return remote;
  return {
    ...remote,
    prompt: remote.prompt || local.prompt,
    imageUrl: remote.imageUrl || local.imageUrl,
    layersDir: remote.layersDir || local.layersDir,
    psdPath: remote.psdPath || local.psdPath,
    psdUrl: remote.psdUrl || local.psdUrl,
    model3Json: remote.model3Json || local.model3Json,
    model3Url: remote.model3Url || local.model3Url,
    modelDir: remote.modelDir || local.modelDir,
    width: remote.width || local.width,
    height: remote.height || local.height,
    promptSent: remote.promptSent || local.promptSent,
    effectivePrompt: remote.effectivePrompt || local.effectivePrompt,
    promptLang: remote.promptLang || local.promptLang,
    promptMismatch: remote.promptMismatch || local.promptMismatch,
    createdAt: remote.createdAt || local.createdAt,
  };
}

/** 把后端进度事件并入步骤列表：进入下一步时，之前的步骤一律收尾。 */
function mergeStep(steps: GenerationStep[], incoming: GenerationStep): GenerationStep[] {
  const index = steps.findIndex((s) => s.id === incoming.id);
  if (index < 0) return steps;
  return steps.map((step, i): GenerationStep => {
    if (i < index) {
      return step.status === 'done' ? step : { ...step, status: 'done', progress: 100 };
    }
    if (i > index) return step;
    return {
      ...step,
      status: incoming.status,
      progress: incoming.status === 'done' ? 100 : Math.max(step.progress, incoming.progress || 0),
      message: incoming.message || step.message,
    };
  });
}

function finishSteps(steps: GenerationStep[], status: 'done' | 'error' | 'pending'): GenerationStep[] {
  return steps.map((step) => {
    if (status === 'done') return { ...step, status: 'done', progress: 100 };
    if (status === 'error') {
      return step.status === 'active' ? { ...step, status: 'error' } : step;
    }
    return step.status === 'active' ? { ...step, status: 'pending', progress: 0 } : step;
  });
}

function safeFileName(value: string): string {
  return (value || 'character').replace(/[\\/:*?"<>|\s]+/g, '_');
}

const EXPORT_FORMATS: readonly ExportFormat[] = ['live2d-package', 'psd'];
const WORKBENCH_READ_TIMEOUT_MS = 5000;

export function WorkbenchProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const projectId = typeof router.query.project === 'string' ? router.query.project : '';
  const projectIdRef = useRef(projectId);
  projectIdRef.current = projectId;
  const projectVersionRef = useRef(0);
  const projectStageVersionRef = useRef(0);
  const requestedProjectStageRef = useRef<{ id: string; stage: Project['stage'] } | null>(null);
  const projectStageWriteRef = useRef<Promise<void>>(Promise.resolve());
  const [currentProject, setCurrentProject] = useState<Project | null>(null);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const [works, setWorks] = useState<Workpiece[]>([]);
  const [worksLoading, setWorksLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [worksError, setWorksError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const initialLoadedRef = useRef(false);
  const refreshingRef = useRef(false);
  const retryLoad = useCallback(() => setLoadAttempt((attempt) => attempt + 1), []);
  const [currentId, setCurrentId] = useState('');
  const [characters, setCharacters] = useState<Character[]>([]);

  const [stage, setStageState] = useState<StageId>('generate');
  const [inspector, setInspectorState] = useState<InspectorTab>('prompt');
  // 作品 / 当前选中项的镜像：refreshWorks 里要做"本地 id → 后端 id"的对齐，
  // 又不想因为依赖 works/current 让这个回调每次重建成新函数。
  const worksRef = useRef<Workpiece[]>([]);
  const currentRef = useRef<Workpiece | null>(null);

  const [prompt, setPrompt] = useState('');
  const [negativePrompt, setNegativePrompt] = useState('');
  const [canvasPreset, setCanvasPreset] = useState<CanvasPresetId>('portrait');
  const [candidates, setCandidates] = useState(1);
  const [pollinationsSeed, setPollinationsSeed] = useState(0);
  // 是否在生成后做立绘规范化；默认开启，设置页可关闭。
  const [normalizeCanvas, setNormalizeCanvas] = useState(true);
  const [consistency, setConsistency] = useState(true);
  const [characterId, setCharacterId] = useState('');
  // 生图引擎：默认 auto（后端按优先级自动选，行为与旧版一致）。
  // 只有显式选了本地引擎，底模 / LoRA 才随请求下发。
  const [engine, setEngine] = useState('auto');
  const [imageModel, setImageModel] = useState('');
  const [lora, setLora] = useState('');

  const [generation, setGeneration] = useState<GenerationState>({
    running: false,
    steps: makeInitialSteps(),
    message: '',
    error: null,
  });
  const abortRef = useRef<AbortController | null>(null);
  const generationRunRef = useRef(0);
  const generationTaskRef = useRef('');
  const generationRequestRef = useRef<GenerationRequest | null>(null);
  const generationSettledRef = useRef(false);
  const generationRunningRef = useRef(false);
  const localGenerationStartedRef = useRef(false);
  const mountedRef = useRef(true);

  const [layers, setLayers] = useState<LayerInfo[]>([]);
  const [layerSaveState, setLayerSaveState] = useState<{ busy: boolean; message: string | null }>({ busy: false, message: null });
  const [layersLoading, setLayersLoading] = useState(false);
  const [layersError, setLayersError] = useState<string | null>(null);
  const [layersPreviewUrl, setLayersPreviewUrl] = useState('');
  const [selectedLayerId, setSelectedLayerId] = useState<string | null>(null);
  const [layersReloadKey, setLayersReloadKey] = useState(0);
  const [loadedLayersDir, setLoadedLayersDir] = useState('');

  // 图层编辑历史：菜单与快捷键的撤销/重做必须真的能回退，而不是置灰占位。
  // 历史数组放 ref（避免每次编辑都触发额外渲染），只把「能否撤销/重做」的
  // 布尔量放进 state 驱动按钮状态。
  const layersRef = useRef<LayerInfo[]>([]);
  const layerHistoryRef = useRef<LayerHistory>(emptyLayerHistory());
  const [layerHistoryCounts, setLayerHistoryCounts] = useState({ undo: 0, redo: 0 });

  const syncLayerHistory = useCallback((history: LayerHistory) => {
    layerHistoryRef.current = history;
    setLayerHistoryCounts({ undo: history.past.length, redo: history.future.length });
  }, []);

  /** 用一批新图层替换当前图层，并清空历史（切换作品、重新分层后的起点）。 */
  const resetLayers = useCallback(
    (next: LayerInfo[]) => {
      layersRef.current = next;
      setLayers(next);
      syncLayerHistory(emptyLayerHistory());
    },
    [syncLayerHistory],
  );

  /** 所有图层编辑都走这里：先比对内容，真改了才入历史，避免空操作占用撤销栈。 */
  const commitLayers = useCallback(
    (compute: (prev: LayerInfo[]) => LayerInfo[]) => {
      const previous = layersRef.current;
      const next = compute(previous);
      if (next === previous || layersSignature(next) === layersSignature(previous)) return;
      layersRef.current = next;
      setLayers(next);
      syncLayerHistory(recordEdit(layerHistoryRef.current, previous));
    },
    [syncLayerHistory],
  );

  const undoLayerEdit = useCallback(() => {
    const step = undoEdit(layerHistoryRef.current, layersRef.current);
    if (!step) return;
    layersRef.current = step.layers;
    setLayers(step.layers);
    syncLayerHistory(step.history);
  }, [syncLayerHistory]);

  const redoLayerEdit = useCallback(() => {
    const step = redoEdit(layerHistoryRef.current, layersRef.current);
    if (!step) return;
    layersRef.current = step.layers;
    setLayers(step.layers);
    syncLayerHistory(step.history);
  }, [syncLayerHistory]);

  useEffect(() => {
    layersRef.current = layers;
  }, [layers]);

  const [sourceUpload, setSourceUpload] = useState<SourceUpload | null>(null);
  const sourceUploadRef = useRef<SourceUpload | null>(null);

  const [segmentation, setSegmentation] = useState<SegmentationState>({
    running: false,
    importing: false,
    method: 'semantic_auto',
    importPreset: 'default',
    error: null,
    manifest: null,
    importSummary: '',
  });

  const [exportState, setExportState] = useState<ExportState>({
    formats: ['live2d-package'],
    job: null,
    packingFormat: null,
    error: null,
    blocker: '',
  });

  const [pet, setPet] = useState<PetState>({ busy: false, message: null });

  const current = useMemo(
    () => works.find((work) => work.id === currentId) ?? null,
    [works, currentId],
  );
  useEffect(() => {
    worksRef.current = works;
  }, [works]);
  useEffect(() => {
    currentRef.current = current;
  }, [current]);

  const selectedLayer = useMemo(
    () => layers.find((layer) => layer.id === selectedLayerId) ?? null,
    [layers, selectedLayerId],
  );

  const setStage = useCallback((next: StageId) => {
    setStageState(next);
    setInspectorState(tabForStage(next));
  }, []);

  const setInspector = useCallback((next: InspectorTab) => {
    setInspectorState(next);
    setStageState(stageForTab(next));
  }, []);

  const upsertWork = useCallback((work: Workpiece) => {
    setWorks((prev) => {
      const exists = prev.some((item) => item.id === work.id);
      const next = exists ? prev.map((item) => (item.id === work.id ? work : item)) : [work, ...prev];
      return next.sort(byCreatedDesc);
    });
  }, []);

  const refreshWorks = useCallback(async () => {
    if (refreshingRef.current) return;
    refreshingRef.current = true;
    setWorksLoading(true);
    setWorksError(null);
    try {
      const records = await apiClient.listGenerations(50, {
        timeoutMs: WORKBENCH_READ_TIMEOUT_MS,
        throwOnError: true,
      });
      if (!mountedRef.current) return;
      const remote = records.map(workFromRecord).filter(isWorkpiece);
      const prev = worksRef.current;
      const localById = new Map(prev.map((work) => [work.id, work]));
      // 本地刚生成/导入的作品 id 还是"按产物路径推导"的临时值，后端记录则是 w_…；
      // 用产物路径做一次身份对齐，让本地作品接管后端 id，避免同一作品出现两条。
      const localByIdentity = new Map<string, Workpiece>();
      prev.forEach((work) => {
        const key = work.layersDir || work.model3Json || work.imagePath;
        if (key) localByIdentity.set(key, work);
      });
      const merged = remote.map((work) => {
        const local =
          localById.get(work.id) ||
          [work.layersDir, work.model3Json, work.imagePath]
            .map((key) => (key ? localByIdentity.get(key) : undefined))
            .find(Boolean);
        return mergeRemote(local, work);
      });
      const remoteIds = new Set(remote.map((work) => work.id));
      // 导入/上传产生、后端尚未登记的作品必须原样保留。
      const localOnly = prev.filter(
        (work) =>
          !remoteIds.has(work.id) &&
          ![work.layersDir, work.model3Json, work.imagePath].some(
            (key) => key && remote.some((item) => item.layersDir === key || item.model3Json === key || item.imagePath === key),
          ),
      );
      const next = [...merged, ...localOnly].sort(byCreatedDesc);
      setWorks(next);

      // 当前选中项若换了 id（本地临时 id → 后端 id），同步过来，别让右栏空掉。
      const cur = currentRef.current;
      if (cur) {
        const adopted =
          next.find((work) => work.id === cur.id) ||
          next.find(
            (work) =>
              (cur.layersDir && work.layersDir === cur.layersDir) ||
              (cur.model3Json && work.model3Json === cur.model3Json) ||
              (cur.imagePath && work.imagePath === cur.imagePath),
          );
        if (adopted && adopted.id !== cur.id) setCurrentId(adopted.id);
      }
    } catch (err) {
      if (mountedRef.current) {
        setWorksError(err instanceof Error ? err.message : '刷新作品失败');
      }
    } finally {
      refreshingRef.current = false;
      if (mountedRef.current) setWorksLoading(false);
    }
  }, []);

  const loadProject = useCallback(async (id: string, select: boolean) => {
    const version = select ? ++projectVersionRef.current : projectVersionRef.current;
    const stageVersion = projectStageVersionRef.current;
    const isCurrent = () => mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version;
    setProjectError(null);
    try {
      const project = await apiClient.getProject(id);
      if (!isCurrent()) return;
      setCurrentProject((prev) => stageVersion === projectStageVersionRef.current
        ? project : { ...project, stage: requestedProjectStageRef.current?.id === id
          ? requestedProjectStageRef.current.stage : prev?.stage || project.stage });
      if (!select) return;
      setCurrentId('');
      setPrompt(project.profile || '');
      setCharacterId(project.links.character_id || '');
      if (!project.links.work_ids.length) return;
      const records = await apiClient.listGenerations(50, { timeoutMs: WORKBENCH_READ_TIMEOUT_MS, throwOnError: true });
      if (!isCurrent()) return;
      const available = records.map(workFromRecord).filter(isWorkpiece);
      const work = [...project.links.work_ids].reverse()
        .map((workId) => available.find((item) => item.id === workId))
        .find((item) => item !== undefined);
      if (work) {
        upsertWork(work);
        setCurrentId(work.id);
        setPrompt(work.prompt || project.profile);
        setCharacterId(work.characterId || project.links.character_id || '');
        setCanvasPreset(canvasPresetOf(work.width, work.height));
      } else {
        setCurrentId('');
        setPrompt(project.profile || '');
        setCharacterId(project.links.character_id || '');
      }
    } catch (err) {
      if (isCurrent()) setProjectError(err instanceof Error ? err.message : '读取项目失败');
    }
  }, [upsertWork]);

  const openProject = useCallback(async (id: string) => {
    if (projectIdRef.current !== id) {
      await router.push({ pathname: router.pathname, query: { ...router.query, project: id } }, undefined, { shallow: true });
      return;
    }
    await loadProject(id, true);
  }, [router, loadProject]);

  const refreshProject = useCallback(async () => {
    const id = projectIdRef.current;
    if (id) await loadProject(id, false);
  }, [loadProject]);

  const setProjectStage = useCallback(async (nextStage: Project['stage']) => {
    const id = projectIdRef.current;
    if (!id) return;
    const version = projectVersionRef.current;
    const stageVersion = ++projectStageVersionRef.current;
    requestedProjectStageRef.current = { id, stage: nextStage };
    const isCurrent = () => mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version;
    setCurrentProject((prev) => prev ? { ...prev, stage: nextStage } : prev);
    const write = projectStageWriteRef.current.then(async () => {
      if (!isCurrent()) return;
      try {
        const project = await apiClient.updateProject(id, { stage: nextStage });
        if (isCurrent() && projectStageVersionRef.current === stageVersion) {
          setCurrentProject(project);
          setProjectError(null);
        }
      } catch (err) {
        if (isCurrent() && projectStageVersionRef.current === stageVersion) {
          setProjectError(`项目模式保存失败：${err instanceof Error ? err.message : '网络异常'}`);
        }
        throw err;
      }
    });
    projectStageWriteRef.current = write.catch(() => undefined);
    await write;
  }, []);

  const associateWork = useCallback(async (id: string, workId: string, version: number) => {
    if (!id || projectIdRef.current !== id || projectVersionRef.current !== version) return;
    const stageVersion = projectStageVersionRef.current;
    try {
      const project = await apiClient.updateProject(id, { work_id: workId });
      if (mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version) {
        setCurrentProject((prev) => stageVersion === projectStageVersionRef.current
          ? project : { ...project, stage: requestedProjectStageRef.current?.id === id
          ? requestedProjectStageRef.current.stage : prev?.stage || project.stage });
        setProjectError(null);
      }
    } catch (err) {
      if (mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version) {
        setProjectError(`作品已保存，但关联项目失败：${err instanceof Error ? err.message : '网络异常'}`);
      }
    }
  }, []);

  useEffect(() => {
    if (!hydrated || !router.isReady) return;
    projectVersionRef.current += 1;
    requestedProjectStageRef.current = null;
    localGenerationStartedRef.current = false;
    generationRunRef.current += 1;
    generationRunningRef.current = false;
    abortRef.current?.abort();
    generationRequestRef.current = null;
    setGeneration({ running: false, steps: makeInitialSteps(), message: '', error: null });
    setSegmentation((prev) => ({ ...prev, running: false, importing: false, error: null, manifest: null, importSummary: '' }));
    setExportState((prev) => ({ ...prev, job: null, packingFormat: null, error: null, blocker: '' }));
    setCurrentProject(null);
    setProjectError(null);
    if (!projectId) return;
    setCurrentId('');
    setPrompt('');
    setNegativePrompt('');
    setCharacterId('');
    setSourceUpload((prev) => { if (prev) URL.revokeObjectURL(prev.url); return null; });
    void loadProject(projectId, true);
    return () => { projectVersionRef.current += 1; };
  }, [hydrated, router.isReady, projectId, loadProject]);

  const stageRef = useRef<StageId>('generate');
  stageRef.current = stage;

  const completeGeneration = useCallback(
    (result: GenerationResult, prompt: string, recovered: boolean) => {
      if (generationSettledRef.current) return;
      generationSettledRef.current = true;
      generationRunningRef.current = false;
      const taskId = generationTaskRef.current;
      const requestProjectId = generationRequestRef.current?.projectId;
      const projectVersion = projectVersionRef.current;
      const requestPrompt = generationRequestRef.current?.prompt || prompt;
      const work = workFromResult(result, result.promptUser || requestPrompt);
      if (work) {
        upsertWork(work);
        setCurrentId(work.id);
        if (stageRef.current === 'generate') setStage(work.layersDir ? 'layers' : 'generate');
      }
      setGeneration((prev) => ({
        ...prev,
        running: false,
        error: null,
        interrupted: false,
        waitingStopped: false,
        recovered,
        retryableRequest: undefined,
        message: result.incomplete
          ? `已保留部分产物：${result.incompleteReason || '后续阶段未完成'}`
          : result.fallback
            ? `已生成占位图：${result.fallbackReason || 'AI 图像生成未完成'}`
            : recovered ? '已恢复上次生成结果' : '生成完成',
        steps: settleGenerationSteps(prev.steps, result),
      }));
      generationRequestRef.current = null;
      clearActiveGeneration(taskId);
      void refreshWorks();
      if (work && requestProjectId && requestProjectId === projectIdRef.current) {
        const isCurrent = () => mountedRef.current && projectIdRef.current === requestProjectId
          && projectVersionRef.current === projectVersion;
        void (async () => {
          try {
            if (!isCurrent()) return;
            await apiClient.updateProject(requestProjectId, { work_id: work.id });
            if (isCurrent()) await refreshProject();
          } catch (err) {
            if (isCurrent()) {
              setProjectError(`生成已完成，项目关联失败：${err instanceof Error ? err.message : '网络异常'}`);
            }
          }
        })();
      }
    },
    [upsertWork, refreshWorks, refreshProject, setStage],
  );

  // ---------- 首次加载：后端历史 + 草稿 ----------
  useEffect(() => {
    let cancelled = false;
    const draft = readDraft();
    setWorksLoading(true);
    setWorksError(null);
    (async () => {
      // 设置页的默认画幅/候选数/种子只作首屏兜底：读不到（旧后端/超时）就
      // 用内置默认值，不能因为设置接口慢而卡住整个工作台。
      const results = await Promise.allSettled([
        apiClient.getCharacters(WORKBENCH_READ_TIMEOUT_MS),
        apiClient.getLatestGeneration({ timeoutMs: WORKBENCH_READ_TIMEOUT_MS, throwOnError: true }),
        apiClient.listGenerations(50, { timeoutMs: WORKBENCH_READ_TIMEOUT_MS, throwOnError: true }),
        apiClient.getSettings(WORKBENCH_READ_TIMEOUT_MS, false),
      ]);
      if (cancelled) return;
      const [charsResult, latestResult, recordsResult, settingsResult] = results;
      const labels = ['角色', '最近作品', '作品历史', '默认设置'];
      const failures = results.flatMap((result, index) =>
        result.status === 'rejected'
          ? [`${labels[index]}读取失败（${result.reason instanceof Error ? result.reason.message : '网络异常'}）`]
          : [],
      );
      setLoadError(failures.length ? failures.join('；') : null);
      const latest = latestResult.status === 'fulfilled' ? latestResult.value : null;
      const records = recordsResult.status === 'fulfilled' ? recordsResult.value : [];
      const settings = settingsResult.status === 'fulfilled' ? settingsResult.value : null;
      const list = records.map(workFromRecord).filter(isWorkpiece);
      if (latest) {
        const latestWork = workFromRecord(latest);
        if (latestWork && !list.some((work) => work.id === latestWork.id)) {
          list.unshift(latestWork);
        }
      }
      if (charsResult.status === 'fulfilled') setCharacters(charsResult.value);
      setWorks((prev) => {
        const remoteById = new Map(list.map((work) => [work.id, work]));
        const merged = prev.map((work) => {
          const remote = remoteById.get(work.id);
          remoteById.delete(work.id);
          return remote ? mergeRemote(work, remote) : work;
        });
        return [...merged, ...remoteById.values()].sort(byCreatedDesc);
      });
      setWorksLoading(false);
      if (initialLoadedRef.current) return;
      initialLoadedRef.current = true;

      const wanted =
        (draft.currentId && list.find((work) => work.id === draft.currentId)) || list[0] || null;
      if (wanted) {
        setCurrentId(wanted.id);
        setPrompt(draft.prompt !== undefined ? draft.prompt : wanted.prompt);
        setCharacterId(wanted.characterId);
        setCanvasPreset(canvasPresetOf(wanted.width, wanted.height));
      } else {
        setPrompt(draft.prompt ?? '');
        setCharacterId(draft.characterId ?? '');
      }
      if (draft.negativePrompt !== undefined) setNegativePrompt(draft.negativePrompt);
      if (draft.canvasPreset) {
        setCanvasPreset(draft.canvasPreset);
      } else if (settings) {
        setCanvasPreset(canvasPresetOf(settings.generation.width, settings.generation.height));
      }
      setCandidates(draft.candidates ?? settings?.generation.candidates ?? 1);
      setPollinationsSeed(draft.pollinationsSeed ?? settings?.generation.pollinations_seed ?? 0);
      setNormalizeCanvas(settings?.generation.normalize ?? true);
      if (draft.consistency !== undefined) setConsistency(draft.consistency);
      const nextStage = draft.stage ?? 'generate';
      setStageState(nextStage);
      setInspectorState(draft.inspector ?? tabForStage(nextStage));
      setHydrated(true);
    })().catch((err) => {
      if (!cancelled) {
        setLoadError(err instanceof Error ? err.message : '恢复工作台失败');
        setWorksLoading(false);
        setHydrated(true);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [loadAttempt]);

  // ---------- 草稿持久化 ----------
  useEffect(() => {
    if (!hydrated) return;
    writeDraft({
      prompt,
      negativePrompt,
      canvasPreset,
      candidates,
      pollinationsSeed,
      consistency,
      characterId,
      stage,
      inspector,
      currentId: current?.id || '',
    });
  }, [
    hydrated,
    prompt,
    negativePrompt,
    canvasPreset,
    candidates,
    pollinationsSeed,
    consistency,
    characterId,
    stage,
    inspector,
    current?.id,
  ]);

  useEffect(() => {
    function applyManualLayers(event: Event) {
      const { sourceDir, layersDir, workId } = (event as CustomEvent).detail ?? {};
      if (!sourceDir || typeof layersDir !== 'string' || !layersDir) return;
      setWorks(prev => prev.map(work => work.id === (workId || current?.id) && work.layersDir === sourceDir
        ? { ...work, layersDir, models: [], model3Json: '', model3Url: '', modelDir: '', psdPath: '', psdUrl: '' }
        : work));
    }
    window.addEventListener('manual-layers-saved', applyManualLayers);
    return () => window.removeEventListener('manual-layers-saved', applyManualLayers);
  }, [current?.id]);

  // ---------- 图层索引 ----------
  useEffect(() => {
    const dir = current?.layersDir || '';
    setLoadedLayersDir('');
    setLayerSaveState({ busy: false, message: null });
    if (!dir) {
      resetLayers([]);
      setLayersPreviewUrl('');
      setLayersError(null);
      setLayersLoading(false);
      return;
    }
    let cancelled = false;
    setLayersLoading(true);
    setLayersError(null);
    const width = current?.width || 1024;
    const height = current?.height || 1024;
    apiClient
      .listLayers(dir)
      .then((index) => {
        if (cancelled) return;
        const actualWidth = index.canvas_width || width;
        const actualHeight = index.canvas_height || height;
        if (actualWidth !== width || actualHeight !== height) {
          setWorks((prev) => prev.map((work) => work.layersDir === dir ? { ...work, width: actualWidth, height: actualHeight } : work));
        }
        const ordered = [...index.layers].sort((a, b) => (a.draw_index ?? 0) - (b.draw_index ?? 0));
        resetLayers(
          toLayerInfo(
            ordered,
            actualWidth,
            actualHeight,
          ),
        );
        setLoadedLayersDir(dir);
        setLayersPreviewUrl(index.preview_url || '');
        setSelectedLayerId(null);
      })
      .catch((err) => {
        if (cancelled) return;
        resetLayers([]);
        setLayersPreviewUrl('');
        setLayersError(err instanceof Error ? err.message : '读取图层失败');
      })
      .finally(() => {
        if (!cancelled) setLayersLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [current?.layersDir, current?.width, current?.height, layersReloadKey]);

  useEffect(() => {
    sourceUploadRef.current = sourceUpload;
  }, [sourceUpload]);

  useEffect(() => {
    return () => {
      if (sourceUploadRef.current) URL.revokeObjectURL(sourceUploadRef.current.url);
      abortRef.current?.abort();
    };
  }, []);

  const setSourceFileState = useCallback((file: File | null) => {
    if (!file) {
      setSourceUpload((prev) => {
        if (prev) URL.revokeObjectURL(prev.url);
        return null;
      });
      return;
    }
    const url = URL.createObjectURL(file);
    setSourceUpload((prev) => {
      if (prev) URL.revokeObjectURL(prev.url);
      return { file, url, width: 0, height: 0 };
    });
    const img = new Image();
    img.onload = () => {
      setSourceUpload((prev) =>
        prev && prev.url === url
          ? { ...prev, width: img.naturalWidth || 0, height: img.naturalHeight || 0 }
          : prev,
      );
    };
    img.src = url;
  }, []);

  // ---------- 作品选择 ----------
  const selectWork = useCallback(
    (id: string) => {
      const work = works.find((item) => item.id === id);
      if (!work) return;
      setCurrentId(work.id);
      setPrompt(work.prompt);
      setCharacterId(work.characterId);
      setCanvasPreset(canvasPresetOf(work.width, work.height));
      setSourceFileState(null);
      // 同一阶段在新作品上未必有产物：能留就留，留不住退到最近的可展示阶段。
      const target: StageId =
        stage === 'layers'
          ? work.layersDir
            ? 'layers'
            : 'generate'
          : stage === 'preview'
            ? work.model3Url
              ? 'preview'
              : work.layersDir
                ? 'layers'
                : 'generate'
            : stage === 'export'
              ? work.model3Url || work.layersDir
                ? 'export'
                : 'generate'
              : 'generate';
      if (target !== stage) setStage(target);
    },
    [works, stage, setStage, setSourceFileState],
  );

  const startNew = useCallback(() => {
    setCurrentId('');
    setPrompt('');
    setNegativePrompt('');
    setCharacterId('');
    setSourceFileState(null);
    setSelectedLayerId(null);
    setStage('generate');
  }, [setStage, setSourceFileState]);

  // ---------- 作品元数据（命名 / 分类） ----------
  const renameWork = useCallback(
    async (id: string, name: string) => {
      setWorks((prev) => prev.map((work) => (work.id === id ? { ...work, name } : work)));
      try {
        await apiClient.updateWork(id, { name });
      } catch {
        // 后端没写成功就回源，避免界面显示一个并不存在的名字。
        void refreshWorks();
      }
    },
    [refreshWorks],
  );

  const setWorkCategory = useCallback(
    async (id: string, category: string) => {
      setWorks((prev) => prev.map((work) => (work.id === id ? { ...work, category } : work)));
      try {
        await apiClient.updateWork(id, { category });
      } catch {
        void refreshWorks();
      }
    },
    [refreshWorks],
  );

  /** 「已有图片」链路：登记作品 → 选中它 → 直接进分层阶段。 */
  const startFromImage = useCallback(
    async (imagePath: string, name = '', category = '') => {
      const id = projectIdRef.current;
      const version = projectVersionRef.current;
      const record = await apiClient.createWork(imagePath, name, category, id || undefined);
      if (projectIdRef.current !== id || projectVersionRef.current !== version) return null;
      const work = record ? workFromRecord(record) : null;
      if (work) {
        upsertWork(work);
        setCurrentId(work.id);
        setPrompt(work.prompt);
        setCharacterId(work.characterId);
        setSourceFileState(null);
        setStage('layers');
        await associateWork(id, work.id, version);
      }
      return work;
    },
    [upsertWork, setStage, setSourceFileState, associateWork],
  );

  // ---------- 生成 / 恢复 ----------
  const executeGeneration = useCallback(
    async (sourceRequest: GenerationRequest) => {
      if (generationRunningRef.current) return;
      const request = { ...sourceRequest, prompt: sourceRequest.prompt.trim() };
      if (!request.prompt || (request.projectId || '') !== projectIdRef.current) return;
      const projectVersion = projectVersionRef.current;

      const runId = ++generationRunRef.current;
      localGenerationStartedRef.current = true;
      const taskId = request.taskId?.trim() || createGenerationTaskId();
      request.taskId = taskId;
      const controller = new AbortController();
      abortRef.current = controller;
      generationTaskRef.current = taskId;
      generationRequestRef.current = request;
      generationSettledRef.current = false;
      generationRunningRef.current = true;
      writeActiveGeneration({ taskId, request });
      setGeneration({
        running: true,
        steps: makeInitialSteps(),
        message: '已提交生成任务…',
        error: null,
        taskId,
        retryableRequest: request,
        interrupted: false,
        waitingStopped: false,
        recovered: false,
      });

      const isCurrent = () => generationRunRef.current === runId && mountedRef.current
        && projectIdRef.current === (request.projectId || '') && projectVersionRef.current === projectVersion;
      try {
        const result = await apiClient.generateStream(
          request,
          (step) => {
            if (!isCurrent() || controller.signal.aborted) return;
            setGeneration((prev) => {
              if (!prev.running || prev.taskId !== taskId) return prev;
              return {
                ...prev,
                steps: mergeStep(prev.steps, step),
                message: step.message || prev.message,
              };
            });
          },
          controller.signal,
        );
        if (!isCurrent() || controller.signal.aborted) return;
        completeGeneration(result, request.prompt, false);
      } catch (err) {
        if (!isCurrent()) return;
        if (controller.signal.aborted && !(err instanceof APIError && err.status === 408)) {
          generationRunningRef.current = false;
          setGeneration((prev) => ({
            ...prev,
            running: false,
            error: null,
            interrupted: false,
            waitingStopped: true,
            message: `已停止等待，后端可能仍在生成；任务 ID：${taskId}。刷新页面可查询/恢复。`,
            steps: finishSteps(prev.steps, 'pending'),
          }));
          return;
        }
        generationRunningRef.current = false;
        const errorTaskId =
          err && typeof err === 'object' && 'data' in err
            ? (err as { data?: { data?: { task_id?: unknown }; task_id?: unknown } }).data
                ?.data?.task_id ??
              (err as { data?: { task_id?: unknown } }).data?.task_id
            : undefined;
        if (typeof errorTaskId === 'string' && errorTaskId) generationTaskRef.current = errorTaskId;
        setGeneration((prev) => ({
          ...prev,
          running: false,
          message: '',
          error: err instanceof Error ? err.message : '生成失败',
          retryableRequest: request,
          interrupted: false,
          waitingStopped: false,
          steps: finishSteps(prev.steps, 'error'),
        }));
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
      }
    },
    [completeGeneration],
  );

  const generate = useCallback(async () => {
    if (generationRunningRef.current) return;
    const text = prompt.trim();
    if (!text) return;
    const { width, height } = canvasSize(canvasPreset);
    const request: GenerationRequest = {
      prompt: text,
      projectId: projectId || undefined,
      negativePrompt: negativePrompt.trim() || undefined,
      width,
      height,
      seed: pollinationsSeed > 0 ? pollinationsSeed : undefined,
      characterConsistency: consistency,
      characterId: consistency && characterId ? characterId : undefined,
      engine: engine === 'auto' ? undefined : engine,
      // 底模 / LoRA / 模型名只在对应引擎上有意义；后端会拒掉不匹配的组合。
      model: engine === 'auto' ? undefined : imageModel.trim() || undefined,
      lora: engine === 'auto' ? undefined : lora.trim() || undefined,
      candidates: candidates > 1 ? candidates : undefined,
      normalizeCanvas,
    };
    await executeGeneration(request);
  }, [
    projectId,
    prompt,
    negativePrompt,
    canvasPreset,
    candidates,
    pollinationsSeed,
    normalizeCanvas,
    consistency,
    characterId,
    engine,
    imageModel,
    lora,
    executeGeneration,
  ]);

  const retryGenerate = useCallback(async () => {
    const request = generationRequestRef.current || generation.retryableRequest;
    if (!request || generationRunningRef.current) return;
    // 旧 ID 可能已 failed/interrupted；即使旧任务仍在后端执行，也绝不复用。
    await executeGeneration(requestWithNewTaskId(request, createGenerationTaskId()));
  }, [generation.retryableRequest, executeGeneration]);

  const cancelGenerate = useCallback(() => {
    if (!generationRunningRef.current) return;
    // 先递增 run，确保 fetch abort 的 catch 不会把“停止等待”覆盖成普通失败。
    generationRunRef.current += 1;
    generationRunningRef.current = false;
    abortRef.current?.abort();
    abortRef.current = null;
    const taskId = generationTaskRef.current;
    setGeneration((prev) => ({
      ...prev,
      running: false,
      error: null,
      interrupted: false,
      waitingStopped: true,
      message: `已停止等待，后端可能仍在生成；任务 ID：${taskId || '未知'}。刷新页面可查询/恢复。`,
      steps: finishSteps(prev.steps, 'pending'),
    }));
  }, []);

  // 挂载恢复：只 GET 既有任务，不重新 POST。StrictMode 第二次 effect 会接管
  // 同一 taskId；第一次的 cancelled/ref 检查保证只有一个轮询能结算结果。
  useEffect(() => {
    if (!hydrated || !router.isReady || localGenerationStartedRef.current) return;
    const stored = readActiveGeneration();
    if (!stored) return;
    const { taskId, request } = stored;
    if ((request.projectId || '') !== projectId) return;
    const projectVersion = projectVersionRef.current;
    const runId = ++generationRunRef.current;
    const controller = new AbortController();
    let cancelled = false;
    const isCurrent = () => !cancelled && !controller.signal.aborted && generationRunRef.current === runId
      && projectIdRef.current === (request.projectId || '') && projectVersionRef.current === projectVersion;

    generationTaskRef.current = taskId;
    generationRequestRef.current = request;
    generationSettledRef.current = false;
    generationRunningRef.current = true;
    abortRef.current = controller;
    setGeneration({
      running: true,
      steps: makeInitialSteps(),
      message: '正在恢复上次生成任务…',
      error: null,
      taskId,
      retryableRequest: request,
      interrupted: false,
      waitingStopped: false,
      recovered: true,
    });

    void pollGenerationTaskRecovery({
      taskId,
      getTask: (id) => apiClient.getGenerationTask(id),
      signal: controller.signal,
      onActive: (task) => {
        if (!isCurrent()) return;
        const step = progressMessageToStep(task.stage, task.progress, task.message);
        setGeneration((prev) => ({
          ...prev,
          running: true,
          error: null,
          recovered: true,
          taskId,
          steps: mergeStep(prev.steps, step),
          message: task.message || '正在恢复生成进度…',
        }));
      },
      onQueryError: () => {
        if (!isCurrent()) return;
        setGeneration((prev) => ({
          ...prev,
          message: '暂时无法查询任务状态，将每 2 秒自动重试；请保持页面打开。',
        }));
      },
    }).then((outcome) => {
      if (!isCurrent()) return;
      generationRunningRef.current = false;
      switch (outcome.kind) {
        case 'succeeded': {
          try {
            const result = apiClient.mapGenerationTaskResult(outcome.task);
            completeGeneration(result, request.prompt, true);
          } catch (err) {
            setGeneration((prev) => ({
              ...prev,
              running: false,
              error: err instanceof Error ? err.message : '恢复生成结果失败，请先在作品列表确认',
              retryableRequest: request,
              steps: finishSteps(prev.steps, 'error'),
            }));
          }
          break;
        }
        case 'failed':
          clearActiveGeneration(taskId);
          setGeneration((prev) => ({
            ...prev,
            running: false,
            message: '',
            error: outcome.task.error_safe || outcome.task.message || '生成失败',
            retryableRequest: request,
            interrupted: false,
            waitingStopped: false,
            steps: finishSteps(prev.steps, 'error'),
          }));
          break;
        case 'interrupted':
          clearActiveGeneration(taskId);
          setGeneration((prev) => ({
            ...prev,
            running: false,
            message: '',
            error:
              outcome.task.error_safe ||
              outcome.task.message ||
              INTERRUPTED_GENERATION_MESSAGE,
            retryableRequest: request,
            interrupted: true,
            waitingStopped: false,
            steps: finishSteps(prev.steps, 'error'),
          }));
          break;
        case 'not_found':
          clearActiveGeneration(taskId);
          setGeneration((prev) => ({
            ...prev,
            running: false,
            message: '上次任务记录已不存在，可重新生成。',
            error: null,
            taskId: undefined,
            steps: finishSteps(prev.steps, 'pending'),
          }));
          break;
        case 'invalid_status':
          clearActiveGeneration(taskId);
          setGeneration((prev) => ({
            ...prev,
            running: false,
            error: `无法识别的任务状态：${outcome.task.status}`,
            retryableRequest: request,
            steps: finishSteps(prev.steps, 'error'),
          }));
          break;
        case 'cancelled':
          break;
      }
    });

    return () => {
      cancelled = true;
      controller.abort();
      if (abortRef.current === controller) abortRef.current = null;
    };
    // hydrated 只在首屏历史加载完成后翻转一次；恢复不能因 prompt/stage 变化重启。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hydrated, router.isReady, projectId]);

  // 存储损坏单独清理，且不依赖恢复请求；没有活动记录时不产生任何 GET/POST。
  useEffect(() => {
    if (hydrated) clearInvalidActiveGeneration();
  }, [hydrated]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      generationRunRef.current += 1;
      generationRunningRef.current = false;
    };
  }, []);

  // ---------- 图层编辑 ----------
  const updateLayer = useCallback((id: string, patch: Partial<LayerInfo>) => {
    commitLayers((prev) => prev.map((layer) => (layer.id === id ? { ...layer, ...patch } : layer)));
  }, [commitLayers]);

  const toggleLayerVisibility = useCallback((id: string) => {
    commitLayers((prev) =>
      prev.map((layer) => (layer.id === id ? { ...layer, visible: !layer.visible } : layer)),
    );
  }, [commitLayers]);

  const moveLayer = useCallback((fromId: string, toId: string) => {
    if (fromId === toId) return;
    commitLayers((prev) => {
      const from = prev.findIndex((layer) => layer.id === fromId);
      const to = prev.findIndex((layer) => layer.id === toId);
      if (from < 0 || to < 0) return prev;
      const next = [...prev];
      const [moved] = next.splice(from, 1);
      next.splice(to, 0, moved);
      return next.map((layer, i) => ({ ...layer, index: i }));
    });
  }, [commitLayers]);

  const saveLayers = useCallback(async () => {
    if (!current?.layersDir || loadedLayersDir !== current.layersDir || layersLoading || layerSaveState.busy) return;
    setLayerSaveState({ busy: true, message: null });
    try {
      await apiClient.saveLayerEdits(current.layersDir, layers.map(({ name, visible, opacity }) => ({ name, visible, opacity })), current.width || 1024, current.height || 1024);
      setLayerSaveState({ busy: false, message: '图层顺序、显隐和透明度已保存。' });
    } catch (err) {
      setLayerSaveState({ busy: false, message: err instanceof Error ? err.message : '保存图层失败' });
    }
  }, [current, layers, layerSaveState.busy, loadedLayersDir, layersLoading]);

  const setSegmentationMethod = useCallback((method: SegmentationMethod) => {
    setSegmentation((prev) => ({ ...prev, method }));
  }, []);

  const setImportPreset = useCallback((importPreset: 'minimal' | 'default' | 'full') => {
    setSegmentation((prev) => ({ ...prev, importPreset }));
  }, []);

  // ---------- 分层 ----------
  const runSegmentation = useCallback(async () => {
    if (segmentation.running) return;
    const work = current;
    const id = projectIdRef.current;
    const version = projectVersionRef.current;
    const isCurrent = () => mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version;
    const upload = sourceUpload;
    setSegmentation((prev) => ({ ...prev, running: true, error: null }));
    try {
      let imagePath = '';
      let imageUrl = '';
      if (upload) {
        const uploaded = await apiClient.uploadImage(upload.file);
        imagePath = uploaded.path;
        imageUrl = uploaded.url;
      } else if (work?.imagePath) {
        imagePath = work.imagePath;
        imageUrl = work.imageUrl;
      }
      if (!imagePath) {
        throw new Error('还没有可分层的主图：先在「生成」产出一张立绘，或在右侧上传图片。');
      }
      // 上传出来的新图片先在后端登记成作品：否则它只活在前端内存里，
      // 后续导出模型时没有可挂载的作品，刷新一次就丢。
      let registeredId = '';
      let registeredName = '';
      let registeredCategory = '';
      if (!work) {
        try {
          const created = await apiClient.createWork(imagePath, '', '', id || undefined);
          registeredId = created?.id || '';
          registeredName = created?.name || '';
          registeredCategory = created?.category || '';
        } catch (err) {
          if (id) throw err;
          registeredId = '';
        }
      }
      if (!isCurrent()) return;
      const result: SegmentResult = await apiClient.segmentImage(imagePath, segmentation.method, id || undefined);
      if (!isCurrent()) return;
      const width = upload?.width || work?.width || 1024;
      const height = upload?.height || work?.height || 1024;
      resetLayers(toLayerInfo(result.layers || [], width, height));
      setLayersPreviewUrl(result.composite_preview || '');
      setSelectedLayerId(null);
      const psdFailed = result.psd_success === false && !!result.psd_url;
      setSegmentation((prev) => ({
        ...prev,
        importSummary: '',
        manifest: {
          version: result.manifest_version || '',
          source: result.source || result.method || segmentation.method,
          rigReady: !!result.rig_ready,
          qualityReady: result.quality_ready,
          previewReady: !!result.preview_ready,
          missing: result.missing_required || [],
          manualRequired: result.manual_required,
          derivedParts: result.derived_parts,
          parser: result.parsing?.backend,
          learnedFills: result.learned_fills,
          refinedPixels: Object.values(result.parsing?.changed ?? {}).reduce((a,b)=>a+b,0),
          geometryStatus: result.geometry_quality?.status,
          geometryReasons: result.geometry_quality?.reasons,
          warnings: result.warnings || [],
          customModels: result.custom_models || [],
          url: result.manifest_url || '',
        },
        error: psdFailed ? '分层完成，但 PSD 写出失败 —— 可在导出面板重试。' : null,
      }));
      const nextWork: Workpiece = work
        ? {
            ...work,
            imagePath,
            imageUrl: imageUrl || work.imageUrl,
            layersDir: result.layers_dir || work.layersDir,
            psdPath: result.psd_path || work.psdPath,
            psdUrl: result.psd_url || work.psdUrl,
            width,
            height,
          }
        : {
            id: registeredId || result.layers_dir || `upload-${Date.now()}`,
            name: registeredName,
            category: registeredCategory,
            models: [],
            source: 'upload',
            characterId: '',
            prompt: '',
            imagePath,
            imageUrl,
            layersDir: result.layers_dir || '',
            psdPath: result.psd_path || '',
            psdUrl: result.psd_url || '',
            model3Json: '',
            model3Url: '',
            modelDir: '',
            width,
            height,
            promptSent: '',
            effectivePrompt: '',
            promptLang: '',
            promptMismatch: false,
            fallback: false,
            fallbackReason: '',
            incomplete: false,
            incompleteReason: '',
            sizeDowngraded: false,
            createdAt: new Date().toISOString(),
          };
      upsertWork(nextWork);
      setCurrentId(nextWork.id);
      setSourceFileState(null);
      setLayersReloadKey((key) => key + 1);
      setStage('layers');
      await associateWork(id, nextWork.id, version);
      void refreshWorks();
    } catch (err) {
      if (!isCurrent()) return;
      setSegmentation((prev) => ({
        ...prev,
        error: err instanceof Error ? err.message : '分层失败',
      }));
    } finally {
      if (isCurrent()) setSegmentation((prev) => ({ ...prev, running: false }));
    }
  }, [segmentation.running, segmentation.method, current, sourceUpload, upsertWork, setStage, setSourceFileState, associateWork, refreshWorks]);

  const applyImportResult = useCallback(
    (result: ImportResult) => {
      const width = result.canvas?.[0] || 1024;
      const height = result.canvas?.[1] || 1024;
      const work: Workpiece = {
        id: result.layers_dir || `import-${Date.now()}`,
        name: '',
        category: '',
        models: [],
        source: 'upload',
        characterId: '',
        prompt: '',
        imagePath: '',
        imageUrl: '',
        layersDir: result.layers_dir || '',
        psdPath: '',
        psdUrl: result.psd_url || '',
        model3Json: '',
        model3Url: '',
        modelDir: '',
        width,
        height,
        promptSent: '',
        effectivePrompt: '',
        promptLang: '',
        promptMismatch: false,
        fallback: false,
        fallbackReason: '',
        incomplete: false,
        incompleteReason: '',
        sizeDowngraded: false,
        createdAt: new Date().toISOString(),
      };
      upsertWork(work);
      setCurrentId(work.id);
      setSegmentation((prev) => ({
        ...prev,
        manifest: null,
        importSummary: result.preset
          ? `${result.preset} 预设 · 保留 ${result.layer_count} / ${result.total_found ?? result.layer_count} 层 · 已识别 ${result.recognized_count ?? 0}`
          : '',
      }));
      setStage('layers');
    },
    [upsertWork, setStage],
  );

  const importPSD = useCallback(
    async (file: File | null) => {
      if (!file || segmentation.importing) return;
      const id = projectIdRef.current;
      const version = projectVersionRef.current;
      const isCurrent = () => mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version;
      setSegmentation((prev) => ({ ...prev, importing: true, error: null }));
      try {
        // 把当前项目透传给后端：导入产物会去重追加进项目 links（layers_dirs/psd_paths）。
        const result = await apiClient.importPSD(file, segmentation.importPreset, id || undefined);
        if (!isCurrent()) return;
        applyImportResult(result);
        if (id) await refreshProject();
      } catch (err) {
        if (!isCurrent()) return;
        setSegmentation((prev) => ({
          ...prev,
          error: err instanceof Error ? err.message : 'PSD 导入失败',
        }));
      } finally {
        if (isCurrent()) setSegmentation((prev) => ({ ...prev, importing: false }));
      }
    },
    [segmentation.importing, segmentation.importPreset, applyImportResult, refreshProject],
  );

  const importPNGs = useCallback(
    async (files: FileList | null) => {
      if (!files || files.length === 0 || segmentation.importing) return;
      const id = projectIdRef.current;
      const version = projectVersionRef.current;
      const isCurrent = () => mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version;
      setSegmentation((prev) => ({ ...prev, importing: true, error: null }));
      try {
        const result = await apiClient.importPNGs(Array.from(files), id || undefined);
        if (!isCurrent()) return;
        applyImportResult(result);
        if (id) await refreshProject();
      } catch (err) {
        if (!isCurrent()) return;
        setSegmentation((prev) => ({
          ...prev,
          error: err instanceof Error ? err.message : 'PNG 导入失败',
        }));
      } finally {
        if (isCurrent()) setSegmentation((prev) => ({ ...prev, importing: false }));
      }
    },
    [segmentation.importing, applyImportResult, refreshProject],
  );

  // ---------- 导出 ----------
  const toggleExportFormat = useCallback((format: ExportFormat) => {
    if (!EXPORT_FORMATS.includes(format)) return;
    setExportState((prev) => ({
      ...prev,
      formats: prev.formats.includes(format)
        ? prev.formats.filter((item) => item !== format)
        : [...prev.formats, format],
    }));
  }, []);

  const resetExport = useCallback(() => {
    setExportState((prev) => ({ ...prev, job: null, error: null, blocker: '' }));
  }, []);

  const startExport = useCallback(async (modelName?: string) => {
    const work = current;
    const id = projectIdRef.current;
    const version = projectVersionRef.current;
    const isCurrent = () => mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version;
    if (!work) {
      setExportState((prev) => ({ ...prev, error: '先选择一个作品再导出。' }));
      return;
    }
    const formats = exportState.formats;
    if (formats.length === 0) {
      setExportState((prev) => ({ ...prev, error: '至少选择一种导出格式。' }));
      return;
    }
    if (exportState.job?.status === 'processing') return;

    const missing: string[] = [];
    if (formats.includes('live2d-package') && !work.layersDir) missing.push('Live2D 包需要分层目录');
    if (formats.includes('psd') && !work.imagePath) missing.push('PSD 分层方案需要主图路径');
    if (missing.length > 0) {
      setExportState((prev) => ({ ...prev, error: missing.join('；') }));
      return;
    }

    const characterName =
      (work.characterId && characters.find((item) => item.id === work.characterId)?.name) || '当前作品';
    const startedAt = new Date().toISOString();
    const jobId = `export_${crypto.randomUUID()}`;
    setExportState((prev) => ({
      ...prev,
      error: null,
      blocker: '',
      job: {
        id: jobId,
        characterId: work.characterId,
        characterName,
        formats,
        status: 'processing',
        progress: 0,
        createdAt: startedAt,
      },
    }));

    // 真实进度：导出期间 Go 向 /api/ws 广播 Python 阶段事件（StageTracker）
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(getBackendWsUrl('/api/ws'));
      ws.onmessage = (ev) => {
        if (!isCurrent()) return;
        try {
          const msg: unknown = JSON.parse(ev.data);
          setExportState((prev) =>
            prev.job?.id === jobId && prev.job.status === 'processing'
              ? { ...prev, job: { ...prev.job, progress: exportProgress(msg, jobId, prev.job.progress) } }
              : prev,
          );
        } catch {
          /* 忽略坏帧 */
        }
      };
    } catch {
      /* WS 不可用时退化为无过程进度 */
    }

    const downloads: ExportDownload[] = [];
    let errorMessage: string | null = null;
    let blocker = '';
    let model3Json = '';
    let model3Url = '';
    let modelDir = '';
    let runtimeReady: boolean | null = null;
    let psdPath = '';
    let psdUrl = '';

    try {
      for (const format of formats) {
        if (!isCurrent()) return;
        try {
          if (format === 'psd') {
            if (!work.layersDir || loadedLayersDir !== work.layersDir || layers.length === 0 || layersLoading) {
              throw new Error('请先读取当前作品的真实图层后再导出 PSD。');
            }
            const psd = await apiClient.exportPSDPlan(work.imagePath, false, {
              layers_dir: work.layersDir,
              layers: layers.map(({ name, visible, opacity }) => ({ name, visible, opacity })),
              canvas_width: work.width || 1024,
              canvas_height: work.height || 1024,
            }, id || undefined);
            if (!psd.success) throw new Error('PSD 分层方案生成失败');
            if (!psd.psd_path) throw new Error('PSD 导出未返回真实文件。');
            downloads.push({
              format,
              filename: `${safeFileName(characterName)}.psd`,
              size: 0,
              url: outputUrlFromPath(psd.psd_path),
            });
            if (psd.psd_path) {
              psdPath = psd.psd_path;
              psdUrl = outputUrlFromPath(psd.psd_path);
            }
          } else {
            const result = await apiClient.exportModel(
              work.characterId || '',
              format,
              work.layersDir || undefined,
              { workId: work.id, modelName: (modelName || work.name || '').trim() || undefined, taskId: jobId, projectId: id || undefined },
            );
            if (!result.success) {
              throw new Error(result.blocker || '模型导出失败');
            }
            const url = modelUrlFromPath(result.model3_json || '');
            if (url) {
              model3Url = url;
              model3Json = result.model3_json || '';
              modelDir = result.output_dir || '';
            }
            if (typeof result.runtime_ready === 'boolean') runtimeReady = result.runtime_ready;
            if (result.runtime_ready === false && result.blocker) blocker = result.blocker;
            if (!result.output_dir) {
              throw new Error('导出没有返回模型目录，无法打包 zip');
            }
            downloads.push({
              format,
              filename: `${safeFileName(characterName)}_live2d.zip`,
              size: 0,
              sizePending: true,
              url: '',
              modelDir: result.output_dir,
              characterId: work.characterId,
            });
          }
        } catch (err) {
          errorMessage = err instanceof Error ? err.message : `导出失败：${format}`;
        }
      }
    } finally {
      if (ws) {
        ws.onmessage = null;
        try {
          ws.close();
        } catch {
          /* ignore */
        }
      }
    }

    if (!isCurrent()) return;
    if (downloads.length && id) await associateWork(id, work.id, version);
    if (!isCurrent()) return;
    const completed: ExportJob = {
      id: jobId,
      characterId: work.characterId,
      characterName,
      formats,
      status: downloads.length > 0 && !errorMessage ? 'done' : 'error',
      progress: 100,
      downloads,
      createdAt: startedAt,
      completedAt: new Date().toISOString(),
      error: downloads.length > 0 && !errorMessage ? undefined : errorMessage || '导出失败',
    };

    setExportState((prev) => ({ ...prev, job: completed, blocker, error: errorMessage }));

    if (model3Json || modelDir || psdPath) {
      setWorks((prev) =>
        prev.map((item) =>
          item.id === work.id
            ? {
                ...item,
                model3Json: model3Json || item.model3Json,
                model3Url: model3Url || item.model3Url,
                modelDir: modelDir || item.modelDir,
                psdPath: psdPath || item.psdPath,
                psdUrl: psdUrl || item.psdUrl,
              }
            : item,
        ),
      );
    }
    if (runtimeReady === false && blocker) {
      setExportState((prev) => ({ ...prev, blocker }));
    }
    // 后端已把模型挂到作品下（多模型），回源一次让模型库/预览立刻看到。
    void refreshWorks();
  }, [current, characters, exportState.formats, exportState.job?.status, refreshWorks, associateWork, layers, layersLoading, loadedLayersDir]);

  const downloadExport = useCallback(
    async (download: ExportDownload) => {
      const id = projectIdRef.current;
      const version = projectVersionRef.current;
      const isCurrent = () => mountedRef.current && projectIdRef.current === id && projectVersionRef.current === version;
      if (download.modelDir) {
        if (exportState.packingFormat) return;
        setExportState((prev) => ({ ...prev, packingFormat: download.format }));
        let objectUrl = '';
        try {
          const { blob, filename } = await apiClient.exportModelZip(
            download.characterId || current?.characterId || '',
            { modelDir: download.modelDir, projectId: id || undefined },
          );
          if (!isCurrent()) return;
          objectUrl = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = objectUrl;
          a.download = filename;
          a.click();
          setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
        } catch (err) {
          if (objectUrl) URL.revokeObjectURL(objectUrl);
          if (!isCurrent()) return;
          const message = err instanceof Error ? err.message : 'zip 打包下载失败';
          // 下载被后端拒绝（例如层序闸门）时，这次导出不能继续显示「完成」：
          // 唯一的交付物拿不到，成功结论就是假的。
          setExportState((prev) => ({
            ...prev,
            error: message,
            job: prev.job
              ? { ...prev.job, status: 'error', error: `${download.filename}：${message}` }
              : prev.job,
          }));
        } finally {
          if (isCurrent()) setExportState((prev) => ({ ...prev, packingFormat: null }));
        }
        return;
      }
      const a = document.createElement('a');
      a.href = download.url;
      a.download = download.filename;
      a.click();
    },
    [exportState.packingFormat, current?.characterId],
  );

  // ---------- 桌宠 ----------
  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const status = await apiClient.desktopStatus();
        if (!cancelled) setPet((prev) => ({
          ...prev,
          running: status.deployed,
          message: prev.running && !status.deployed && !prev.busy ? '桌宠窗口已退出。' : prev.message,
        }));
      } catch {
        if (!cancelled) setPet((prev) => ({ ...prev, running: undefined }));
      }
    };
    void check();
    const timer = window.setInterval(() => void check(), 5000);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, []);

  const launchPet = useCallback(async () => {
    if (pet.busy) return;
    const modelDir = current?.modelDir || '';
    if (!modelDir) {
      setPet({ busy: false, message: '当前作品还没有可部署的模型目录 —— 先在「导出」完成一次打包。' });
      return;
    }
    setPet({ busy: true, message: '正在验收模型并启动桌宠…' });
    try {
      await apiClient.deployDesktop(modelDir);
      setPet({ busy: false, running: true, message: '桌宠已启动并通过首帧验收；透明外观请在桌面确认。' });
    } catch (err) {
      setPet({ busy: false, message: err instanceof Error ? err.message : '桌宠启动失败' });
    }
  }, [pet.busy, current?.modelDir]);

  const appendPromptTag = useCallback((tag: string) => {
    setPrompt((prev) => appendPromptTagRaw(prev, tag));
  }, []);

  const value = useMemo<WorkbenchValue>(
    () => ({
      currentProject,
      projectError,
      openProject,
      refreshProject,
      setProjectStage,
      hydrated,
      works,
      worksLoading,
      loadError,
      retryLoad,
      worksError,
      current,
      characters,
      refreshWorks,
      selectWork,
      startNew,
      renameWork,
      setWorkCategory,
      startFromImage,
      stage,
      inspector,
      setStage,
      setInspector,
      prompt,
      setPrompt,
      negativePrompt,
      setNegativePrompt,
      canvasPreset,
      setCanvasPreset,
      candidates,
      setCandidates,
      pollinationsSeed,
      setPollinationsSeed,
      consistency,
      setConsistency,
      characterId,
      setCharacterId,
      engine,
      setEngine,
      imageModel,
      setImageModel,
      lora,
      setLora,
      appendPromptTag,
      generation,
      generate,
      retryGenerate,
      cancelGenerate,
      layers,
      layersLoading,
      layersError,
      layersPreviewUrl,
      selectedLayerId,
      selectedLayer,
      setSelectedLayerId,
      updateLayer,
      toggleLayerVisibility,
      moveLayer,
      canUndo: historyCanUndo(layerHistoryRef.current) && layerHistoryCounts.undo > 0,
      canRedo: historyCanRedo(layerHistoryRef.current) && layerHistoryCounts.redo > 0,
      undo: undoLayerEdit,
      redo: redoLayerEdit,
      saveLayers,
      layerSaveState,
      sourceUpload,
      setSourceFile: setSourceFileState,
      segmentation,
      setSegmentationMethod,
      setImportPreset,
      runSegmentation,
      importPSD,
      importPNGs,
      exportState,
      toggleExportFormat,
      startExport,
      downloadExport,
      resetExport,
      pet,
      launchPet,
    }),
    [
      currentProject,
      projectError,
      openProject,
      refreshProject,
      setProjectStage,
      hydrated,
      works,
      worksLoading,
      loadError,
      retryLoad,
      worksError,
      current,
      characters,
      refreshWorks,
      selectWork,
      startNew,
      renameWork,
      setWorkCategory,
      startFromImage,
      stage,
      inspector,
      setStage,
      setInspector,
      prompt,
      negativePrompt,
      canvasPreset,
      candidates,
      pollinationsSeed,
      consistency,
      characterId,
      engine,
      imageModel,
      lora,
      appendPromptTag,
      generation,
      generate,
      retryGenerate,
      cancelGenerate,
      layers,
      layersLoading,
      layersError,
      layersPreviewUrl,
      selectedLayerId,
      selectedLayer,
      updateLayer,
      toggleLayerVisibility,
      moveLayer,
      layerHistoryCounts,
      undoLayerEdit,
      redoLayerEdit,
      saveLayers,
      layerSaveState,
      sourceUpload,
      setSourceFileState,
      segmentation,
      setSegmentationMethod,
      setImportPreset,
      runSegmentation,
      importPSD,
      importPNGs,
      exportState,
      toggleExportFormat,
      startExport,
      downloadExport,
      resetExport,
      pet,
      launchPet,
    ],
  );

  return <WorkbenchContext.Provider value={value}>{children}</WorkbenchContext.Provider>;
}

export function useWorkbench(): WorkbenchValue {
  const value = useContext(WorkbenchContext);
  if (!value) throw new Error('useWorkbench 必须在 WorkbenchProvider 内使用');
  return value;
}

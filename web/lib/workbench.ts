import type { GenerationRecord, LayersIndex, LatestGeneration, WorkModelEntry } from './api-client';
import { modelDirFromRecord, modelUrlFromRecord, outputUrlFromPath } from './api-client';
import type { CanvasPresetId } from './catalog';
import type {
  GenerationResult,
  GenerationStep,
  LayerInfo,
  PipelineStatus,
  Resolution,
} from '../types';

export type StageId = 'generate' | 'layers' | 'preview' | 'export';
export type InspectorTab = 'prompt' | 'layers' | 'params' | 'export';

export interface Workpiece {
  productionJob?: string;
  id: string;
  /** 用户起的作品名（用于区分多个作品/模型）；为空时前端退回显示提示词摘要 */
  name: string;
  /** 自定义分类 */
  category: string;
  /** 一个作品下的多个模型 */
  models: WorkModelEntry[];
  /** 来源：generate（生成）/ upload（已有图片） */
  source: string;
  characterId: string;
  prompt: string;
  imagePath: string;
  imageUrl: string;
  layersDir: string;
  psdPath: string;
  psdUrl: string;
  model3Json: string;
  model3Url: string;
  modelDir: string;
  width: number;
  height: number;
  promptSent: string;
  effectivePrompt: string;
  promptLang: string;
  promptMismatch: boolean;
  /** 立绘是本地占位图（非 AI 生成）；左栏与生成页都要按它如实标注。 */
  fallback: boolean;
  fallbackReason: string;
  /** 立绘是真的，但后续分层/绑定阶段失败 —— 与 fallback 是两种不同的状态。 */
  incomplete: boolean;
  incompleteReason: string;
  /** 上游把请求尺寸降了：图是真的，但实际像素少于请求值。 */
  sizeDowngraded: boolean;
  createdAt: string;
}

export const STAGES: Array<{ id: StageId; label: string; hint: string }> = [
  { id: 'generate', label: '生成', hint: '输入中文提示词，产出角色立绘' },
  { id: 'layers', label: '分层', hint: '检查图层、顺序与 PSD 产物' },
  { id: 'preview', label: '预览', hint: '用参数与表情驱动 Live2D 模型' },
  { id: 'export', label: '导出', hint: '打包模型、PSD 或启动桌宠' },
];

export const INSPECTOR_TABS: Array<{ id: InspectorTab; label: string }> = [
  { id: 'prompt', label: '提示词' },
  { id: 'layers', label: '图层' },
  { id: 'params', label: '参数' },
  { id: 'export', label: '导出' },
];

/** 阶段与右栏标签是同一件事的两面：切阶段就切到对应操作面板。 */
export function tabForStage(stage: StageId): InspectorTab {
  return stage === 'generate' ? 'prompt' : stage === 'layers' ? 'layers' : stage === 'preview' ? 'params' : 'export';
}

export function stageForTab(tab: InspectorTab): StageId {
  return tab === 'prompt' ? 'generate' : tab === 'layers' ? 'layers' : tab === 'params' ? 'preview' : 'export';
}

/**
 * 作品身份：分层目录每次生成新建、唯一；output_dir 在角色工作流里就是产物根目录
 * （所有作品共用同一个值），拿它当 id 会让第二件作品覆盖第一件。
 */
function workId(candidates: Array<string | undefined>): string {
  for (const candidate of candidates) {
    if (candidate) return candidate;
  }
  return '';
}

export function workFromRecord(record: GenerationRecord | LatestGeneration): Workpiece | null {
  const id = record.id || workId([record.layers_dir, record.model3_json, record.output_dir, record.image_path]);
  if (!id) return null;
  return {
    id,
    productionJob: record.production_job,
    name: record.name || '',
    category: record.category || '',
    models: Array.isArray(record.models) ? record.models : [],
    source: record.source || '',
    characterId: record.character_id || '',
    prompt: record.prompt || '',
    imagePath: record.image_path || '',
    imageUrl: record.image_url || outputUrlFromPath(record.image_path || ''),
    layersDir: record.layers_dir || '',
    psdPath: record.psd_path || '',
    psdUrl: record.psd_url || outputUrlFromPath(record.psd_path || ''),
    model3Json: record.model3_json || '',
    model3Url: modelUrlFromRecord(record),
    modelDir: modelDirFromRecord(record),
    width: record.width || 1024,
    height: record.height || 1024,
    promptSent: record.prompt_sent || '',
    effectivePrompt: ('effective_prompt' in record && record.effective_prompt) || '',
    promptLang: record.prompt_lang || '',
    promptMismatch: !!record.prompt_mismatch,
    fallback: !!record.fallback,
    fallbackReason: record.fallback_reason || '',
    incomplete: !!record.incomplete,
    incompleteReason: record.incomplete_reason || '',
    sizeDowngraded: !!record.size_downgraded,
    createdAt: record.created_at || '',
  };
}

export function workFromResult(result: GenerationResult, prompt: string): Workpiece | null {
  const id = workId([result.layersDir, result.model3Json, result.outputDir, result.imagePath]);
  if (!id) return null;
  return {
    id,
    name: '',
    category: '',
    models: [],
    source: 'generate',
    characterId: result.characterId || '',
    prompt,
    imagePath: result.imagePath || '',
    imageUrl: result.imageUrl || outputUrlFromPath(result.imagePath || ''),
    layersDir: result.layersDir || '',
    psdPath: result.psdPath || '',
    psdUrl: result.psdUrl || outputUrlFromPath(result.psdPath || ''),
    model3Json: result.model3Json || '',
    model3Url: result.model3Url || '',
    modelDir: result.outputDir || '',
    width: result.width || 1024,
    height: result.height || 1024,
    promptSent: result.promptSent || '',
    effectivePrompt: result.effectivePrompt || '',
    promptLang: result.promptLang || '',
    promptMismatch: !!result.promptMismatch,
    fallback: !!result.fallback,
    fallbackReason: result.fallbackReason || '',
    incomplete: !!result.incomplete,
    incompleteReason: result.incompleteReason || '',
    sizeDowngraded: !!result.sizeDowngraded,
    createdAt: result.createdAt || new Date().toISOString(),
  };
}

/** 阶段是否已有可展示的产物（用于阶段条上的完成勾）。缺产物就是缺，不假装。 */
export function stageReady(work: Workpiece | null, stage: StageId): boolean {
  if (!work) return false;
  switch (stage) {
    case 'generate':
      return !!work.imageUrl;
    case 'layers':
      return !!work.layersDir;
    case 'preview':
      return !!work.model3Url;
    case 'export':
      // 导出可以直接从分层目录构建，不必先有已导出的模型。
      return !!work.model3Url || !!work.layersDir;
  }
}

/** 作品展示名：优先用户命名，其次提示词摘要，最后按来源给个兜底。 */
export function workDisplayName(work: Workpiece | null, max = 22): string {
  if (!work) return '未命名作品';
  const named = (work.name || '').trim();
  if (named) return named;
  if (work.prompt) return promptExcerpt(work.prompt, max);
  return work.source === 'upload' ? '导入的立绘' : '未命名作品';
}

/** 自动阶段标签：按真实产物判断，缺产物就不打标签。 */
export function workStageTags(work: Workpiece | null): Array<{ id: StageId; label: string }> {
  if (!work) return [];
  return STAGES.filter((stage) => stageReady(work, stage.id)).map((stage) => ({
    id: stage.id,
    label: stage.label,
  }));
}

/** 流水线总进度：已完成步骤 + 当前步骤内部进度，封顶 99（完成后单独置 100）。 */
export function overallProgress(steps: GenerationStep[]): number {
  if (steps.length === 0) return 0;
  if (steps.every((step) => step.status === 'done')) return 100;
  const done = steps.filter((step) => step.status === 'done').length;
  const active = steps.find((step) => step.status === 'active');
  const fraction = (done + (active ? Math.min(100, Math.max(0, active.progress)) / 100 : 0)) / steps.length;
  return Math.min(99, Math.round(fraction * 100));
}

export function activeStepLabel(steps: GenerationStep[]): string {
  return steps.find((step) => step.status === 'active')?.label || '';
}

// ---------- 流水线步骤（中文） ----------

export const PIPELINE_STEPS: Array<{ id: PipelineStatus; label: string }> = [
  { id: 'queued', label: '排队' },
  { id: 'generating', label: '生成图像' },
  { id: 'qa', label: '质量检查' },
  { id: 'optimizing', label: '优化图像' },
  { id: 'segmenting', label: '语义分层' },
  { id: 'layering', label: '合成图层' },
  { id: 'rigging', label: '绑定模型' },
  { id: 'done', label: '完成' },
];

export function makeInitialSteps(): GenerationStep[] {
  return PIPELINE_STEPS.map((s) => ({
    id: s.id,
    label: s.label,
    status: 'pending',
    progress: 0,
  }));
}

export function exportProgress(message: unknown, taskId: string, previous: number): number {
  if (!message || typeof message !== 'object') return previous;
  const event = message as Record<string, unknown>;
  if (event.type !== 'progress' || event.task_id !== taskId ||
      typeof event.progress !== 'number' || !Number.isFinite(event.progress)) return previous;
  return Math.max(previous, Math.min(99, Math.max(0, event.progress)));
}

export function settleGenerationSteps(steps: GenerationStep[], result: GenerationResult): GenerationStep[] {
  const artifacts: Partial<Record<PipelineStatus, boolean>> = {
    queued: true,
    generating: !!(result.imagePath || result.imageUrl) && !result.fallback,
    segmenting: !!result.layersDir,
    layering: !!result.psdPath,
    rigging: !!(result.model3Json || result.model3Url),
    done: !result.incomplete && !result.fallback,
  };
  return steps.map((step) => {
    const proven = artifacts[step.id];
    if (proven === true || (proven === undefined && step.status === 'done')) {
      return { ...step, status: 'done', progress: 100 };
    }
    return { ...step, status: step.status === 'error' || (result.incomplete && step.status === 'active') ? 'error' : 'pending', progress: 0 };
  });
}

// ---------- 图层 ----------

export function toLayerInfo(
  entries: Array<{ name: string; url?: string; sha256?: string; visible?: boolean; opacity?: number; bbox?: number[]; size?: number[] }>,
  width = 1024,
  height = 1024,
): LayerInfo[] {
  return entries.map((entry, index) => ({
    id: `layer-${index}-${entry.name}`,
    name: entry.name || `layer_${index}`,
    index,
    visible: entry.visible ?? true,
    opacity: entry.opacity ?? 1,
    blendMode: 'normal',
    offsetX: 0,
    offsetY: 0,
    width,
    height,
    imageUrl: entry.url || '',
    sourceSHA256: entry.sha256,
    bounds: entry.bbox?.length === 4
      ? { x: entry.bbox[0], y: entry.bbox[1], width: entry.size?.[0] ?? entry.bbox[2] - entry.bbox[0] + 1, height: entry.size?.[1] ?? entry.bbox[3] - entry.bbox[1] + 1 }
      : { x: 0, y: 0, width, height },
    isGroup: false,
  }));
}

export function layersFromIndex(index: LayersIndex, width = 1024, height = 1024): LayerInfo[] {
  return toLayerInfo(
    index.layers,
    width,
    height,
  );
}

// ---------- 草稿持久化 ----------

const DRAFT_KEY = 'pygmalion.workbench.v1';

export interface WorkbenchDraft {
  prompt: string;
  negativePrompt: string;
  /** 画幅预设（新字段）；旧草稿只有 resolution。 */
  canvasPreset: CanvasPresetId;
  /** 旧草稿字段：仅用于迁移成方图预设。 */
  resolution?: Resolution;
  /** 多候选择优数量（1 = 关闭）。 */
  candidates: number;
  /** pollinations 随机种子（0 = 随机）。 */
  pollinationsSeed: number;
  consistency: boolean;
  characterId: string;
  stage: StageId;
  inspector: InspectorTab;
  currentId: string;
}

const STAGE_IDS: StageId[] = ['generate', 'layers', 'preview', 'export'];
const TAB_IDS: InspectorTab[] = ['prompt', 'layers', 'params', 'export'];

export function readDraft(): Partial<WorkbenchDraft> {
  if (typeof window === 'undefined') return {};
  try {
    const raw = window.localStorage.getItem(DRAFT_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Partial<WorkbenchDraft>;
    const draft: Partial<WorkbenchDraft> = {};
    if (typeof parsed.prompt === 'string') draft.prompt = parsed.prompt;
    if (typeof parsed.negativePrompt === 'string') draft.negativePrompt = parsed.negativePrompt;
    const PRESET_IDS: CanvasPresetId[] = ['portrait', 'square', 'landscape', 'large'];
    if (PRESET_IDS.includes(parsed.canvasPreset as CanvasPresetId)) {
      draft.canvasPreset = parsed.canvasPreset;
    } else if ([512, 768, 1024, 2048].includes(parsed.resolution as number)) {
      // 旧草稿：只有方图分辨率，迁移成方图预设。
      draft.canvasPreset = 'square';
    }
    if (typeof parsed.candidates === 'number') {
      draft.candidates = Math.min(4, Math.max(1, Math.round(parsed.candidates)));
    }
    if (typeof parsed.pollinationsSeed === 'number' && parsed.pollinationsSeed >= 0) {
      draft.pollinationsSeed = Math.round(parsed.pollinationsSeed);
    }
    if (typeof parsed.consistency === 'boolean') draft.consistency = parsed.consistency;
    if (typeof parsed.characterId === 'string') draft.characterId = parsed.characterId;
    if (STAGE_IDS.includes(parsed.stage as StageId)) draft.stage = parsed.stage;
    if (TAB_IDS.includes(parsed.inspector as InspectorTab)) draft.inspector = parsed.inspector;
    if (typeof parsed.currentId === 'string') draft.currentId = parsed.currentId;
    return draft;
  } catch {
    return {};
  }
}

export function writeDraft(draft: WorkbenchDraft): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // 隐私模式/配额上限：草稿存不下不影响当前会话使用
  }
}

// ---------- 中文提示词 ----------

/** 把标签追加到提示词：中文用「，」连接，已包含则不重复添加。 */
export function appendPromptTag(prompt: string, tag: string): string {
  const trimmed = prompt.trim();
  if (!trimmed) return tag;
  if (trimmed.includes(tag)) return prompt;
  const last = trimmed[trimmed.length - 1];
  const needsSeparator = !'，。！？；、,.!?;'.includes(last);
  return `${trimmed}${needsSeparator ? '，' : ''}${tag}`;
}

export function promptExcerpt(prompt: string, max = 20): string {
  if (!prompt) return '未记录提示词';
  const chars = Array.from(prompt);
  return chars.length <= max ? prompt : `${chars.slice(0, max).join('')}…`;
}

/** 作品时间：当天只显示时分，跨天带上月日。 */
export function formatWorkTime(iso: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const now = new Date();
  const hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  if (d.toDateString() === now.toDateString()) return hm;
  return `${d.getMonth() + 1}月${d.getDate()}日 ${hm}`;
}

import type {
  GenerationRequest,
  GenerationTaskRecord,
  GenerationTaskStatus,
} from '../types';

export const ACTIVE_GENERATION_STORAGE_KEY = 'pygmalion.activeGeneration.v1';
export const GENERATION_TASK_POLL_INTERVAL_MS = 2_000;
const TASK_ID_PATTERN = /^[A-Za-z0-9_-]{1,80}$/;

export interface ActiveGenerationStorage {
  taskId: string;
  request: GenerationRequest;
}

export type GenerationRecoveryAction =
  | 'poll'
  | 'succeeded'
  | 'failed'
  | 'interrupted'
  | 'unknown';

export type GenerationRecoveryOutcome =
  | { kind: 'succeeded'; task: GenerationTaskRecord }
  | { kind: 'failed'; task: GenerationTaskRecord }
  | { kind: 'interrupted'; task: GenerationTaskRecord }
  | { kind: 'not_found' }
  | { kind: 'invalid_status'; task: GenerationTaskRecord }
  | { kind: 'cancelled' };

interface GenerationRecoveryOptions {
  taskId: string;
  getTask: (taskId: string) => Promise<GenerationTaskRecord>;
  onActive?: (task: GenerationTaskRecord) => void;
  onQueryError?: (error: unknown) => void;
  signal?: AbortSignal;
  pollIntervalMs?: number;
}

type StorageLike = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

/** 生成符合后端 1-80 位字母/数字/下划线/短横线约束的任务 ID。 */
export function createGenerationTaskId(): string {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi && typeof cryptoApi.randomUUID === 'function') {
    return `gen_${cryptoApi.randomUUID()}`;
  }
  return `gen_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 12)}`;
}

/** 后端 GenerateRequest 的 snake_case 映射；taskId 不进入界面偏好字段。 */
export function buildGenerationPayload(req: GenerationRequest) {
  return {
    prompt: req.prompt,
    client_task_id: req.taskId,
    project_id: req.projectId,
    negative_prompt: req.negativePrompt,
    width: req.width,
    height: req.height,
    seed: req.seed ?? 0,
    character_id: req.characterId,
    use_semantic: req.segmentationMethod === 'semantic' || req.characterConsistency,
    export_live2d: true,
    deploy_desktop: false,
    // 引擎留空即不传：后端按优先级自动选择，保持旧行为。
    provider: req.engine || undefined,
    model: req.model?.trim() || undefined,
    lora: req.lora?.trim() || undefined,
    candidates: req.candidates && req.candidates > 1 ? req.candidates : undefined,
    normalize_canvas: req.normalizeCanvas,
  };
}

/** WS 是所有任务混播的；缺少或携带其他 task_id 的帧都不能驱动当前任务。 */
export function isCurrentGenerationProgress(message: unknown, taskId: string): boolean {
  if (!isRecord(message)) return false;
  return message.type === 'progress' && message.task_id === taskId;
}

function defaultStorage(): StorageLike | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

/** 校验并反序列化活动任务；损坏、缺字段或非法 ID 都返回 null。 */
export function parseActiveGeneration(raw: string | null): ActiveGenerationStorage | null {
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed)) return null;
    const { taskId, request } = parsed;
    if (typeof taskId !== 'string' || !TASK_ID_PATTERN.test(taskId)) return null;
    if (!isRecord(request)) return null;
    if (typeof request.prompt !== 'string' || !request.prompt.trim()) return null;
    // 旧记录可能只保存了 prompt/引擎等少数字段；恢复查询不依赖尺寸，重试时
    // 由后端补默认值。只有显式出现的非法尺寸才视为损坏。
    if (
      request.width !== undefined &&
      (typeof request.width !== 'number' || !Number.isFinite(request.width) || request.width <= 0)
    ) {
      return null;
    }
    if (
      request.height !== undefined &&
      (typeof request.height !== 'number' || !Number.isFinite(request.height) || request.height <= 0)
    ) {
      return null;
    }
    return { taskId, request: request as unknown as GenerationRequest };
  } catch {
    return null;
  }
}

export function readActiveGeneration(storage: StorageLike | null = defaultStorage()): ActiveGenerationStorage | null {
  if (!storage) return null;
  try {
    return parseActiveGeneration(storage.getItem(ACTIVE_GENERATION_STORAGE_KEY));
  } catch {
    return null;
  }
}

export function writeActiveGeneration(
  value: ActiveGenerationStorage,
  storage: StorageLike | null = defaultStorage(),
): boolean {
  if (!storage) return false;
  try {
    storage.setItem(ACTIVE_GENERATION_STORAGE_KEY, JSON.stringify(value));
    return true;
  } catch {
    // 隐私模式 / 存储已满不应阻止本次生成；只失去刷新恢复能力。
    return false;
  }
}

/** 仅在原始值存在且无法解析时清理；没有记录或解析正常时不动。 */
export function clearInvalidActiveGeneration(storage: StorageLike | null = defaultStorage()): void {
  if (!storage) return;
  try {
    const raw = storage.getItem(ACTIVE_GENERATION_STORAGE_KEY);
    if (raw !== null && parseActiveGeneration(raw) === null) storage.removeItem(ACTIVE_GENERATION_STORAGE_KEY);
  } catch {
    // 无法读取时不阻塞页面；后续新任务写入仍会尝试覆盖。
  }
}

export function clearActiveGeneration(
  expectedTaskId?: string,
  storage: StorageLike | null = defaultStorage(),
): void {
  if (!storage) return;
  try {
    if (expectedTaskId) {
      const current = readActiveGeneration(storage);
      if (current && current.taskId !== expectedTaskId) return;
    }
    storage.removeItem(ACTIVE_GENERATION_STORAGE_KEY);
  } catch {
    // 清理失败不能影响生成成功后的 UI。
  }
}

/** 后端五种任务状态到恢复动作的唯一映射。 */
export function generationRecoveryAction(status: GenerationTaskStatus | string): GenerationRecoveryAction {
  switch (status) {
    case 'queued':
    case 'running':
      return 'poll';
    case 'succeeded':
      return 'succeeded';
    case 'failed':
      return 'failed';
    case 'interrupted':
      return 'interrupted';
    default:
      return 'unknown';
  }
}

/** 重试必须使用新 ID；原请求中的 prompt、引擎和其他参数原样保留。 */
export function requestWithNewTaskId(
  request: GenerationRequest,
  newTaskId: string,
): GenerationRequest {
  const { taskId: _previousTaskId, ...original } = request;
  return { ...original, taskId: newTaskId };
}

function errorStatus(error: unknown): number | undefined {
  if (!isRecord(error)) return undefined;
  const status = error.status;
  return typeof status === 'number' ? status : undefined;
}

function waitForPoll(ms: number, signal?: AbortSignal): Promise<boolean> {
  if (signal?.aborted) return Promise.resolve(false);
  return new Promise((resolve) => {
    let timer: ReturnType<typeof setTimeout> | null = null;
    const finish = (continuePolling: boolean) => {
      if (timer) clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
      resolve(continuePolling);
    };
    const onAbort = () => finish(false);
    timer = setTimeout(() => finish(true), Math.max(0, ms));
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

/**
 * 只查询既有任务，绝不重新 POST。queued/running 每 2 秒轮询一次；
 * signal 中止后不再产生状态回调，也不会继续安排下一轮。
 */
export async function pollGenerationTaskRecovery({
  taskId,
  getTask,
  onActive,
  onQueryError,
  signal,
  pollIntervalMs = GENERATION_TASK_POLL_INTERVAL_MS,
}: GenerationRecoveryOptions): Promise<GenerationRecoveryOutcome> {
  // 让出一个事件循环：StrictMode 的首次 effect 会在发起 GET 前被 cleanup，
  // 避免挂载两轮各发一次初始查询。正常挂载仅延迟一个 tick。
  if (!(await waitForPoll(0, signal))) return { kind: 'cancelled' };
  while (!signal?.aborted) {
    let task: GenerationTaskRecord;
    try {
      task = await getTask(taskId);
    } catch (error) {
      if (signal?.aborted) return { kind: 'cancelled' };
      if (errorStatus(error) === 404 || errorStatus(error) === 400) {
        return { kind: 'not_found' };
      }
      // 单次网络抖动 / 5xx 不代表任务终止；保留记录并在下一轮继续查询。
      onQueryError?.(error);
      if (!(await waitForPoll(pollIntervalMs, signal))) return { kind: 'cancelled' };
      continue;
    }
    if (signal?.aborted) return { kind: 'cancelled' };

    const action = generationRecoveryAction(task.status);
    switch (action) {
      case 'poll':
        onActive?.(task);
        if (!(await waitForPoll(pollIntervalMs, signal))) return { kind: 'cancelled' };
        break;
      case 'succeeded':
        return { kind: 'succeeded', task };
      case 'failed':
        return { kind: 'failed', task };
      case 'interrupted':
        return { kind: 'interrupted', task };
      default:
        return { kind: 'invalid_status', task };
    }
  }
  return { kind: 'cancelled' };
}

export const INTERRUPTED_GENERATION_MESSAGE =
  '服务重启，任务已中断；请先在作品列表确认结果，再重新生成';

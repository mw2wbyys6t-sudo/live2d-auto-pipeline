import type {
  Character,
  CharacterCreate,
  ChatMessage,
  ExportFormat,
  GenerationRequest,
  GenerationResult,
  GenerationStep,
  GenerationTaskRecord,
  GpuProbeReport,
  PipelineStatus,
  SystemStatus,
} from '../types';
import { APP_VERSION } from './brand';
import {
  buildGenerationPayload,
  createGenerationTaskId,
  isCurrentGenerationProgress,
} from './generation-task-recovery';

export { buildGenerationPayload } from './generation-task-recovery';

// Use empty string (relative paths) so requests go through Next.js rewrites
// which proxies /api/* to the Go backend. This avoids CORS issues and works
// in any deployment environment (localhost, Docker, preview URLs, etc.).
const DEFAULT_BASE_URL =
  typeof window !== 'undefined'
    ? (window as unknown as { __LIVE2D_API_URL__?: string }).__LIVE2D_API_URL__ || ''
    : (process.env.NEXT_PUBLIC_API_URL || '');

export const GENERATION_STREAM_TIMEOUT_MS = 31 * 60_000;

export class APIError extends Error {
  constructor(
    message: string,
    public status: number,
    public data?: unknown,
  ) {
    super(message);
    this.name = 'APIError';
  }
}

export interface APIClientOptions {
  baseURL?: string;
  timeoutMs?: number;
  onUnauthorized?: () => void;
}

/** 设置页：本地引擎地址。 */
export interface ImageEngineSettings {
  comfyui_base_url: string;
  sd_webui_base_url: string;
}

/** 设置页：云端上游的非敏感参数（Key 不在此结构里）。 */
export interface ImageProviderSettings {
  openai: { base_url: string; model: string };
  seedream: { version: string; size: string };
  sensenova: { base_url: string };
}

/** 设置页：生成默认值。 */
export interface ImageGenerationSettings {
  width: number;
  height: number;
  candidates: number;
  pollinations_model: string;
  pollinations_seed: number;
  normalize: boolean;
}

export interface ProviderStatusItem {
  name: string;
  display_name?: string;
  available?: boolean;
  requires_key?: boolean;
  local?: boolean;
  probe_size?: number[] | null;
  probe_note?: string;
  setup_guide?: string;
}

export type ApiKeyName = 'ark' | 'seedream' | 'sensenova' | 'openai';

export interface ImageSettingsPayload {
  engines: ImageEngineSettings;
  providers: ImageProviderSettings;
  generation: ImageGenerationSettings;
  custom_providers: Array<Record<string, unknown>>;
  keys: Record<ApiKeyName, boolean>;
  vault_available: boolean;
  provider_status: ProviderStatusItem[];
}

export interface SettingsUpdatePayload {
  secrets?: Partial<Record<ApiKeyName, string>>;
  engines?: ImageEngineSettings;
  providers?: ImageProviderSettings;
  generation?: ImageGenerationSettings;
  custom_providers?: Array<Record<string, unknown>>;
}

export interface ProviderTestResult {
  ok: boolean;
  elapsed_ms?: number;
  probe_size?: number[];
  provider?: string;
  model?: string;
  image_url?: string;
  error_code?: string;
  message?: string;
  probe_note?: string;
}

// Helper to extract data from the standard Go API wrapper: { success, data, message, error }
function extractData<T>(res: unknown): T {
  const wrapper = res as { success?: boolean; data?: T; error?: string };
  if (wrapper && typeof wrapper === 'object' && 'data' in wrapper) {
    if (wrapper.error) {
      throw new APIError(wrapper.error, 200, res);
    }
    return wrapper.data as T;
  }
  return res as T;
}

export class APIClient {
  readonly baseURL: string;
  private readonly timeoutMs: number;
  private readonly onUnauthorized?: () => void;

  constructor(options: APIClientOptions = {}) {
    this.baseURL = options.baseURL || DEFAULT_BASE_URL;
    this.timeoutMs = options.timeoutMs ?? 300_000; // 5min default for full pipeline
    this.onUnauthorized = options.onUnauthorized;
  }

  // ---------- internal ----------

  private async request<T>(
    path: string,
    init: RequestInit = {},
    timeoutMs?: number,
  ): Promise<T> {
    const controller = new AbortController();
    const timeout = setTimeout(
      () => controller.abort(),
      timeoutMs ?? this.timeoutMs,
    );
    try {
      const res = await fetch(`${this.baseURL}${path}`, {
        ...init,
        signal: controller.signal,
        headers: {
          'Content-Type': 'application/json',
          ...(init.headers || {}),
        },
      });
      if (res.status === 401) {
        this.onUnauthorized?.();
      }
      if (!res.ok) {
        let data: unknown = undefined;
        try {
          data = await res.json();
        } catch {
          // ignore
        }
        // Extract error message from Go wrapper if available
        let errMsg = `请求失败：${res.status} ${res.statusText}`;
        const wrapper = data as { error?: string; message?: string };
        if (wrapper?.error) errMsg = wrapper.error;
        else if (wrapper?.message) errMsg = wrapper.message;
        throw new APIError(errMsg, res.status, data);
      }
      if (res.status === 204) {
        return undefined as T;
      }
      const ct = res.headers.get('content-type') || '';
      if (ct.includes('application/json')) {
        return (await res.json()) as T;
      }
      return (await res.text()) as unknown as T;
    } catch (err) {
      if (err instanceof APIError) throw err;
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw new APIError('请求超时', 408);
      }
      throw new APIError(
        err instanceof Error ? err.message : '网络异常',
        0,
      );
    } finally {
      clearTimeout(timeout);
    }
  }

  private async requestBlob(path: string, init: RequestInit = {}): Promise<Blob> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), this.timeoutMs);
    try {
      const res = await fetch(`${this.baseURL}${path}`, {
        ...init,
        signal: controller.signal,
      });
      if (!res.ok) {
        throw new APIError(
          `下载失败：${res.status} ${res.statusText}`,
          res.status,
        );
      }
      return await res.blob();
    } catch (err) {
      if (err instanceof APIError) throw err;
      throw new APIError(
        err instanceof Error ? err.message : '网络异常',
        0,
      );
    } finally {
      clearTimeout(timeout);
    }
  }

  // ---------- projects ----------

  async listProjects(): Promise<import('../types').Project[]> {
    const res = await this.request<unknown>('/api/projects');
    return extractData<{ projects: import('../types').Project[] }>(res).projects;
  }

  async getProject(id: string): Promise<import('../types').Project> {
    const res = await this.request<unknown>(`/api/projects/${encodeURIComponent(id)}`);
    return extractData<import('../types').Project>(res);
  }

  async createProject(input: import('../types').ProjectInput): Promise<import('../types').Project> {
    const res = await this.request<unknown>('/api/projects', {
      method: 'POST', body: JSON.stringify(input),
    });
    return extractData<import('../types').Project>(res);
  }

  async updateProject(id: string, input: Partial<import('../types').ProjectInput> & {
    stage?: import('../types').Project['stage'];
    status?: import('../types').Project['status'];
  }): Promise<import('../types').Project> {
    const res = await this.request<unknown>(`/api/projects/${encodeURIComponent(id)}`, {
      method: 'PUT', body: JSON.stringify(input),
    });
    return extractData<import('../types').Project>(res);
  }

  // ---------- characters ----------

  async getCharacters(timeoutMs?: number): Promise<Character[]> {
    const res = await this.request<unknown>('/api/characters', undefined, timeoutMs);
    const data = extractData<Character[] | { characters?: Character[] }>(res);
    const arr = Array.isArray(data) ? data : (data?.characters && Array.isArray(data.characters) ? data.characters : []);
    // Map Go snake_case (character_id/created_at) to frontend camelCase (id/createdAt)
    return arr.map((c: any) => this.normalizeCharacter(c));
  }

  async createCharacter(data: CharacterCreate): Promise<Character> {
    // v0.10.1: Send as JSON matching Go CharacterRequest structure (snake_case)
    // referenceImages file upload is handled separately via addReferenceImage
    const body: Record<string, unknown> = {
      name: data.name,
    };
    // Map frontend fields to Go CharacterRequest fields (Go uses nested Face/Hair/Body/Palette/Persona/Style)
    // For simplicity, map basic fields into persona/style
    if (data.personality || data.description || data.appearance) {
      body.persona = {
        personality: data.personality || data.description || '',
        backstory: data.appearance || '',
      };
    }
    if (data.colorPalette) {
      body.palette = {
        primary_colors: [
          data.colorPalette.primary,
          data.colorPalette.secondary,
          data.colorPalette.hair,
          data.colorPalette.eyes,
          data.colorPalette.skin,
          data.colorPalette.accent,
        ].filter(Boolean),
        skin_tone: data.colorPalette.skin,
        accent_color: data.colorPalette.accent,
      };
    }
    const res = await this.request<unknown>('/api/characters', {
      method: 'POST',
      body: JSON.stringify(body),
    });
    return this.normalizeCharacter(extractData<any>(res));
  }

  async getCharacter(id: string): Promise<Character> {
    const res = await this.request<unknown>(`/api/characters/${encodeURIComponent(id)}`);
    return this.normalizeCharacter(extractData<any>(res));
  }

  /**
   * Normalize a raw character object returned by the Go API into the
   * frontend Character shape (camelCase + sensible defaults).
   */
  private normalizeCharacter(raw: any): Character {
    if (!raw || typeof raw !== 'object') {
      return {
        id: '',
        name: '',
        generationCount: 0,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      };
    }
    const id = raw.id || raw.character_id || raw.characterId || '';
    const name = raw.name || '';
    const createdAt = raw.createdAt || raw.created_at || new Date().toISOString();
    const updatedAt = raw.updatedAt || raw.updated_at || createdAt;
    // 缩略图只能使用后端实际返回的地址（/output/xxx.png）。
    // 后端未返回时留空，由卡片组件显示占位图标，避免请求必然 404 的路径。
    const apiThumb = raw.thumbnailUrl || raw.thumbnail_url || raw.image_url || raw.imageUrl || '';
    const thumbnailUrl = apiThumb;
    const description = raw.description || raw.persona?.personality || raw.persona?.backstory || '';
    return {
      ...raw,
      id,
      name,
      description,
      createdAt,
      updatedAt,
      thumbnailUrl,
      generationCount: raw.generationCount ?? raw.generation_count ?? 0,
    } as Character;
  }

  async updateCharacter(
    id: string,
    data: Partial<Character>,
  ): Promise<Character> {
    // v0.10.1: Backend uses PUT (not PATCH)
    const body: Record<string, unknown> = {};
    if (data.name) body.name = data.name;
    if (data.personality || data.description) {
      body.persona = {
        personality: data.personality || data.description || '',
      };
    }
    const res = await this.request<unknown>(
      `/api/characters/${encodeURIComponent(id)}`,
      {
        method: 'PUT',
        body: JSON.stringify(body),
      },
    );
    return extractData<Character>(res);
  }

  async deleteCharacter(id: string): Promise<void> {
    await this.request<void>(`/api/characters/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  }

  // ---------- generation ----------

  private buildGenerationPayload(req: GenerationRequest) {
    return buildGenerationPayload(req);
  }

  async generateImage(req: GenerationRequest): Promise<GenerationResult> {
    // Simple image generation (no character workflow)
    const payload: Record<string, unknown> = {
      prompt: req.prompt,
      width: req.width,
      height: req.height,
      seed: req.seed ?? 0,
    };
    const res = await this.request<unknown>('/api/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return this.mapLegacyResult(extractData<any>(res));
  }

  async generateCharacter(req: GenerationRequest): Promise<GenerationResult> {
    // v0.10.1: Full pipeline generation via /api/generate/character (image→QA→segment→rig→Live2D)
    const payload = buildGenerationPayload(req);
    const res = await this.request<unknown>('/api/generate/character', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return this.mapGenerationResult(extractData<any>(res));
  }

  async getGenerationTask(id: string): Promise<GenerationTaskRecord> {
    const res = await this.request<unknown>(
      `/api/generate/tasks/${encodeURIComponent(id)}`,
      undefined,
      15_000,
    );
    const task = extractData<GenerationTaskRecord>(res);
    if (!task || typeof task !== 'object' || typeof task.status !== 'string') {
      throw new APIError('任务查询响应格式无效', 502, res);
    }
    return task;
  }

  /** 任务快照中的 result 与当次 HTTP 成功响应使用同一套 snake_case 映射。 */
  mapGenerationTaskResult(task: GenerationTaskRecord): GenerationResult {
    if (!task.result || typeof task.result !== 'object') {
      throw new APIError('任务已成功，但缺少可展示的结果', 502, task);
    }
    return this.mapGenerationResult(task.result);
  }

  async generateStream(
    req: GenerationRequest,
    onProgress: (step: GenerationStep) => void,
    externalSignal?: AbortSignal,
    onTaskId?: (taskId: string) => void,
  ): Promise<GenerationResult> {
    // v0.10.1: POST /api/generate/character 是同步接口；进度来自后端在生成
    // 期间向 /api/ws 广播的 {type:"progress"} 消息（此前该通道无人订阅，
    // onProgress 从未被调用，进度条全程静止）。WS 不可用时静默退化为
    // 一次性请求，只是没有过程反馈。
    const taskId = req.taskId?.trim() || createGenerationTaskId();
    if (!req.taskId) onTaskId?.(taskId);
    const payload = buildGenerationPayload({ ...req, taskId });
    const controller = new AbortController();
    let timedOut = false;
    // Python 生成超时可能为 30 分钟；前端必须晚于后端的结构化失败响应。
    const timeout = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, GENERATION_STREAM_TIMEOUT_MS);
    // M10：外部 signal（页面「停止」按钮）必须真正联动中断 HTTP 请求。
    // 此前调用方的 AbortController.abort() 只改了本地 UI 状态，fetch 不带
    // signal，后端任务照跑、请求照等 —— 是假取消。
    const onExternalAbort = () => controller.abort();
    if (externalSignal) {
      if (externalSignal.aborted) {
        controller.abort();
      } else {
        externalSignal.addEventListener('abort', onExternalAbort, { once: true });
      }
    }

    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(getBackendWsUrl('/api/ws'));
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data) as {
            type?: string;
            task_id?: string;
            stage?: string;
            progress?: number;
            message?: string;
          };
          if (!isCurrentGenerationProgress(msg, taskId)) return;
          onProgress(progressMessageToStep(msg.stage || '', msg.progress ?? 0, msg.message));
        } catch { /* 忽略坏帧 */ }
      };
      ws.onerror = () => { /* 由 HTTP 请求本身兜底 */ };
    } catch { /* WS 建连失败不阻断生成 */ }

    try {
      const res = await fetch(`${this.baseURL}/api/generate/character`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (!res.ok) {
        let errMsg = `生成请求失败：${res.status} ${res.statusText}`;
        let errData: unknown;
        try {
          errData = await res.json();
          const wrapper = errData as { error?: string; message?: string };
          if (wrapper.error) errMsg = wrapper.error;
          else if (wrapper.message) errMsg = wrapper.message;
        } catch { /* ignore */ }
        throw new APIError(errMsg, res.status, errData);
      }
      const data = await res.json();
      const result = extractData<any>(data);
      return this.mapGenerationResult(result);
    } catch (err) {
      if (timedOut && controller.signal.aborted) {
        throw new APIError('生成等待超过 31 分钟，已停止本地等待；可通过任务 ID 查询结果', 408);
      }
      throw err;
    } finally {
      clearTimeout(timeout);
      externalSignal?.removeEventListener('abort', onExternalAbort);
      if (ws) {
        ws.onmessage = null;
        try { ws.close(); } catch { /* ignore */ }
      }
    }
  }

  private mapLegacyResult(data: any): GenerationResult {
    // Map legacy /api/generate response to GenerationResult
    const imageUrl = data.image_url || '';
    return {
      id: `gen_${Date.now()}`,
      requestId: `req_${Date.now()}`,
      imageUrl,
      segmentedLayers: [],
      metadata: {
        seed: data.seed ?? 0,
        width: data.width ?? 1024,
        height: data.height ?? 1024,
        source: data.source ?? 'legacy',
      },
      createdAt: data.created_at || new Date().toISOString(),
    };
  }

  private mapGenerationResult(data: any): GenerationResult {
    // v0.10.1: Map full workflow result (with layers, model3, psd, etc.)
    // image_path 是绝对路径（Windows 下用反斜杠），按 /output/ 段推导，
    // 不能 split('/').pop() —— 角色产物在 output/characters/<id>/ 下，会 404。
    const imageUrl = data.image_url || outputUrlFromPath(data.image_path || '');
    const model3Url = modelUrlFromPath(data.model3_json || '');
    const layersDir = data.layers_dir || '';

    return {
      id: `gen_${Date.now()}`,
      requestId: `req_${Date.now()}`,
      imageUrl,
      segmentedLayers: [], // Layer info loaded from layers_dir if needed
      model3Url,
      metadata: {
        seed: data.seed ?? 0,
        width: data.width ?? 1024,
        height: data.height ?? 1024,
        source: data.source ?? 'workflow_v0.10.2',
        layers_dir: layersDir,
        psd_path: data.psd_path || '',
        output_dir: data.output_dir || '',
        character_id: data.character_id || '',
      },
      createdAt: data.created_at || new Date().toISOString(),
      imagePath: data.image_path || '',
      layersDir,
      psdPath: data.psd_path || '',
      psdUrl: data.psd_url || outputUrlFromPath(data.psd_path || ''),
      model3Json: data.model3_json || '',
      outputDir: data.output_dir || '',
      characterId: data.character_id || '',
      width: data.width ?? 1024,
      height: data.height ?? 1024,
      promptUser: data.prompt_user || '',
      effectivePrompt: data.effective_prompt || '',
      promptSent: data.prompt_sent || '',
      promptLang: data.prompt_lang || '',
      promptMismatch: !!data.prompt_mismatch,
      fallback: !!data.fallback,
      fallbackReason: data.fallback_reason || '',
      incomplete: !!data.incomplete,
      incompleteReason: data.incomplete_reason || '',
      sizeDowngraded: !!data.size_downgraded,
    };
  }

  // ---------- chat ----------

  async chat(
    messages: ChatMessage[],
    onChunk: (text: string) => void,
    characterId?: string,
    systemPrompt?: string,
    externalSignal?: AbortSignal,
  ): Promise<void> {
    // v0.10.1: Use SSE chat/stream endpoint with snake_case payload matching Go ChatRequest
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 2 * 60_000);
    // 离开页面时（外部 signal abort）必须真正中断 SSE 流：否则 reader.read()
    // 循环会继续往已卸载组件里 setState、连接也一直占着后端。与 generateStream
    // 的 M10 处理同一模式。
    const onExternalAbort = () => controller.abort();
    if (externalSignal) {
      if (externalSignal.aborted) controller.abort();
      else externalSignal.addEventListener('abort', onExternalAbort, { once: true });
    }
    try {
      // Convert messages to Go format: { role, content } history array + single message
      const history = messages.slice(0, -1).map(m => ({
        role: m.role,
        content: m.content,
      }));
      const lastMessage = messages[messages.length - 1];
      const payload: Record<string, unknown> = {
        character_id: characterId,
        message: lastMessage?.content || '',
        history,
        stream: true,
      };
      if (systemPrompt && systemPrompt.trim()) {
        payload.system_prompt = systemPrompt.trim();
      }
      const res = await fetch(`${this.baseURL}/api/chat/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        throw new APIError(
          `对话请求失败：${res.status} ${res.statusText}`,
          res.status,
        );
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed.startsWith('data:')) continue;
          const payload = trimmed.slice(5).trim();
          if (!payload) continue;
          if (payload === '[DONE]') return;
          try {
            const parsed = JSON.parse(payload) as {
              type?: string;
              chunk?: string;
              content?: string;
              reply?: string;
              error?: string;
              finished?: boolean;
            };
            if (parsed.error) {
              throw new APIError(parsed.error, 500);
            }
            // Support multiple chunk shapes from Go stream
            const text = parsed.chunk || parsed.content || parsed.reply;
            if (text) onChunk(text);
            if (parsed.finished) return;
          } catch (err) {
            if (err instanceof APIError) throw err;
          }
        }
      }
    } finally {
      clearTimeout(timeout);
      if (externalSignal) externalSignal.removeEventListener('abort', onExternalAbort);
    }
  }

  // ---------- export ----------

  /**
   * 下载真正的 Live2D zip 包（M11）。
   *
   * 此前导出中心把 model3.json 的 URL 配上 .zip 文件名塞给 <a download>，
   * 用户下到的是改名的 JSON，打开必损坏。这里走后端 download=true 的二进制
   * 通道，校验 Content-Type 后以 Blob 落盘，并采用后端 Content-Disposition
   * 给出的真实文件名。model_dir 指向已构建目录时，Go 后端直接打包、不重跑构建。
   */
  async exportModelZip(
    characterId: string,
    opts: { layersDir?: string; modelDir?: string; projectId?: string; motion?: string } = {},
  ): Promise<{ blob: Blob; filename: string }> {
    const payload: Record<string, unknown> = {
      character_id: characterId,
      format: 'live2d-package',
      download: true,
    };
    if (opts.modelDir) payload.model_dir = opts.modelDir;
    if (opts.motion) payload.motion = opts.motion;
    if (opts.layersDir) payload.layers_dir = opts.layersDir;
    if (opts.projectId) payload.project_id = opts.projectId;

    const res = await fetch(`${this.baseURL}/api/export/live2d`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      let msg = `导出失败：${res.status} ${res.statusText}`;
      try {
        const errData = await res.json();
        if (errData.error) msg = errData.error;
      } catch { /* 非 JSON 错误体时保留状态行 */ }
      throw new APIError(msg, res.status);
    }
    const contentType = res.headers.get('content-type') || '';
    if (!contentType.includes('zip')) {
      throw new Error('导出响应不是 zip 二进制包');
    }
    let filename = 'live2d_model.zip';
    const match = /filename="?([^"]+)"?/.exec(res.headers.get('content-disposition') || '');
    if (match?.[1]) filename = match[1];
    const blob = await res.blob();
    return { blob, filename };
  }

  async exportModel(
    characterId: string,
    format: ExportFormat,
    layersDir?: string,
    opts?: { workId?: string; modelName?: string; taskId?: string; projectId?: string },
  ): Promise<{
    model3_json?: string;
    texture?: string;
    model_path?: string;
    output_dir?: string;
    success: boolean;
    /** 该模型包能否被 Live2D 运行时直接加载（构建期官方 Cubism Core 验收通过才为 true）。 */
    runtime_ready?: boolean;
    blocker?: string;
  }> {
    // v0.10.1: POST /api/export/live2d with JSON body (not GET with query params)
    const payload: Record<string, unknown> = {
      character_id: characterId,
      format,
    };
    if (layersDir) payload.layers_dir = layersDir;
    // 作品 id + 模型名：后端据此把每个模型导出到独立目录并挂到作品下，
    // 同一作品可以保留多个模型，不会互相覆盖。
    if (opts?.workId) payload.work_id = opts.workId;
    if (opts?.modelName) payload.model_name = opts.modelName;
    if (opts?.taskId) payload.client_task_id = opts.taskId;
    if (opts?.projectId) payload.project_id = opts.projectId;
    const res = await this.request<unknown>('/api/export/live2d', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    // 内层 data 不一定带 success；统一合并外层 envelope 的结论，
    // 避免上层把 undefined 当成失败，也避免内层显式 false 被外层 true 覆盖。
    const data = (extractData<any>(res) ?? {}) as Record<string, unknown>;
    const envelopeOk = (res as { success?: boolean } | null)?.success !== false;
    return { ...(data as any), success: envelopeOk && data.success !== false };
  }

  /** PSD 分层方案：调用后端 /api/export/psd 对角色立绘执行分层规划。 */
  async exportPSDPlan(
    imagePath: string,
    useAI = false,
    edited?: { layers_dir: string; layers: LayerEdit[]; canvas_width: number; canvas_height: number },
    projectId?: string,
  ): Promise<{
    layers?: number;
    plan?: string;
    plan_dir?: string;
    psd_path?: string;
    applied?: boolean;
    success: boolean;
  }> {
    const payload = {
      image_path: imagePath,
      use_ai: useAI,
      ...(projectId ? { project_id: projectId } : {}),
      ...edited,
    };
    const res = await this.request<unknown>('/api/export/psd', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    // 关键修复：Go 的 PSDLayerResponse 内层没有 success 字段，只有外层 envelope 有。
    // 旧实现直接把内层 data 返回，导致 `psdResult.success` 恒为 undefined，
    // 导出页的 PSD 选项 100% 报「PSD 分层方案生成失败」。
    const data = (extractData<any>(res) ?? {}) as {
      layers?: number;
      plan?: string;
      plan_dir?: string;
      psd_path?: string;
      applied?: boolean;
    };
    const envelopeOk = (res as { success?: boolean } | null)?.success !== false;
    return { ...data, success: envelopeOk };
  }

  // ---------- health ----------

  // 连接指示器专用探针：只要收到任何 HTTP 响应即视为「后端可达」。
  // /api/health 在缺少可选 Python 依赖（PIL/numpy）时返回 503，表示「生成能力降级」
  // 而非「后端离线」；若用 res.ok 判断，会把降级误报成 Offline。缺项详情由
  // /health 环境自检页与 /api/status 呈现。
  async healthCheck(): Promise<boolean> {
    try {
      const res = await fetch(`${this.baseURL}/api/health`, {
        signal: AbortSignal.timeout?.(5000),
      });
      // 开发期后端不在时，Next 的 rewrite 代理会用 5xx 纯文本冒充响应；
      // 只有 503 + JSON（后端降级但活着）才算「可达」。其余 5xx 视为离线。
      if (res.status >= 500 && res.status !== 503) return false;
      const contentType = res.headers.get('content-type') || '';
      if (res.status === 503 && !contentType.includes('application/json')) return false;
      return true;
    } catch {
      return false;
    }
  }

  /** 可选增强模型清单及经过文件校验的下载状态。 */
  async listOptionalModels(): Promise<OptionalModel[] | null> {
    try {
      const res = await this.request<unknown>('/api/models/optional', undefined, 15_000);
      const data = extractData<{ components?: OptionalModel[] }>(res);
      return data?.components ?? [];
    } catch {
      return null;
    }
  }

  async startOptionalModel(name: string, acceptedLicense?: string) {
    return this.request<unknown>('/api/models/optional/download', {
      method: 'POST',
      body: JSON.stringify({ name, accepted_license: acceptedLicense }),
    });
  }

  async cancelOptionalModel(name: string) {
    return this.request<unknown>('/api/models/optional/cancel', {
      method: 'POST',
      body: JSON.stringify({ name }),
    });
  }

  async getCapabilities(): Promise<CapabilityGroup[] | null> {
    const response = await this.request<unknown>('/api/capabilities', undefined, 65_000);
    return extractData<{capabilities?:CapabilityGroup[]}>(response)?.capabilities ?? null;
  }

  async installCapability(group: string) {
    return this.request<unknown>('/api/capabilities/download', {
      method:'POST', body:JSON.stringify({group}),
    });
  }

  async capabilityInstallStatus(group: string) {
    const response=await this.request<unknown>(`/api/capabilities/${encodeURIComponent(group)}`);
    return extractData<{status:string;error?:string;tail?:string}>(response);
  }

  /** 环境自检（P2）：解释器/脚本目录/产物可写/面捕三件套/回环绑定。 */
  async getDiagnostics(): Promise<DiagnosticsReport | null> {
    try {
      // 后端要现起 Python 探解释器、枚举 GPU 运行时、再列一次图像上游；
      // 实测热机 11.5s（冷启动更久），旧的 15s 上限一碰上 Next rewrites
      // 代理或冷启动就超时，页面停在「正在检查…」。给 60s 并把失败原因
      // 交回页面显示（见 health.tsx）。
      const res = await this.request<unknown>('/api/diagnostics', undefined, 60_000);
      return extractData<DiagnosticsReport>(res);
    } catch {
      return null;
    }
  }

  /** GPU 与推理运行时探测（后端真源 core/gpu_probe.py）。失败返回 null，不猜。 */
  async getGpuStatus(): Promise<GpuProbeReport | null> {
    try {
      const res = await this.request<unknown>('/api/gpu', undefined, 8_000);
      return extractData<GpuProbeReport>(res);
    } catch {
      return null;
    }
  }

  async getStatus(): Promise<SystemStatus | null> {
    try {
      const now = () => (typeof performance !== 'undefined' ? performance.now() : Date.now());
      const startedAt = now();
      const res = await this.request<unknown>('/api/status', undefined, 5000);
      const latencyMs = Math.round(now() - startedAt);
      const wrapper = res as { data?: unknown };
      const data: Record<string, unknown> =
        (wrapper?.data as Record<string, unknown> | undefined) ??
        (res as Record<string, unknown> | undefined) ??
        {};
      const services = Array.isArray(data.services)
        ? (data.services as Array<{ name: string; available: boolean; version?: string }>)
        : [];
      // GPU 状态单独探测：探测失败保持 undefined，让 UI 显示「未探测」，
      // 不用 false 冒充「没有 GPU」（后端已能用，误报不可逆）。
      const gpu = await this.getGpuStatus();
      const usableGpu = Boolean(
        gpu?.available && gpu.recommendation?.device && gpu.recommendation.device !== 'cpu',
      );
      return {
        apiConnected: true,
        latencyMs,
        gpuAvailable: gpu ? usableGpu : undefined,
        gpuName: gpu?.adapters?.find((a) => a.vendor && a.vendor !== 'OTHER')?.name,
        version: (data.version as string) ?? `v${APP_VERSION}`,
        modelsLoaded: services.map((s) => s.name),
        providers: services.map((s) => ({
          id: s.name as never,
          name: s.name,
          available: s.available,
        })),
      } as SystemStatus;
    } catch {
      return null;
    }
  }

  // ---------- cross-page pipeline ----------

  async getLatestGeneration(options: { timeoutMs?: number; throwOnError?: boolean } = {}): Promise<LatestGeneration | null> {
    try {
      const res = await this.request<unknown>('/api/generations/latest', undefined, options.timeoutMs ?? 15_000);
      return extractData<LatestGeneration>(res);
    } catch (err) {
      // 没有任何生成记录是全新工作台的正常状态，后端以 404 表达，不应显示为读取失败。
      if (err instanceof APIError && err.status === 404) return null;
      if (options.throwOnError) throw err;
      return null;
    }
  }

  /** 工作台左栏的作品历史（新的在前）。offset 用于翻页，缺省 0 与旧行为一致。 */
  async listGenerations(
    limit = 20,
    options: { offset?: number; timeoutMs?: number; throwOnError?: boolean } = {},
  ): Promise<GenerationRecord[]> {
    try {
      let query = `/api/generations?limit=${limit}`;
      if (options.offset && options.offset > 0) query += `&offset=${options.offset}`;
      const res = await this.request<unknown>(
        query,
        undefined,
        options.timeoutMs ?? 15_000,
      );
      const data = extractData<{ generations?: GenerationRecord[] }>(res);
      return Array.isArray(data?.generations) ? data.generations : [];
    } catch (err) {
      if (options.throwOnError) throw err;
      return [];
    }
  }

  /** 作品改名 / 分类（PATCH /api/generations）。只改记录，不动磁盘产物。 */
  async updateWork(
    id: string,
    patch: { name?: string; category?: string },
  ): Promise<GenerationRecord | null> {
    const payload: Record<string, unknown> = { id };
    if (patch.name !== undefined) payload.name = patch.name;
    if (patch.category !== undefined) payload.category = patch.category;
    const res = await this.request<unknown>('/api/generations', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
    return extractData<GenerationRecord>(res) ?? null;
  }

  /** 登记一份"已有图片"的作品：从分层开始，不经过生成。 */
  async createWork(
    imagePath: string,
    name = '',
    category = '',
    projectId?: string,
  ): Promise<GenerationRecord | null> {
    const res = await this.request<unknown>('/api/generations', {
      method: 'POST',
      body: JSON.stringify({ image_path: imagePath, name, category, ...(projectId ? { project_id: projectId } : {}) }),
    });
    return extractData<GenerationRecord>(res) ?? null;
  }

  /** 回收站列表（新的在前）。产物可能已被手动删掉，这里不做存活过滤。 */
  async listTrash(): Promise<GenerationRecord[]> {
    const res = await this.request<unknown>('/api/generations/trash', undefined, 15_000);
    const data = extractData<{ generations?: GenerationRecord[] }>(res);
    return Array.isArray(data?.generations) ? data.generations : [];
  }

  /** 移入回收站：只动记录，磁盘产物原样保留，可以恢复。 */
  async trashWork(id: string): Promise<void> {
    await this.request<unknown>('/api/generations/trash', {
      method: 'POST',
      body: JSON.stringify({ id }),
    });
  }

  /** 从回收站恢复。 */
  async restoreWork(id: string): Promise<GenerationRecord | null> {
    const res = await this.request<unknown>('/api/generations/restore', {
      method: 'POST',
      body: JSON.stringify({ id }),
    });
    return extractData<GenerationRecord>(res) ?? null;
  }

  /** 永久删除前的预览：界面必须先拿它做二次确认，不能直接删。 */
  async getPurgePlan(id: string): Promise<PurgePlan> {
    const res = await this.request<unknown>(
      `/api/generations/purge-plan?id=${encodeURIComponent(id)}`,
      undefined,
      15_000,
    );
    const data = extractData<PurgePlan>(res);
    if (!data) throw new APIError('无法获取删除预览', 500);
    return data;
  }

  /** 永久删除。服务端还要求 confirm=true，缺省一律拒绝。 */
  async purgeWork(id: string): Promise<PurgePlan> {
    const res = await this.request<unknown>(
      `/api/generations?id=${encodeURIComponent(id)}&confirm=true`,
      { method: 'DELETE' },
    );
    const data = extractData<PurgePlan>(res);
    if (!data) throw new APIError('永久删除未返回结果', 500);
    return data;
  }

  /** 读取分层目录的图层索引（layer_guide.json 的 Web 版）。 */
  async listLayers(dir: string): Promise<LayersIndex> {
    const res = await this.request<unknown>(
      `/api/layers?dir=${encodeURIComponent(dir)}`,
      undefined,
      30_000,
    );
    return extractData<LayersIndex>(res);
  }

  async saveLayerEdits(layersDir: string, layers: LayerEdit[], width: number, height: number): Promise<LayersIndex> {
    const res = await this.request<unknown>('/api/layers', {
      method: 'PUT',
      body: JSON.stringify({ layers_dir: layersDir, layers, canvas_width: width, canvas_height: height }),
    });
    return extractData<LayersIndex>(res);
  }

  async segmentImage(
    imagePath = '',
    method: 'semantic' | 'semantic_auto' | 'kmeans' | 'portrait' | 'portrait_basic' | 'portrait_standard' = 'semantic_auto',
    projectId?: string,
  ): Promise<SegmentResult> {
    // Segmentation runs a real model (ISNet foreground on CPU ≈ 1~2s plus the
    // colour/edge split; K-means is faster), hence the generous timeout.
    const res = await this.request<unknown>(
      '/api/segment',
      { method: 'POST', body: JSON.stringify({ image_path: imagePath, method, ...(projectId ? { project_id: projectId } : {}) }) },
      30 * 60_000,
    );
    return extractData<SegmentResult>(res);
  }

  // ---------- generation providers ----------

  /**
   * 查询图像生成的上游路由状态：哪些 provider 已配置可用（含外部
   * OpenAI 兼容大模型端点）、哪些已注册但缺 Key。
   */
  async listProviders(): Promise<{
    available: Array<{ name: string; display_name: string; requires_key: boolean }>;
    registered: string[];
    detail?: ProviderStatusItem[];
    vault_available?: boolean;
    query_ok: boolean;
  }> {
    try {
      const res = await this.request<unknown>('/api/providers', undefined, 15_000);
      return extractData<any>(res);
    } catch {
      return { available: [], registered: [], query_ok: false };
    }
  }

  // ---------- 设置页（本机生图上游） ----------

  /** 读取设置页数据；keys 只有布尔，绝不包含 Key 内容。 */
  async getSettings(timeoutMs = 60_000, includeRuntime = true): Promise<ImageSettingsPayload> {
    const path = includeRuntime ? '/api/settings' : '/api/settings?include_runtime=false';
    const res = await this.request<unknown>(path, undefined, timeoutMs);
    return extractData<ImageSettingsPayload>(res);
  }

  /** 保存设置：secrets 里空字符串表示删除该 Key，缺省表示保持不变。 */
  async updateSettings(
    update: SettingsUpdatePayload,
  ): Promise<{ settings: ImageSettingsPayload; warnings: string[] }> {
    const res = await this.request<unknown>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(update),
    });
    return extractData<{ settings: ImageSettingsPayload; warnings: string[] }>(res);
  }

  /** 真实出图测试（会消耗一次上游额度）。 */
  async testProvider(provider: string): Promise<ProviderTestResult> {
    const res = await this.request<unknown>(
      '/api/settings/test',
      { method: 'POST', body: JSON.stringify({ provider }) },
      180_000,
    );
    return extractData<ProviderTestResult>(res);
  }

  // ---------- external asset import ----------

  async importCubismModel(file: File): Promise<CubismImportResult> {
    return this.uploadMultipart<CubismImportResult>('/api/import/model', file, 'file', 5 * 60_000);
  }

  /**
   * 导入外部 PSD：提取像素图层为整幅画布 PNG；preset 控制保留的部件范围。
   * projectId 传入时后端会把产物目录/PSD 追加进该项目 links（去重），
   * 不传则与旧行为完全一致。
   */
  async importPSD(
    file: File,
    preset: 'minimal' | 'default' | 'full' = 'default',
    projectId?: string,
  ): Promise<ImportResult> {
    const fields: Record<string, string> = { preset };
    if (projectId) fields.project_id = projectId;
    return this.uploadMultipart<ImportResult>('/api/import/psd', file, 'file', 10 * 60_000, fields);
  }

  /** 导入多张 PNG（按提交顺序作为图层集）。projectId 传入时同样关联项目 links。 */
  async importPNGs(files: File[], projectId?: string): Promise<ImportResult> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10 * 60_000);
    try {
      const form = new FormData();
      for (const f of files) form.append('files', f);
      if (projectId) form.append('project_id', projectId);
      const res = await fetch(`${this.baseURL}/api/import/pngs`, {
        method: 'POST',
        body: form,
        signal: controller.signal,
      });
      if (!res.ok) {
        let errMsg = `导入失败：${res.status} ${res.statusText}`;
        try {
          const errData = await res.json();
          if (errData.error) errMsg = errData.error;
        } catch { /* ignore */ }
        throw new APIError(errMsg, res.status);
      }
      return extractData<ImportResult>(await res.json());
    } finally {
      clearTimeout(timeout);
    }
  }

  private async uploadMultipart<T>(
    path: string,
    file: File,
    field: string,
    timeoutMs: number,
    fields?: Record<string, string>,
  ): Promise<T> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const form = new FormData();
      form.append(field, file);
      if (fields) {
        for (const [key, value] of Object.entries(fields)) {
          form.append(key, value);
        }
      }
      const res = await fetch(`${this.baseURL}${path}`, {
        method: 'POST',
        body: form,
        signal: controller.signal,
      });
      if (!res.ok) {
        let errMsg = `导入失败：${res.status} ${res.statusText}`;
        try {
          const errData = await res.json();
          if (errData.error) errMsg = errData.error;
        } catch { /* ignore */ }
        throw new APIError(errMsg, res.status);
      }
      return extractData<T>(await res.json());
    } finally {
      clearTimeout(timeout);
    }
  }

  // ---------- exported model list ----------

  /** 列出 output 下全部已导出的 Live2D 模型（新→旧）。 */
  async listExportedModels(): Promise<ExportedModelInfo[]> {
    try {
      const res = await this.request<unknown>('/api/generations/models', undefined, 15_000);
      const data = extractData<{ models?: ExportedModelInfo[] }>(res);
      return Array.isArray(data?.models) ? data.models : [];
    } catch {
      return [];
    }
  }

  // ---------- upload ----------

  /** 上传一张图片到 output/uploads/，返回服务器路径与 Web URL。 */
  async uploadImage(file: File): Promise<{ path: string; url: string }> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 120_000);
    try {
      const form = new FormData();
      form.append('file', file);
      const res = await fetch(`${this.baseURL}/api/upload`, {
        method: 'POST',
        body: form,
        signal: controller.signal,
      });
      if (!res.ok) {
        let errMsg = `上传失败：${res.status} ${res.statusText}`;
        try {
          const errData = await res.json();
          if (errData.error) errMsg = errData.error;
        } catch { /* ignore */ }
        throw new APIError(errMsg, res.status);
      }
      return extractData<{ path: string; url: string }>(await res.json());
    } finally {
      clearTimeout(timeout);
    }
  }

  // ---------- desktop pet ----------

  /**
   * 部署桌面桌宠：后端会先用官方 Cubism Core 做像素级验收，
   * 通过后拉起原生透明窗口并等待首帧。需要 Windows + live2d-py。
   */
  async deployDesktop(
    modelDir: string,
  ): Promise<{ deployed?: boolean; runtime_verified?: boolean; [key: string]: unknown }> {
    const res = await this.request<unknown>(
      '/api/deploy/desktop',
      { method: 'POST', body: JSON.stringify({ model_dir: modelDir }) },
      120_000,
    );
    return extractData<any>(res);
  }

  async desktopStatus(): Promise<{ deployed: boolean; deployment_status: string }> {
    const res = await this.request<unknown>('/api/deploy/desktop/status');
    return extractData<{ deployed: boolean; deployment_status: string }>(res);
  }

  // ---------- native face tracking ----------

  /**
   * 启动原生面捕：后端拉起 Rust face_tracker 子进程（ONNX YuNet 检测）。
   * 二进制未编译或配置禁用时抛 APIError（501），消息可直接展示给用户。
   */
  async startTracking(): Promise<void> {
    await this.request<unknown>('/api/tracking/start', { method: 'POST' }, 60_000);
  }

  /** 停止原生面捕采集（子进程保留，可再次启动）。 */
  async stopTracking(): Promise<void> {
    await this.request<unknown>('/api/tracking/stop', { method: 'POST' }, 60_000);
  }

  /** 查询原生面捕状态（running / available / enabled）。 */
  async getTrackingStatus(): Promise<TrackingStatus> {
    const res = await this.request<unknown>('/api/tracking/status');
    return extractData<TrackingStatus>(res);
  }

  // ---------- character references & embedding ----------

  /** 为角色登记某个视角的参考图（imagePath 来自 uploadImage().path）。 */
  async addCharacterReference(
    id: string,
    imagePath: string,
    view: 'front' | 'side' | 'back',
  ): Promise<{ card: Character; embedding_extracted: boolean; embedding_note?: string }> {
    const res = await this.request<unknown>(
      `/api/characters/${encodeURIComponent(id)}/references`,
      { method: 'POST', body: JSON.stringify({ image_path: imagePath, view }) },
    );
    return extractData<any>(res);
  }

  /** 重新提取角色视觉 embedding（CLIP 可用时用 CLIP，否则直方图）。 */
  async recomputeCharacterEmbedding(
    id: string,
  ): Promise<{ has_embedding: boolean; dim: number; reason?: string }> {
    const res = await this.request<unknown>(
      `/api/characters/${encodeURIComponent(id)}/embedding`,
      { method: 'POST' },
      10 * 60_000,
    );
    return extractData<any>(res);
  }
}

/** 环境自检（GET /api/diagnostics）的单条检查项。 */
export interface DiagnosticCheck {
  key: string;
  label: string;
  ok: boolean;
  detail?: string;
  issues?: string[];
}

export interface DiagnosticsReport {
  version: string;
  os: string;
  host: string;
  port: number;
  checks: DiagnosticCheck[];
  python_path: string;
  output_dir: string;
  /** 后端报出的真实日志目录；页面照它显示，不再写死。 */
  log_dir?: string;
}

export interface OptionalModel {
  name: string;
  url: string;
  rel_path: string;
  size_hint_mb: number;
  note: string;
  requires_pkg: string;
  state: 'idle' | 'downloading' | 'ready' | 'error' | 'cancelled';
  progress: number;
  downloaded_mb: number;
  total_mb: number;
  message?: string;
  license?: string;
  license_url?: string;
  verified?: boolean;
}

export interface CapabilityGroup {
  group:string;
  label:string;
  installed:boolean;
  partial:boolean;
  modules:Record<string,boolean>;
  package_directory?:string;
  job_status?:'running'|'done'|'failed';
  job_tail?:string;
  job_error?:string;
}

/** 原生面捕状态（GET /api/tracking/status） */
export interface TrackingStatus {
  running: boolean;
  available: boolean;
  enabled?: boolean;
  source: string;
  camera_id: number;
  smoothing?: number;
  deadzone?: number;
}

export interface LatestGeneration {
  production_job?: string;
  character_id: string;
  image_path: string;
  image_url: string;
  layers_dir: string;
  layer_count: number;
  segmentation_method: string;
  psd_path: string;
  psd_url: string;
  model3_json: string;
  created_at: string;
  /** 作品 id（后端生成；旧记录按产物路径哈希推导） */
  id?: string;
  /** 作品名：用户起的名字，用于区分多个作品 */
  name?: string;
  /** 自定义分类 */
  category?: string;
  /** 一个作品下的多个模型（多模型 / 模型命名） */
  models?: WorkModelEntry[];
  updated_at?: string;
  /** 来源：generate（生成）| upload（已有图片） */
  source?: string;
  /** Go 后端补充的派生字段：Web 可加载的 model3.json 地址 */
  model3_url?: string;
  /** Go 后端补充的派生字段：模型目录（桌宠部署 model_dir） */
  output_dir?: string;
  width?: number;
  height?: number;
  prompt?: string;
  prompt_sent?: string;
  prompt_lang?: string;
  prompt_mismatch?: boolean;
  /** 占位图标记：见 GenerationRecord。 */
  fallback?: boolean;
  fallback_reason?: string;
  /** 部分成功：立绘是真的，但后续阶段失败。 */
  incomplete?: boolean;
  incomplete_reason?: string;
  /** 上游把请求尺寸降了（免密通道像素上限）。 */
  size_downgraded?: boolean;
}

/** 一个作品下的一次导出产物。同一作品可以有多份，各自命名。 */
export interface WorkModelEntry {
  id: string;
  name: string;
  model3_json: string;
  model3_url?: string;
  model_dir?: string;
  created_at?: string;
  runtime_ready?: boolean;
}

/** 作品历史接口 /api/generations 返回的单条记录（与 latest_generation 同契约）。 */
export type GenerationRecord = LatestGeneration & {
  effective_prompt?: string;
  model_dir?: string;
};

/** 永久删除预览里的一条路径。reason 非空 = 受保护，不会被删。 */
export interface PurgeCandidate {
  path: string;
  kind: 'file' | 'dir';
  reason?: string;
}

/** 永久删除预览：删什么、护什么、为什么。 */
export interface PurgePlan {
  work_id: string;
  in_trash: boolean;
  deletable: PurgeCandidate[];
  protected: PurgeCandidate[];
  failed?: PurgeCandidate[];
}

export interface LayerEdit {
  name: string;
  visible: boolean;
  opacity: number;
}

export interface LayerIndexEntry {
  name: string;
  sha256?: string;
  draw_index: number;
  url: string;
  bbox?: number[];
  size?: number[];
  pixel_count?: number;
  visible?: boolean;
  opacity?: number;
}

export interface LayersIndex {
  layers_dir: string;
  canvas_width?: number;
  canvas_height?: number;
  preview_url?: string;
  layer_count: number;
  layers: LayerIndexEntry[];
}

/**
 * 后端 progress 广播的 stage 名 → 前端流水线步骤 id。
 * 覆盖 GenerateCharacter 的粗粒度阶段与导出 StageTracker 的 Python 阶段名；
 * 未识别的阶段退回 generating（仅更新 message，不推进步骤）。
 */
export function progressMessageToStep(
  stage: string,
  progress: number,
  message?: string,
): GenerationStep {
  const id: PipelineStatus = (() => {
    switch (stage) {
      case 'starting':
        return 'queued';
      case 'generating':
      case 'generate':
        return 'generating';
      case 'qa':
      case 'qa_check':
        return 'qa';
      case 'optimizing':
        return 'optimizing';
      case 'segmenting':
      case 'layering':
        return 'segmenting';
      case 'rigging':
        return 'rigging';
      case 'done':
        return 'done';
      case 'error':
        return 'error';
      default:
        return 'generating';
    }
  })();
  return {
    id,
    label: '',
    status: stage === 'error' ? 'error' : stage === 'done' ? 'done' : 'active',
    progress,
    message,
  };
}

const OUTPUT_URL_PREFIX = '/output/';
const OUTPUT_PATH_SEP = '/output/';

/** 把 output 目录内的服务器绝对路径（含 Windows 反斜杠）转成 /output/ Web URL。 */
export function outputUrlFromPath(path: string): string {
  const normalized = String(path || '').split('\\').join('/');
  const idx = normalized.indexOf(OUTPUT_PATH_SEP);
  if (idx < 0) return '';
  const rel = normalized.substring(idx + OUTPUT_PATH_SEP.length);
  return OUTPUT_URL_PREFIX.concat(rel);
}

/** 从 latest_generation.json 记录里的 model3_json 服务器路径推导 Web URL。 */
export function modelUrlFromRecord(
  record: Pick<LatestGeneration, 'model3_url' | 'model3_json'>,
): string {
  if (record.model3_url) return record.model3_url;
  return outputUrlFromPath(record.model3_json);
}

/** 同 outputUrlFromPath，名字更贴近调用点（model3_json 路径）。 */
export function modelUrlFromPath(path: string): string {
  return outputUrlFromPath(path);
}

/** 从 model3_json 服务器路径推导模型目录（桌宠部署所需 model_dir）。 */
export function modelDirFromRecord(
  record: Pick<LatestGeneration, 'output_dir' | 'model3_json'>,
): string {
  if (record.output_dir) return record.output_dir;
  const normalized = String(record.model3_json || '').split('\\').join('/');
  const idx = normalized.lastIndexOf('/');
  if (idx < 0) return '';
  return normalized.substring(0, idx);
}

export interface SegmentedLayer {
  name: string;
  part_name: string;
  url: string;
  pixel_count: number;
  group_path?: string;
  part?: string | null;
  side?: 'left' | 'right' | null;
}

export interface SegmentResult {
  method: string;
  layers_dir: string;
  layer_count: number;
  layers: SegmentedLayer[];
  composite_preview: string;
  source_image_url: string;
  psd_path: string;
  psd_url: string;
  psd_success: boolean;
  psd_error?: string;
  manifest_path?: string;
  manifest_url?: string;
  manifest_version?: string;
  source?: string;
  rig_ready?: boolean;
  quality_ready?: boolean;
  preview_ready?: boolean;
  missing_required?: string[];
  manual_required?: string[];
  derived_parts?: string[];
  parsing?: {backend:string;changed?:Record<string,number>};
  learned_fills?: number;
  geometry_quality?: {
    version?: string;
    status?: string;
    reasons?: string[];
    unverified_checks?: string[];
  };
  warnings?: string[];
  custom_models?: string[];
}

export interface ImportResult {
  ok?: boolean;
  layers_dir: string;
  layer_count: number;
  layers: Array<{
    name: string;
    path: string;
    url?: string;
    pixel_count?: number;
    group?: string;
    group_path?: string;
    part?: string | null;
    side?: 'left' | 'right' | null;
  }>;
  psd_url?: string;
  canvas?: [number, number];
  total_found?: number;
  preset?: 'minimal' | 'default' | 'full';
  filtered_count?: number;
  recognized_count?: number;
  /** 传入 project_id 时后端回显；关联失败时产物仍在但项目未写入。 */
  project_id?: string;
  project_association_failed?: boolean;
}

export interface ExportedModelInfo {
  model3_json: string;
  output_dir: string;
  model3_url: string;
  name: string;
  mod_time?: string;
}

export interface CubismImportResult {
  ok: boolean;
  models: Array<{ name: string; work_id: string; model3_json: string; model3_url: string;
    output_dir: string; core_consistency: boolean; texture_count: number; runtime_ready: false; qualified: false }>;
  file_count: number;
  expanded_bytes: number;
  source_sha256: string;
  source_url: string;
  validation_scope: string;
}

/**
 * 推导后端 WebSocket 地址。
 * WS 不受 CORS 约束，可直连后端；优先用注入/内联的后端地址，
 * 否则退回当前源（依赖 dev server 代理转发 upgrade）。
 */
export function getBackendWsUrl(path: string): string {
  const httpBase =
    (typeof window !== 'undefined' &&
      (window as unknown as { __LIVE2D_API_URL__?: string }).__LIVE2D_API_URL__) ||
    process.env.NEXT_PUBLIC_API_URL ||
    (typeof window !== 'undefined' ? window.location.origin : '');
  return httpBase.replace(/^http/, 'ws').replace(/\/$/, '') + path;
}

export const apiClient = new APIClient();

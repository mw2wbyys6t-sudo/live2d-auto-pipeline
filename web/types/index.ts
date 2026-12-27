// 工作台前端的类型中枢（品牌名统一取自 lib/brand.ts）

export interface Project {
  schema_version: 1;
  project_id: string;
  name: string;
  profile: string;
  cover: string;
  original_artwork: string;
  stage: 'creation' | 'layers' | 'modeling' | 'animation' | 'debug';
  status: 'draft' | 'in_progress' | 'blocked' | 'ready';
  links: {
    character_id?: string;
    work_ids: string[];
    generation_task_ids: string[];
    layers_dirs: string[];
    psd_paths: string[];
    models: Array<{ work_id?: string; model3_json: string; model_dir: string; runtime_ready?: boolean }>;
    export_paths: string[];
  };
  versions: unknown[];
  created_at: string;
  updated_at: string;
}

export interface ProjectInput {
  name: string;
  profile?: string;
  cover?: string;
  original_artwork?: string;
  work_id?: string;
}

// ---------- Characters ----------

export interface Character {
  id: string;
  name: string;
  description?: string;
  personality?: string;
  appearance?: string;
  colorPalette?: ColorPalette;
  referenceImages?: ReferenceImage[];
  thumbnailUrl?: string;
  modelUrl?: string;
  embeddingStatus?: 'pending' | 'processing' | 'ready' | 'failed';
  embeddingId?: string;
  generationCount: number;
  createdAt: string;
  updatedAt: string;
  outfits?: Outfit[];
}

export interface CharacterCreate {
  name: string;
  description?: string;
  personality?: string;
  appearance?: string;
  colorPalette?: ColorPalette;
  referenceImages?: File[];
}

export interface CharacterCard {
  id: string;
  name: string;
  thumbnailUrl?: string;
  createdAt: string;
  generationCount: number;
}

export interface ColorPalette {
  primary: string;
  secondary: string;
  hair: string;
  eyes: string;
  skin: string;
  accent: string;
}

export interface ReferenceImage {
  id: string;
  view: 'front' | 'side' | 'back' | 'extra';
  url: string;
  filename: string;
}

export interface Outfit {
  id: string;
  name: string;
  description?: string;
  thumbnailUrl?: string;
}

// ---------- Generation ----------

export type ProviderId = 'pollinations' | 'seedream' | 'sensenova' | 'openai' | 'local';
export type Resolution = 512 | 768 | 1024 | 1536 | 2048;
export type StylePreset =
  | 'moe'
  | 'realistic'
  | 'chibi'
  | 'anime'
  | 'watercolor'
  | 'lineart'
  | 'pixel'
  | 'cyberpunk';

export type SegmentationMethod = 'kmeans' | 'semantic' | 'semantic_auto' | 'portrait' | 'portrait_basic' | 'portrait_standard';

export interface GenerationRequest {
  prompt: string;
  projectId?: string;
  /** 客户端预生成的幂等任务 ID；发送到后端时映射为 client_task_id。 */
  taskId?: string;
  negativePrompt?: string;
  /** 界面上的偏好标记，不透传给后端；真正生效的引擎见 engine。 */
  provider?: ProviderId;
  width: number;
  height: number;
  /** 后端当前不消费 style：保留为可选。 */
  style?: StylePreset;
  seed?: number;
  characterId?: string;
  characterConsistency: boolean;
  /** 后端当前不消费 steps / cfg：保留为可选。 */
  steps?: number;
  cfg?: number;
  segmentationMethod?: SegmentationMethod;
  /** 生图引擎（auto / comfyui / sd_webui / …）；留空 = 后端按优先级自动选择。 */
  engine?: string;
  /** 本地引擎的底模文件名（comfyui checkpoint / sd_webui 模型名）。 */
  model?: string;
  /** 本地引擎的 LoRA 文件名（角色一致性）。 */
  lora?: string;
  /** 多候选择优：>1 时生成 N 张并按 QA/剪影/居中评分选优。 */
  candidates?: number;
  /** 生成后立绘规范化；缺省 = 后端默认开启。 */
  normalizeCanvas?: boolean;
}

export type PipelineStatus =
  | 'queued'
  | 'generating'
  | 'qa'
  | 'optimizing'
  | 'segmenting'
  | 'layering'
  | 'rigging'
  | 'done'
  | 'error';

export interface GenerationStep {
  id: PipelineStatus;
  label: string;
  status: 'pending' | 'active' | 'done' | 'error';
  progress: number; // 0-100
  message?: string;
  startedAt?: string;
  finishedAt?: string;
}

export type GenerationTaskStatus =
  | 'queued'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'interrupted';

/** GET /api/generate/tasks/:id 的原始任务快照（字段保持后端 snake_case）。 */
export interface GenerationTaskRecord {
  id: string;
  status: GenerationTaskStatus;
  stage: string;
  progress: number;
  message: string;
  error_safe: string;
  created_at: string;
  updated_at: string;
  request?: Record<string, unknown> | null;
  /** 成功结果可能省略 steps；恢复时仍按现有 GenerationResult 映射处理。 */
  result?: Record<string, unknown> | null;
}

export interface GenerationResult {
  id: string;
  requestId: string;
  imageUrl: string;
  segmentedLayers: LayerInfo[];
  maskUrl?: string;
  qaResult?: QAResult;
  model3Url?: string;
  metadata: Record<string, string | number | boolean>;
  createdAt: string;
  /** 工作台需要的产物路径（后端原始响应字段）。 */
  imagePath?: string;
  layersDir?: string;
  psdPath?: string;
  psdUrl?: string;
  model3Json?: string;
  outputDir?: string;
  characterId?: string;
  width?: number;
  height?: number;
  /** 提示词链路：用户原文 → 合并一致性 → 上游真正收到的那一份。 */
  promptUser?: string;
  effectivePrompt?: string;
  promptSent?: string;
  promptLang?: string;
  promptMismatch?: boolean;
  /** 后端如实声明「这张图是本地占位图，不是 AI 生成的」。 */
  fallback?: boolean;
  /** 为什么退到占位图（免密上游配额耗尽 / 没配图像服务）。 */
  fallbackReason?: string;
  /** 立绘是真的 AI 出图，但后续分层/绑定/PSD 阶段失败。 */
  incomplete?: boolean;
  /** 后续哪一步失败、失败原因。 */
  incompleteReason?: string;
  /** 上游把请求尺寸降了（免密通道像素上限）；图是真的，只是细节更少。 */
  sizeDowngraded?: boolean;
}

// ---------- Layers ----------

export interface LayerInfo {
  id: string;
  name: string;
  index: number;
  visible: boolean;
  opacity: number;
  blendMode: BlendMode;
  offsetX: number;
  offsetY: number;
  width: number;
  height: number;
  thumbnailUrl?: string;
  imageUrl?: string;
  sourceSHA256?: string;
  bounds: LayerBounds;
  groupId?: string;
  groupPath?: string;
  isGroup: boolean;
  children?: LayerInfo[];
}

export interface LayerBounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

export type BlendMode =
  | 'normal'
  | 'multiply'
  | 'screen'
  | 'overlay'
  | 'darken'
  | 'lighten'
  | 'color-dodge'
  | 'color-burn'
  | 'soft-light'
  | 'hard-light';

export interface LayerMask {
  layerId: string;
  maskUrl: string;
  width: number;
  height: number;
}

// ---------- Live2D ----------

export interface Live2DModel {
  id: string;
  name: string;
  version: string;
  model3: Model3Json;
  textures: string[];
  physics?: PhysicsConfig;
  expressions: Expression[];
  motions: MotionGroup[];
  hitAreas: HitArea[];
  parameters: ParameterDef[];
  createdAt: string;
}

export interface Model3Json {
  Version: number;
  FileReferences: {
    Moc: string;
    Textures: string[];
    Physics?: string;
    Expressions?: Array<{ Name: string; File: string }>;
    Motions?: Record<string, Array<{ File: string; FadeInTime?: number; FadeOutTime?: number }>>;
    /** 编译后绑定表（自研渲染器的形变数据源）。 */
    Bindings?: string;
  };
  Groups?: Array<{
    Target: string;
    Name: string;
    Ids: string[];
  }>;
  HitAreas?: Array<{ Id: string; Name: string }>;
  Layout?: Record<string, number>;
  /** ``Value`` 是 Cubism 语义里的静止姿态（导出端写的就是它）。 */
  Parameters?: Array<{ Id: string; Min?: number; Max?: number; Value?: number; Default?: number }>;
  Deformers?: Array<Record<string, unknown>>;
  PreviewLayers?: Array<{
    Name: string;
    Texture: string;
    Group: string;
    Width: number;
    Height: number;
    Z: number;
  }>;
}

export interface PhysicsConfig {
  Version: number;
  Meta: {
    PhysicsSettingCount: number;
    TotalInputCount: number;
    TotalOutputCount: number;
    VertexCount: number;
    Gravity: { X: number; Y: number };
    Wind: { X: number; Y: number };
  };
  Settings: PhysicsSetting[];
}

export interface PhysicsSetting {
  Id: string;
  Input: Array<{ Source: { Target: string; Id: string }; Weight: number; Type: 'X' | 'Y' | 'Angle' }>;
  Output: Array<{ Destination: { Target: string; Id: string }; Index: number; Weight: number; Type: 'X' | 'Y' | 'Angle' }>;
  Vertices: Array<{ Position: { X: number; Y: number }; Mobility: number; Delay: number; Acceleration: number; Radius: number }>;
  Normalization?: { Position?: { Minimum: number; Maximum: number; Default: number }; Angle?: { Minimum: number; Maximum: number; Default: number } };
}

export interface Expression {
  name: string;
  file?: string;
  thumbnailUrl?: string;
  parameters?: Record<string, number>;
}

export interface MotionGroup {
  name: string;
  motions: Motion[];
}

export interface Motion {
  file: string;
  fadeInTime?: number;
  fadeOutTime?: number;
}

export interface HitArea {
  id: string;
  name: string;
}

export interface ParameterDef {
  id: string;
  name: string;
  min: number;
  max: number;
  default: number;
  value?: number;
  group?: string;
}

// ---------- Tracking ----------

export interface TrackingParams {
  ParamAngleX?: number;
  ParamAngleY?: number;
  ParamAngleZ?: number;
  ParamEyeLOpen?: number;
  ParamEyeROpen?: number;
  ParamEyeBallX?: number;
  ParamEyeBallY?: number;
  ParamMouthForm?: number;
  ParamMouthOpenY?: number;
  ParamBrowLY?: number;
  ParamBrowRY?: number;
  ParamBrowLX?: number;
  ParamBrowRX?: number;
  ParamBrowLAngle?: number;
  ParamBrowRAngle?: number;
  ParamCheek?: number;
  ParamBodyAngleX?: number;
  ParamBodyAngleY?: number;
  ParamBodyAngleZ?: number;
  ParamBreath?: number;
  ParamArmLA?: number;
  ParamArmRA?: number;
  [key: string]: number | undefined;
}

export type ParamMap = Record<string, number>;

// ---------- Chat ----------

export type ChatRole = 'user' | 'assistant' | 'system';

export type Emotion =
  | 'neutral'
  | 'happy'
  | 'sad'
  | 'angry'
  | 'surprised'
  | 'shy'
  | 'thinking'
  | 'excited';

export interface ChatMessage {
  id: string;
  role: ChatRole;
  content: string;
  emotion?: Emotion;
  timestamp: string;
  characterId?: string;
}

export interface ChatResponse {
  messageId: string;
  content: string;
  emotion?: Emotion;
  tokensUsed?: number;
  latencyMs?: number;
}

// ---------- WebSocket ----------

export type WSMessageType =
  | 'progress'
  | 'tracking'
  | 'chat'
  | 'error'
  | 'connected'
  | 'pong'
  | 'generation_start'
  | 'generation_step'
  | 'generation_complete';

export interface WSMessage {
  type: WSMessageType;
  requestId?: string;
  data?: unknown;
  error?: string;
  timestamp?: string;
}

export interface WSProgressPayload {
  step: GenerationStep;
  requestId: string;
}

export interface WSTrackingPayload {
  params: TrackingParams;
  source: 'webcam' | 'mic' | 'auto' | 'manual';
  fps?: number;
}

export interface WSChatPayload {
  messageId: string;
  chunk: string;
  done: boolean;
  emotion?: Emotion;
}

// ---------- QA ----------

export type QASeverity = 'error' | 'warning' | 'info';

export interface QAIssue {
  id: string;
  layer?: string;
  title: string;
  description: string;
  severity: QASeverity;
  category: string;
  suggestion?: string;
}

export interface QAResult {
  score: number;
  issues: QAIssue[];
  warnings: QAIssue[];
  suggestions: string[];
  layerStats: LayerStats;
  summary: QASummary;
}

export interface LayerStats {
  total: number;
  visible: number;
  hidden: number;
  groups: number;
  empty: number;
  semiTransparent: number;
  nonNormalBlend: number;
  offscreen: number;
  duplicateNames: number;
}

export interface QASummary {
  totalLayers: number;
  visibleLayers: number;
  hiddenLayers: number;
  groups: number;
  hasMissingCritical: boolean;
  hasNamingIssues: boolean;
  hasStructuralIssues: boolean;
}

// ---------- Export ----------

export type ExportFormat =
  | 'psd'
  | 'png-sequence'
  | 'live2d-package'
  | 'desktop-pet'
  | 'character-card'
  | 'texture-atlas';

export interface ExportOptions {
  characterId: string;
  formats: ExportFormat[];
  includePhysics: boolean;
  includeExpressions: boolean;
  includeMotions: boolean;
  compressionLevel: number;
}

export interface ExportJob {
  id: string;
  characterId: string;
  characterName: string;
  formats: ExportFormat[];
  status: 'pending' | 'processing' | 'done' | 'error';
  progress: number;
  downloads?: ExportDownload[];
  error?: string;
  createdAt: string;
  completedAt?: string;
}

export interface ExportDownload {
  format: ExportFormat;
  filename: string;
  size: number;
  url: string;
  /**
   * M11：存在该字段时表示「真正的 zip 包」——点击后需调后端 download=true
   * 拉二进制（modelDir 指向已构建目录，Go 端直接打包不重跑），而不是把
   * model3.json 改名成 .zip 下载（旧实现下到的是损坏的假 zip）。
   */
  modelDir?: string;
  /** 与该条目配对的角色 ID，请求 zip 时使用。 */
  characterId?: string;
  /** zip 拉取前体积未知，UI 应显示占位而非 0 B。 */
  sizePending?: boolean;
}

// ---------- System ----------

/** `GET /api/gpu` 的返回体（判定真源在后端 core/gpu_probe.py，前端只展示）。 */
export interface GpuProbeReport {
  available: boolean;
  adapters: Array<{
    name: string;
    vendor?: string;
    driver_version?: string | null;
    /** WMI 口径，上限 4 GiB；驱动不上报时为 null（未知，不是 0）。 */
    vram_bytes?: number | null;
  }>;
  runtime?: {
    onnxruntime_available?: boolean;
    onnxruntime_providers?: string[];
    torch_available?: boolean;
    torch_cuda_available?: boolean;
    torch_device_name?: string | null;
  };
  recommendation?: { device?: 'cuda' | 'dml' | 'cpu' | string };
}

export interface SystemStatus {
  apiConnected: boolean;
  latencyMs: number;
  /** 未探测时缺省（undefined），不要用 false 冒充「没有 GPU」。 */
  gpuAvailable?: boolean;
  gpuName?: string;
  vramUsed?: number;
  vramTotal?: number;
  modelsLoaded: string[];
  providers: ProviderStatus[];
  version: string;
}

export interface ProviderStatus {
  id: ProviderId;
  name: string;
  available: boolean;
  latencyMs?: number;
}

package models

import "time"

// 通用响应结构
type Response struct {
	Success bool        `json:"success"`
	Message string      `json:"message,omitempty"`
	Data    interface{} `json:"data,omitempty"`
	Error   string      `json:"error,omitempty"`
}

// 图片生成请求
type GenerateImageRequest struct {
	Prompt      string `json:"prompt" binding:"required"`
	Width       int    `json:"width"`
	Height      int    `json:"height"`
	Seed        int    `json:"seed"`
	ModelID     string `json:"model_id,omitempty"`
	NoLive2DOpt bool   `json:"no_live2d_opt,omitempty"`
	Quality     string `json:"quality,omitempty"`
	Steps       int    `json:"steps,omitempty"`
}

// 图片生成响应
type GenerateImageResponse struct {
	ImagePath string            `json:"image_path"`
	ImageURL  string            `json:"image_url"`
	Seed      int               `json:"seed"`
	Width     int               `json:"width"`
	Height    int               `json:"height"`
	Source    string            `json:"source"`
	Features  map[string]string `json:"features,omitempty"`
	CreatedAt time.Time         `json:"created_at"`
	// v0.10.1: 完整工作流产物
	LayersDir   string `json:"layers_dir,omitempty"`
	PSDPath     string `json:"psd_path,omitempty"`
	Model3JSON  string `json:"model3_json,omitempty"`
	OutputDir   string `json:"output_dir,omitempty"`
	CharacterID string `json:"character_id,omitempty"`
	Success     bool   `json:"success"`
	Error       string `json:"error,omitempty"`
	// 各步骤产物路径
	Steps map[string]interface{} `json:"steps,omitempty"`
	// 提示词链路：用户原文 → 合并角色一致性 → 真正发给上游（含风格标签）。
	// 前端用它展示「实际发送了什么」，中文提示词出问题时不必靠猜。
	PromptUser      string `json:"prompt_user,omitempty"`
	EffectivePrompt string `json:"effective_prompt,omitempty"`
	PromptSent      string `json:"prompt_sent,omitempty"`
	PromptLang      string `json:"prompt_lang,omitempty"`
	PromptMismatch  bool   `json:"prompt_mismatch,omitempty"`
	// Fallback：这张图不是模型画出来的，是本地兜底生成的几何占位图。
	// 为什么不能靠 source 判断：source 一直是 "local_generator_v3"，但前端
	// 从来没读它 —— 实测（2026-10-30 安装包）用户拿到占位图时界面显示的是
	// 一次正常成功，连「非 AI 生成」四个字都没出现。
	// FallbackReason 是被兜底吞掉的那条真实错误（例如免密上游 402 配额耗尽）：
	// GenerateWithCharacter 此前只把它写到 stderr，界面上只剩一张假立绘。
	Fallback       bool   `json:"fallback,omitempty"`
	FallbackReason string `json:"fallback_reason,omitempty"`
	// Incomplete：立绘是真的 AI 出图，但后续步骤（分层/绑定/PSD）失败。
	// 与 Fallback 的区别：Fallback 是「图本身是占位图」，Incomplete 是
	// 「图是真的、链路没跑完」。界面必须分别说明，否则用户会把可用的立绘
	// 当成又一次假成功，或者把真图当成占位图丢掉。
	Incomplete       bool   `json:"incomplete,omitempty"`
	IncompleteReason string `json:"incomplete_reason,omitempty"`
	// SizeDowngraded：上游把请求尺寸降了（免密通道约 0.6MP 上限）。
	// 与 Fallback 无关：图是真的，只是细节量少于请求值。
	SizeDowngraded bool `json:"size_downgraded,omitempty"`
}

// PSD分层请求
type PSDLayerRequest struct {
	ImagePath     string      `json:"image_path,omitempty"`
	OutputDir     string      `json:"output_dir,omitempty"`
	UseAI         bool        `json:"use_ai"`
	UseSeeThrough bool        `json:"use_see_through"`
	LayersDir     string      `json:"layers_dir,omitempty"`
	Layers        []LayerEdit `json:"layers,omitempty"`
	CanvasWidth   int         `json:"canvas_width,omitempty"`
	CanvasHeight  int         `json:"canvas_height,omitempty"`
}

// LayerEdit 的数组顺序为后到前，opacity 为 0..1。
type LayerEdit struct {
	Name    string  `json:"name"`
	Visible bool    `json:"visible"`
	Opacity float64 `json:"opacity"`
}

// PSD分层响应
type PSDLayerResponse struct {
	PlanDir    string    `json:"plan_dir"`
	PSDPath    string    `json:"psd_path"`
	LayerCount int       `json:"layer_count"`
	Layers     []string  `json:"layers"`
	CreatedAt  time.Time `json:"created_at"`
}

// 服务状态
type ServiceStatus struct {
	Name        string    `json:"name"`
	Available   bool      `json:"available"`
	Version     string    `json:"version,omitempty"`
	LastChecked time.Time `json:"last_checked"`
}

// 系统状态
type SystemStatus struct {
	Services []ServiceStatus `json:"services"`
	Version  string          `json:"version"`
	Uptime   string          `json:"uptime"`
}

// DiagnosticCheck 环境自检单项（前端自检页绿/黄/红展示）。
type DiagnosticCheck struct {
	Key    string   `json:"key"`
	Label  string   `json:"label"`
	OK     bool     `json:"ok"`
	Detail string   `json:"detail,omitempty"`
	Issues []string `json:"issues,omitempty"`
}

// See-through 工作流请求
type SeeThroughRequest struct {
	ImagePath  string `json:"image_path" binding:"required"`
	ComfyUIDir string `json:"comfyui_dir,omitempty"`
}

// See-through 工作流响应
type SeeThroughResponse struct {
	TaskID    string    `json:"task_id"`
	Status    string    `json:"status"`
	OutputDir string    `json:"output_dir,omitempty"`
	Message   string    `json:"message"`
	CreatedAt time.Time `json:"created_at"`
}

// 任务状态（带进度跟踪）
type TaskStatus struct {
	TaskID    string    `json:"task_id"`
	Status    string    `json:"status"`
	Progress  int       `json:"progress"`
	Stage     string    `json:"stage,omitempty"`
	Message   string    `json:"message,omitempty"`
	Result    string    `json:"result,omitempty"`
	Error     string    `json:"error,omitempty"`
	UpdatedAt time.Time `json:"updated_at"`
}

// ======================================================================
// v0.10.0: 角色一致性系统相关类型
// ======================================================================

// CharacterCard 角色卡片 - 与 Python CharacterCard 对应
type CharacterCard struct {
	CharacterID string        `json:"character_id"`
	Name        string        `json:"name"`
	CreatedAt   string        `json:"created_at"`
	UpdatedAt   string        `json:"updated_at"`
	Face        FaceParams    `json:"face"`
	Hair        HairParams    `json:"hair"`
	Body        BodyParams    `json:"body"`
	Palette     PaletteParams `json:"palette"`
	Outfit      OutfitParams  `json:"outfit"`
	References  RefPaths      `json:"references"`
	Embedding   []float64     `json:"embedding,omitempty"`
	Persona     PersonaInfo   `json:"persona"`
	Style       StyleInfo     `json:"style"`
}

// FaceParams 面部参数
type FaceParams struct {
	Shape           string  `json:"shape"`
	EyeShape        string  `json:"eye_shape"`
	EyeColor        string  `json:"eye_color"`
	EyeSize         float64 `json:"eye_size"`
	EyebrowShape    string  `json:"eyebrow_shape"`
	NoseType        string  `json:"nose_type"`
	MouthType       string  `json:"mouth_type"`
	FaceWidthRatio  float64 `json:"face_width_ratio"`
	FaceHeightRatio float64 `json:"face_height_ratio"`
}

// HairParams 头发参数
type HairParams struct {
	Color           string  `json:"color"`
	Style           string  `json:"style"`
	Length          float64 `json:"length"`
	BangsStyle      string  `json:"bangs_style"`
	HighlightsColor string  `json:"highlights_color"`
}

// BodyParams 身体参数
type BodyParams struct {
	Type        string  `json:"type"`
	HeightRatio float64 `json:"height_ratio"`
	Proportions string  `json:"proportions"`
}

// PaletteParams 配色方案
type PaletteParams struct {
	PrimaryColors []string `json:"primary_colors"`
	SkinTone      string   `json:"skin_tone"`
	AccentColor   string   `json:"accent_color"`
}

// OutfitParams 服装
type OutfitParams struct {
	Current  map[string]interface{}   `json:"current"`
	Wardrobe []map[string]interface{} `json:"wardrobe"`
}

// RefPaths 参考图路径
type RefPaths struct {
	Front string `json:"front,omitempty"`
	Side  string `json:"side,omitempty"`
	Back  string `json:"back,omitempty"`
}

// PersonaInfo 角色人设
type PersonaInfo struct {
	Personality string `json:"personality"`
	VoiceStyle  string `json:"voice_style"`
	Backstory   string `json:"backstory"`
}

// StyleInfo 风格约束
type StyleInfo struct {
	Constraints    string `json:"constraints"`
	NegativePrompt string `json:"negative_prompt"`
}

// CharacterRequest 创建/更新角色请求
type CharacterRequest struct {
	Name     string        `json:"name" binding:"required"`
	Face     FaceParams    `json:"face,omitempty"`
	Hair     HairParams    `json:"hair,omitempty"`
	Body     BodyParams    `json:"body,omitempty"`
	Palette  PaletteParams `json:"palette,omitempty"`
	Outfit   OutfitParams  `json:"outfit,omitempty"`
	Persona  PersonaInfo   `json:"persona,omitempty"`
	Style    StyleInfo     `json:"style,omitempty"`
	RefImage string        `json:"ref_image,omitempty"`
}

// CharacterListResponse 角色列表项
type CharacterListResponse struct {
	CharacterID  string `json:"character_id"`
	Name         string `json:"name"`
	CreatedAt    string `json:"created_at"`
	UpdatedAt    string `json:"updated_at"`
	HasEmbedding bool   `json:"has_embedding"`
	HairColor    string `json:"hair_color,omitempty"`
	EyeColor     string `json:"eye_color,omitempty"`
}

// GenerateRequest 增强版生成请求（含角色一致性）
type GenerateRequest struct {
	Prompt string `json:"prompt" binding:"required"`
	// ClientTaskID 是客户端生成的幂等任务 ID；留空时由服务端生成。
	ClientTaskID   string `json:"client_task_id,omitempty"`
	Width          int    `json:"width,omitempty"`
	Height         int    `json:"height,omitempty"`
	Seed           int    `json:"seed,omitempty"`
	ModelID        string `json:"model_id,omitempty"`
	CharacterID    string `json:"character_id,omitempty"`
	UseSemantic    bool   `json:"use_semantic,omitempty"`
	ExportLive2D   bool   `json:"export_live2d,omitempty"`
	UseTracking    bool   `json:"use_tracking,omitempty"`
	NegativePrompt string `json:"negative_prompt,omitempty"`
	DeployDesktop  bool   `json:"deploy_desktop,omitempty"`
	// 生图引擎选择。空 = 由 Python 侧按优先级自动选择（保持旧行为）。
	// 多引擎并存后必须能指名，否则用户无法指定"用本地免费底模"。
	Provider string `json:"provider,omitempty"`
	// 本地引擎的模型文件名（comfyui 的 checkpoint / sd_webui 的模型名）。
	Model string `json:"model,omitempty"`
	// 本地引擎的 LoRA 文件名（角色一致性）。留空 = 不注入。
	Lora string `json:"lora,omitempty"`
	// 多候选择优：生成 N 张后按 QA/剪影/居中评分选优；1 或空 = 关闭（默认）。
	Candidates int `json:"candidates,omitempty"`
	// 生成后是否把图规范成目标画幅的立绘画布。nil = 默认开启。
	NormalizeCanvas *bool `json:"normalize_canvas,omitempty"`
	// 4K 画布：规范化阶段把立绘等比放大到该高度（0/空 = 保持生成尺寸）。
	// 分层、PSD、moc3 的精细度取决于画布尺寸，导出高质量模型时传 4096。
	CanvasHeight int `json:"canvas_height,omitempty"`
}

// ChatRequest LLM聊天请求
type ChatRequest struct {
	CharacterID  string        `json:"character_id,omitempty"`
	Message      string        `json:"message" binding:"required"`
	History      []ChatMessage `json:"history,omitempty"`
	Stream       bool          `json:"stream,omitempty"`
	SystemPrompt string        `json:"system_prompt,omitempty"`
}

// ChatMessage 单条聊天消息
type ChatMessage struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}

// ChatResponse LLM聊天响应
type ChatResponse struct {
	Reply    string `json:"reply"`
	Emotion  string `json:"emotion,omitempty"`
	Action   string `json:"action,omitempty"`
	Finished bool   `json:"finished"`
}

// ChatStreamChunk SSE流式响应块
type ChatStreamChunk struct {
	Type     string `json:"type"` // "token", "emotion", "action", "done", "error"
	Content  string `json:"content,omitempty"`
	Emotion  string `json:"emotion,omitempty"`
	Action   string `json:"action,omitempty"`
	Finished bool   `json:"finished,omitempty"`
	Error    string `json:"error,omitempty"`
	// Fallback 为 true 表示这不是模型真实输出，而是上游不可达时的离线兜底文案。
	// 前端必须据此展示「离线兜底」，不能把它当成正常回复。
	Fallback bool `json:"fallback,omitempty"`
}

// TrackingRequest 人脸追踪WebSocket请求
type TrackingRequest struct {
	Type      string             `json:"type"` // "face", "blendshape", "audio"
	Timestamp int64              `json:"timestamp"`
	Data      map[string]float64 `json:"data,omitempty"`
}

// WSMessage WebSocket通用消息
type WSMessage struct {
	Type     string      `json:"type"` // "progress", "tracking", "chat", "error", "ping"
	TaskID   string      `json:"task_id,omitempty"`
	Stage    string      `json:"stage,omitempty"`
	Progress int         `json:"progress,omitempty"`
	Message  string      `json:"message,omitempty"`
	Data     interface{} `json:"data,omitempty"`
	Error    string      `json:"error,omitempty"`
	Time     int64       `json:"time,omitempty"`
}

// ExportModelRequest 导出Live2D模型请求
type ExportModelRequest struct {
	Motion       string `json:"motion,omitempty"`
	ProjectID    string `json:"project_id,omitempty"`
	ClientTaskID string `json:"client_task_id,omitempty"`
	CharacterID  string `json:"character_id,omitempty"`
	LayersDir    string `json:"layers_dir,omitempty"`
	OutputDir    string `json:"output_dir,omitempty"`
	ModelDir     string `json:"model_dir,omitempty"` // 已存在的模型目录（预览页直接打包下载）
	Download     bool   `json:"download,omitempty"`  // true 时直接返回 zip 二进制流
	Format       string `json:"format,omitempty"`    // 预留字段：当前只有 Live2D 包一种真实格式，本字段不被读取
	// 作品与模型命名：同一作品可导出多个模型，各自落在
	// output/live2d_exports/<work_id>/<model_name>/ 下，互不覆盖。
	WorkID    string `json:"work_id,omitempty"`
	ModelName string `json:"model_name,omitempty"`
}

// WorkMetaRequest 作品改名 / 分类（PATCH /api/generations）。
// 指针字段为 nil 表示"本次不修改"，空串是合法值（清空分类）。
type WorkMetaRequest struct {
	ID       string  `json:"id"`
	Name     *string `json:"name,omitempty"`
	Category *string `json:"category,omitempty"`
}

// CreateWorkRequest 登记一份"已有图片"的作品（不经过生成阶段）。
type CreateWorkRequest struct {
	ImagePath string `json:"image_path"`
	Name      string `json:"name,omitempty"`
	Category  string `json:"category,omitempty"`
}

// WorkIDRequest 只带作品 id 的请求体（移入回收站 / 恢复）。
type WorkIDRequest struct {
	ID string `json:"id"`
}

// 导出响应没有固定结构体：Handler 直接把 Python 构建结果（含摊平后的
// runtime_ready / blocker）放进 models.Response.Data。

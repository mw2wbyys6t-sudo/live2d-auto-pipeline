package config

import (
	"encoding/json"
	"log"
	"os"
	"path/filepath"
	"runtime"
	"time"
)

// defaultPythonPath 返回当前平台最常见的 Python 解释器名。
// Windows 没有 python3 别名（只有 python / py），Unix 反之。
func defaultPythonPath() string {
	if runtime.GOOS == "windows" {
		return "python"
	}
	return "python3"
}

type Config struct {
	Server  ServerConfig  `json:"server"`
	SDWebUI SDWebUIConfig `json:"sd_webui"`
	Python  PythonConfig  `json:"python"`
	Output  OutputConfig  `json:"output"`
	// DataDir 是**用户可写**的数据根（%APPDATA%\PygmalionStudio 一类）。
	// 空 = 开发环境，日志沿用项目根（老行为）。桌面版由 applyDesktopLayout 填入。
	// 存在的理由：日志与密钥此前跟着 ScriptsDir 走，也就是**安装目录** ——
	// 装在 Program Files 下写不进去，卸载还会把诊断证据与保险库一起删掉。
	DataDir       string              `json:"data_dir"`
	ComfyUI       ComfyUIConfig       `json:"comfyui"`
	Cache         CacheConfig         `json:"cache"`
	LLM           LLMConfig           `json:"llm"`
	TTS           TTSConfig           `json:"tts"`
	Character     CharacterConfig     `json:"character"`
	WebSocket     WebSocketConfig     `json:"websocket"`
	Redis         RedisConfig         `json:"redis"`
	MediaPipe     MediaPipeConfig     `json:"mediapipe"`
	NativeTracker NativeTrackerConfig `json:"native_tracker"`
}

// OptionalDataRoot is shared by the installer and Python workers so optional
// dependencies remain discoverable in development and desktop layouts.
func (c *Config) OptionalDataRoot() string {
	root := c.DataDir
	if root == "" {
		root = os.Getenv("LIVE2D_DATA_DIR")
	}
	if root == "" {
		root = filepath.Join(c.Output.BaseDir, ".runtime-data")
	}
	path, err := filepath.Abs(root)
	if err != nil {
		return root
	}
	return path
}

type ServerConfig struct {
	Host               string        `json:"host"`
	Port               int           `json:"port"`
	MaxRequestBodySize int64         `json:"max_request_body_size"`
	MaxHeaderBytes     int           `json:"max_header_bytes"`
	ReadTimeout        time.Duration `json:"read_timeout"`
	WriteTimeout       time.Duration `json:"write_timeout"`
	ReadHeaderTimeout  time.Duration `json:"read_header_timeout"`
	IdleTimeout        time.Duration `json:"idle_timeout"`
	AllowedOrigins     []string      `json:"allowed_origins"`
}

// SDWebUIConfig 本地 SD WebUI 图像生成设置。
//
// 注意：本字段目前仅作配置预留，Go 后端尚未接入 SD WebUI 调用链。
// 图像生成实际由 Python 侧（core/workflow.py + llm_bridge）执行。
type SDWebUIConfig struct {
	BaseURL string `json:"base_url"`
	Timeout int    `json:"timeout"`
	Enabled bool   `json:"enabled"`
}

type PythonConfig struct {
	PythonPath string `json:"python_path"`
	ScriptsDir string `json:"scripts_dir"`
	TimeoutSec int    `json:"timeout_sec"`
	// ExportTimeoutSec 是完整 Live2D 导出（网格 + 图集烘焙 + moc3 编译 + 官方内核
	// 验收）的预算。实测依据 tools/measure_export_duration.py：26 层 x 1024px
	// （27 百万像素）中位 6.6s，12 层 x 2048px（50 百万像素）6.5s。
	ExportTimeoutSec int `json:"export_timeout_sec"`
	// HfCache 指向打包后的 HuggingFace 权重缓存目录（便携版用）。
	// 非空时，python_bridge 在启动 Python 子进程时注入 HF_HOME 与
	// HUGGINGFACE_HUB_CACHE 指向该目录，让 transformers / huggingface_hub
	// 从打包位置读权重，而不是用户目录下的默认缓存。
	// 选此方案（在 Go exec 时注入）而非写注册表或改 Python 启动脚本，
	// 是因为它只影响本程序的子进程，不污染用户全局环境，卸载无需还原。
	HfCache string `json:"hf_cache"`
	// ModelsDir 指向打包在安装包内的本地模型权重目录（桌面版用）。
	// 非空时，python_bridge 启动 Python 子进程时注入 LIVE2D_MODELS_DIR，
	// 让 core/segment_engine/isnet_onnx.py 能找到内置的 ISNet 前景权重，
	// 避免 rembg 静默联网下载失败 → 分层降级成颜色启发式。
	ModelsDir string `json:"models_dir"`
}

type OutputConfig struct {
	BaseDir     string `json:"base_dir"`
	MaxFileSize int64  `json:"max_file_size"`
}

type ComfyUIConfig struct {
	BaseDir string `json:"base_dir"`
	Enabled bool   `json:"enabled"`
}

type CacheConfig struct {
	Enabled    int `json:"enabled"`
	MaxEntries int `json:"max_entries"`
	MaxSizeMB  int `json:"max_size_mb"`
	TTLSeconds int `json:"ttl_seconds"`
}

// LLMConfig LLM提供商设置
type LLMConfig struct {
	Provider    string  `json:"provider"` // openai, anthropic, ollama, etc.
	APIKey      string  `json:"api_key"`
	BaseURL     string  `json:"base_url"`
	Model       string  `json:"model"`
	MaxTokens   int     `json:"max_tokens"`
	Temperature float64 `json:"temperature"`
}

// TTSConfig 语音合成设置。
//
// 注意：Go 后端本身不执行语音合成。TTS 由浏览器端（window.speechSynthesis）
// 和 Python 侧（llm_bridge/tts/）各自实现。本字段供未来 Go 端 TTS 代理预留。
type TTSConfig struct {
	Provider string `json:"provider"` // edge-tts, azure, etc.
	Voice    string `json:"voice"`
	Rate     string `json:"rate"`
	Enabled  bool   `json:"enabled"`
}

// CharacterConfig 角色存储设置
type CharacterConfig struct {
	StorageDir      string `json:"storage_dir"`
	MaxEmbeddingDim int    `json:"max_embedding_dim"`
}

// WebSocketConfig WebSocket设置
type WebSocketConfig struct {
	Enabled        bool `json:"enabled"`
	MaxConnections int  `json:"max_connections"`
	PingInterval   int  `json:"ping_interval_sec"`
	WriteWait      int  `json:"write_wait_sec"`
	PongWait       int  `json:"pong_wait_sec"`
}

// RedisConfig Redis设置（可选，用于任务队列）。
//
// 注意：Go 后端当前使用内存存储请求计数（见 main.go），Redis 未接入。
// 本字段供未来分布式部署预留，当前默认 Enabled=false。
type RedisConfig struct {
	URL      string `json:"url"`
	Enabled  bool   `json:"enabled"`
	DB       int    `json:"db"`
	Password string `json:"password"`
}

// MediaPipeConfig MediaPipe人脸追踪设置。
//
// 注意：Go 后端不执行面捕（/api/tracking/* 返回 501）。
// 面捕由浏览器端（web/lib/face-tracker.ts，MediaPipe WASM）和 Python 侧
// （drivers/face_tracker/）各自实现。本字段供未来 Go 端面捕代理预留。
type MediaPipeConfig struct {
	Enabled                bool    `json:"enabled"`
	ModelComplexity        int     `json:"model_complexity"`
	MinDetectionConfidence float64 `json:"min_detection_confidence"`
	MinTrackingConfidence  float64 `json:"min_tracking_confidence"`
}

// NativeTrackerConfig 原生面捕（Rust face_tracker 子进程）配置。
type NativeTrackerConfig struct {
	Enabled    bool    `json:"enabled"`
	BinaryPath string  `json:"binary_path"` // 空则自动搜索
	CameraID   int     `json:"camera_id"`
	Width      int     `json:"width"`
	Height     int     `json:"height"`
	FPS        int     `json:"fps"`
	Smoothing  float64 `json:"smoothing"`
	Deadzone   float64 `json:"deadzone"`
}

func DefaultConfig() *Config {
	// Resolve project root. When this file lives at api/config/config.go the
	// `..` `..` trick works, but if the server is launched from a different
	// cwd (e.g. /workspace itself) `filepath.Abs` collapses to "/" and
	// every script resolution breaks. Fall back to the actual cwd, then
	// verify the expected layout markers exist.
	baseDir := ""
	if abs, err := filepath.Abs(filepath.Join("..", "..")); err == nil {
		baseDir = abs
	}
	if baseDir == "" || baseDir == "/" {
		if wd, err := os.Getwd(); err == nil {
			baseDir = wd
		}
	}
	// If the cwd is not the project root (e.g. someone launched the binary
	// from inside /tmp), try to find the project root by looking for the
	// core/ and live2d_builder/ markers.
	if baseDir != "" {
		if _, err := os.Stat(filepath.Join(baseDir, "core", "workflow.py")); err != nil {
			// 桌面版：exe 可能被双击于任意目录（cwd = exe 所在目录）。
			// 优先从 exe 自身位置向上找项目根（推荐把 exe 放在项目根目录，
			// 或项目根的 dist/ 子目录），再退回容器约定路径。
			candidates := []string{}
			// 开发形态：``go run .`` / ``./live2d-api`` 都从 api/ 启动，
			// ``filepath.Join("..","..")`` 会指到仓库的上一级；``go run`` 的
			// exe 又在临时构建目录里，退回到 exe 候选同样找不到。实测后果是
			// output 解析成 <仓库父目录>/output（/output/* 全 404）、scripts_dir
			// 指错（Python 子进程报 No module named 'core'）。先从 cwd 向上找。
			if wd, err := os.Getwd(); err == nil {
				dir := wd
				for i := 0; i < 4; i++ {
					candidates = append(candidates, dir)
					parent := filepath.Dir(dir)
					if parent == dir {
						break
					}
					dir = parent
				}
			}
			if exe, err := os.Executable(); err == nil {
				exeDir := filepath.Dir(exe)
				candidates = append(candidates, exeDir, filepath.Dir(exeDir), filepath.Dir(filepath.Dir(exeDir)))
				// v0.10.3: 桌面便携版常见布局 —— exe 同级 runtime/ 子目录
				// 打包了完整 Python 工程，单独追加这个候选避免遗漏。
				candidates = append(candidates, filepath.Join(exeDir, "runtime"))
				// 桌面安装包布局：<exe 同级>/app/core/workflow.py
				// （ApplyDesktopLayout 之后会把它写进 scripts_dir）。
				// 漏了这条会让安装包每次启动都打一句「未在任何候选目录找到
				// Python 工程」，而 /api/diagnostics 的 scripts_dir 又报 OK ——
				// 实测（已安装的 v0.10.10）这条自相矛盾的告警让用户以为装坏了。
				candidates = append(candidates, filepath.Join(exeDir, "app"))
			}
			candidates = append(candidates, "/workspace", "/app", "/repo", "/project")
			found := false
			for _, candidate := range candidates {
				if _, err := os.Stat(filepath.Join(candidate, "core", "workflow.py")); err == nil {
					baseDir = candidate
					found = true
					break
				}
			}
			// v0.10.3: 全部候选都找不到时如实记录，不静默继续 ——
			// 后续 Python 调用必然失败，让运维一眼看出根因。
			if !found {
				log.Printf("[config] 警告：未在任何候选目录找到 Python 工程（core/workflow.py）。" +
					"请把可执行文件放在项目根目录，或用 -config 指定 scripts_dir。")
			}
		}
	}
	if baseDir == "" {
		baseDir = "/workspace"
	}
	scriptsDir := baseDir

	return &Config{
		Server: ServerConfig{
			// 安全默认：桌面形态只监听本机回环，同局域网设备无法无鉴权访问
			//（花 API 额度生图、读取 output 产物、驱动摄像头流程等）。
			// 确需局域网访问时，用 LIVE2D_API_HOST/GO_API_HOST 环境变量或
			// -host 命令行参数显式绑定 0.0.0.0；容器入口已显式覆盖。
			Host:               "127.0.0.1",
			Port:               8080,
			MaxRequestBodySize: 10 * 1024 * 1024,
			MaxHeaderBytes:     1 * 1024 * 1024,
			ReadTimeout:        30 * time.Second,
			// 生成接口是同步的（handler 里直接 await Python 工作流），所以这个值
			// 必须大于最长的一次生成耗时。实测旧学习式分层后端（文本提示 + 掩码）
			// 单张 1024×1536 需要 266~321 秒、4K 需要约 257 秒 —— 原先的 180 秒会在
			// Python 还没写出产物时就把连接掐掉，前端只看到一次网络失败。
			WriteTimeout:      900 * time.Second,
			ReadHeaderTimeout: 5 * time.Second,
			IdleTimeout:       120 * time.Second,
			// CORS 白名单：登记**非回环**来源（自定义域名、反向代理后的前端）。
			// 本机回环来源（localhost / 127.0.0.1 / [::1]）由 originAllowed 按
			// 「任意端口」放行 —— 开发时前端常因 3000 被占用换到 3001/3200，
			// 而 Chrome 对同源 POST 也会带 Origin，只登记固定端口会直接 403。
			// 绝不可默认 "*"：它会与 Allow-Credentials:true 形成任意站点携带凭据的漏洞。
			AllowedOrigins: []string{"http://localhost:3000", "http://127.0.0.1:3000"},
		},
		SDWebUI: SDWebUIConfig{
			BaseURL: "http://127.0.0.1:7860",
			Timeout: 300,
			Enabled: true,
		},
		Python: PythonConfig{
			// 桌面版默认解释器随平台自适应：Windows 无 python3 别名。
			// 可执行文件发现兜底见 validateExecutablePath（services）。
			PythonPath: defaultPythonPath(),
			ScriptsDir: scriptsDir,
			TimeoutSec: 120,
			// 实测最慢 6.6s（50 百万像素），150s 留 20 倍以上余量，
			// 且刻意小于 Server.WriteTimeout（180s），见 GetExportTimeout。
			ExportTimeoutSec: 150,
		},
		Output: OutputConfig{
			BaseDir:     filepath.Join(baseDir, "output"),
			MaxFileSize: 50 * 1024 * 1024,
		},
		ComfyUI: ComfyUIConfig{
			BaseDir: filepath.Join(baseDir, "comfyui"),
			Enabled: false,
		},
		Cache: CacheConfig{
			Enabled:    1,
			MaxEntries: 100,
			MaxSizeMB:  100,
			TTLSeconds: 3600,
		},
		// v0.10.0: LLM配置
		LLM: LLMConfig{
			Provider:    "ollama",
			APIKey:      "",
			BaseURL:     "http://127.0.0.1:11434",
			Model:       "llama3.1",
			MaxTokens:   2048,
			Temperature: 0.7,
		},
		// v0.10.0: TTS配置
		TTS: TTSConfig{
			Provider: "edge-tts",
			Voice:    "zh-CN-XiaoxiaoNeural",
			Rate:     "+0%%",
			Enabled:  true,
		},
		// v0.10.0: 角色存储配置
		Character: CharacterConfig{
			StorageDir:      filepath.Join(baseDir, "assets", "characters"),
			MaxEmbeddingDim: 512,
		},
		// v0.10.0: WebSocket配置
		WebSocket: WebSocketConfig{
			Enabled:        true,
			MaxConnections: 100,
			PingInterval:   30,
			WriteWait:      10,
			PongWait:       60,
		},
		// v0.10.0: Redis配置（可选）
		Redis: RedisConfig{
			URL:     "redis://127.0.0.1:6379/0",
			Enabled: false,
			DB:      0,
		},
		// v0.10.0: MediaPipe配置
		MediaPipe: MediaPipeConfig{
			Enabled:                true,
			ModelComplexity:        1,
			MinDetectionConfidence: 0.5,
			MinTrackingConfidence:  0.5,
		},
		NativeTracker: NativeTrackerConfig{
			// Enabled 是面捕总开关（kill-switch）；默认开启。
			// 真正的可用性判定仍由二进制是否存在决定（FindBinary）。
			Enabled:   true,
			CameraID:  0,
			Width:     640,
			Height:    480,
			FPS:       30,
			Smoothing: 0.5,
			Deadzone:  0.02,
		},
	}
}

func LoadConfig(path string) (*Config, error) {
	cfg := DefaultConfig()

	if path == "" {
		return cfg, nil
	}

	data, err := os.ReadFile(path)
	if err != nil {
		return cfg, nil // File not found is OK, use defaults
	}

	if err := json.Unmarshal(data, cfg); err != nil {
		return cfg, err
	}

	// 兼容便携版的扁平配置格式：build_portable.py 与 desktop.iss 都把
	// python_path / scripts_dir / hf_cache 写在 JSON 顶层（而不是嵌在
	// python.{...} 下）。json.Unmarshal 默认会静默忽略这些顶层键，导致
	// portable 配置完全不生效。这里做一次扁平→嵌套的迁移：扁平键存在
	// 即覆盖嵌套字段——portable 配置本来就是"覆盖默认"语义，二者同时
	// 出现在同一份 JSON 里属于误配，让扁平（显式便携）胜出更安全。
	var flat struct {
		PythonPath string `json:"python_path"`
		ScriptsDir string `json:"scripts_dir"`
		HfCache    string `json:"hf_cache"`
	}
	if err := json.Unmarshal(data, &flat); err == nil {
		if flat.PythonPath != "" {
			cfg.Python.PythonPath = flat.PythonPath
		}
		if flat.ScriptsDir != "" {
			cfg.Python.ScriptsDir = flat.ScriptsDir
		}
		if flat.HfCache != "" {
			cfg.Python.HfCache = flat.HfCache
		}
	}

	return cfg, nil
}

// GetPythonTimeout returns the Python timeout as time.Duration
func (c *Config) GetPythonTimeout() time.Duration {
	secs := c.Python.TimeoutSec
	if secs <= 0 {
		secs = 120
	}
	return time.Duration(secs) * time.Second
}

// GetExportTimeout returns the budget for a full Live2D export.
//
// 它必须小于 Server.WriteTimeout：否则 Python 还在跑，HTTP 连接已经先被
// 掐断，客户端拿到的是无说明的死连接，而不是我们的 504。
func (c *Config) GetExportTimeout() time.Duration {
	secs := c.Python.ExportTimeoutSec
	if secs <= 0 {
		secs = 150
	}
	timeout := time.Duration(secs) * time.Second
	if write := c.Server.WriteTimeout; write > 0 && timeout >= write {
		return write - write/10
	}
	return timeout
}

// LogsDir 返回日志目录，与 core/logger.py 的取值规则**必须一致**：
// 有可写数据根就用它，否则退回项目根（开发环境的老行为）。
// 自检页把它原样显示给用户 —— 之前页面上写死的路径在本机根本不存在，
// 用户按提示去找日志只会一无所获。
func (c *Config) LogsDir() string {
	if c.DataDir != "" {
		return filepath.Join(c.DataDir, "logs")
	}
	root := c.Python.ScriptsDir
	if root == "" {
		root = c.Output.BaseDir
	}
	return filepath.Join(root, "logs")
}

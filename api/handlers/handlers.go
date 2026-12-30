package handlers

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
	"unicode"

	"github.com/gin-gonic/gin"

	"live2d-api/config"
	"live2d-api/models"
	"live2d-api/services"
)

// Version 是后端的语义版本号，集中定义避免散落多处版本字符串不同步。
// v0.10.3：首次集中化管理，更新时只需改这一处。
const Version = "v0.10.18-go"

type Handler struct {
	cfg             *config.Config
	imageGenerator  *services.ImageGenerator
	pythonBridge    *services.PythonBridge
	nativeBridge    *services.NativeBridge
	cache           *services.RequestCache
	charSvc         *services.CharacterService
	chatSvc         *services.ChatService
	wsHub           *services.WSHub
	modelDL         *services.ModelDownloader
	capMgr          *services.CapabilityManager
	settings        *services.SettingsService
	generationTasks *services.GenerationTaskStore
	projectSvc      *services.ProjectService
	production      *services.ProductionQueue
	cubismPreview   *services.CubismPreviewManager
	voiceSvc        *services.VoiceService
	// generateCharacter 是生成器调用的最小注入点；生产环境固定走
	// imageGenerator.GenerateWithCharacter，测试可用确定性结果覆盖失败分支。
	generateCharacter func(models.GenerateRequest) (*models.GenerateImageResponse, error)
	exportModel       func(context.Context, string, string, string) (map[string]interface{}, error)
	startTime         time.Time
}

func (h *Handler) RegisterRigRoutes(api *gin.RouterGroup) {
	RegisterRigEditorRoutes(
		api,
		services.NewRigEditorService(h.cfg.Output.BaseDir),
		h.cfg.Python.PythonPath,
		h.cfg.Python.ScriptsDir,
	)
}

func NewHandler(cfg *config.Config, imageGenerator *services.ImageGenerator, cache *services.RequestCache) *Handler {
	h := &Handler{
		cfg:            cfg,
		imageGenerator: imageGenerator,
		pythonBridge:   services.NewPythonBridge(cfg),
		cache:          cache,
		charSvc:        services.NewCharacterService(cfg),
		chatSvc:        services.NewChatService(cfg),
		wsHub:          services.NewWSHubWithOrigins(cfg.Server.AllowedOrigins, cfg.Server.Port),
		modelDL:        services.NewModelDownloader(cfg.Python.HfCache, cfg.Python.ModelsDir),
		capMgr:         services.NewCapabilityManager(cfg),
		voiceSvc:       services.NewVoiceService(cfg),
		startTime:      time.Now(),
	}
	projectSvc, projectErr := services.NewProjectService(cfg)
	if projectErr != nil {
		log.Printf("[warn] 初始化项目存储失败: %v", projectErr)
	} else {
		h.projectSvc = projectSvc
	}
	h.nativeBridge = services.NewNativeBridge(cfg, h.wsHub)
	// 设置服务复用同一个 PythonBridge：Key 的读写都经保险库，Go 不落明文。
	h.settings = services.NewSettingsService(cfg, h.pythonBridge)

	// 生成任务持久化与崩溃恢复。扫描失败不阻止服务启动，但后续写入若仍失败，
	// GenerateCharacter 会按存储故障返回 500，避免「HTTP 成功却无法恢复/查询」。
	taskStore, err := services.NewGenerationTaskStore(cfg)
	if err != nil {
		log.Printf("[warn] 初始化生成任务存储失败（任务查询将不可用）: %v", err)
	} else {
		h.generationTasks = taskStore
	}
	h.generateCharacter = func(req models.GenerateRequest) (*models.GenerateImageResponse, error) {
		if h.imageGenerator == nil {
			return nil, errors.New("图像生成器未初始化")
		}
		return h.imageGenerator.GenerateWithCharacter(req)
	}

	// 启动缓存清理守护进程
	if cache != nil {
		cache.StartCleanupDaemon(5 * time.Minute)
	}

	// 应用配置的最大连接数（WebSocket.MaxConnections 此前声明但无人读取）
	if cfg.WebSocket.MaxConnections > 0 {
		h.wsHub.SetMaxConns(cfg.WebSocket.MaxConnections)
	}

	// 启动 WebSocket hub
	go h.wsHub.Run()

	return h
}

// HealthCheck 健康检查。
//
// v0.10.3: 不再永远返回 200 —— 启动后跑一次 Python 解释器探针，不可用时
// 返回 503 + 中文说明，避免「前端看到正常、点生成立刻崩」的误导体验。
//
// 探针结果有 30s 缓存（见 services.CheckPythonEnvironment）：该端点会被前端
// 连接指示器与桌面壳秒级轮询，不缓存等于持续 fork Python。需要立即复测时
// 带 `?force=1`（例如用户在设置页刚装完依赖）。
func (h *Handler) HealthCheck(c *gin.Context) {
	if f := c.Query("force"); f == "1" || f == "true" {
		h.pythonBridge.InvalidatePythonEnvironment()
	}
	pyOK, pyIssues := h.pythonBridge.CheckPythonEnvironment()
	if !pyOK {
		c.JSON(http.StatusServiceUnavailable, models.Response{
			Success: false,
			Error:   "Python 环境不可用：" + strings.Join(pyIssues, "；"),
			Data: map[string]interface{}{
				"version":   Version,
				"uptime":    time.Since(h.startTime).String(),
				"python_ok": false,
				"hint":      "请确认 Python 已安装并配置正确，或运行 python install.py 安装依赖",
			},
		})
		return
	}
	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Message: "Live2D API 服务正常运行",
		Data: map[string]interface{}{
			"version":   Version,
			"uptime":    time.Since(h.startTime).String(),
			"python_ok": true,
		},
	})
}

// GetSystemStatus 获取系统状态
func (h *Handler) GetSystemStatus(c *gin.Context) {
	var services []models.ServiceStatus

	// 本地生成器状态
	localAvailable, localMsg := h.imageGenerator.CheckLocalGeneratorStatus()
	services = append(services, models.ServiceStatus{
		Name:        "local_generator",
		Available:   localAvailable,
		Version:     localMsg,
		LastChecked: time.Now(),
	})

	// Python 环境
	pyOK, pyIssues := h.pythonBridge.CheckPythonEnvironment()
	pyStatus := "正常"
	if !pyOK {
		pyStatus = "异常: " + strings.Join(pyIssues, ", ")
	}
	services = append(services, models.ServiceStatus{
		Name:        "python_env",
		Available:   pyOK,
		Version:     pyStatus,
		LastChecked: time.Now(),
	})

	// See-through 状态
	seeThroughOK := h.pythonBridge.CheckSeeThroughInstalled()
	services = append(services, models.ServiceStatus{
		Name:        "see_through",
		Available:   seeThroughOK,
		Version:     "SIGGRAPH 2026",
		LastChecked: time.Now(),
	})

	// 缓存服务状态
	if h.cache != nil {
		_ = h.cache.Stats() // 调用Stats保持接口一致性
		services = append(services, models.ServiceStatus{
			Name:        "request_cache",
			Available:   true,
			Version:     "enabled",
			LastChecked: time.Now(),
		})
	}

	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Data: models.SystemStatus{
			Services: services,
			Version:  Version,
			Uptime:   time.Since(h.startTime).String(),
		},
	})
}

// GenerateImage 生成图片（支持缓存）
func (h *Handler) GenerateImage(c *gin.Context) {
	var req models.GenerateImageRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{
			Success: false,
			Error:   "请求参数错误: " + err.Error(),
		})
		return
	}

	// 尝试从缓存获取
	var result *models.GenerateImageResponse
	var fromCache bool

	if h.cache != nil && req.Seed != 0 {
		result, fromCache = h.cache.Get(req.Prompt, req.Width, req.Height, req.Seed, req.ModelID)
	}

	if !fromCache {
		// 缓存未命中，生成图片
		var err error
		result, err = h.imageGenerator.GenerateImage(req)
		if err != nil {
			if h.userFacingGenerateError(c, err) {
				return
			}
			h.serverError(c, "图片生成", err)
			return
		}

		// 将结果存入缓存
		if h.cache != nil && req.Seed != 0 {
			h.cache.Set(req.Prompt, req.Width, req.Height, req.Seed, req.ModelID, result)
		}
	}

	response := models.Response{
		Success: true,
		Message: "图片生成成功",
		Data:    result,
	}

	if fromCache {
		response.Message = "图片生成成功（来自缓存）"
		response.Data = map[string]interface{}{
			"result":     result,
			"from_cache": true,
		}
	}

	c.JSON(http.StatusOK, response)
}

// GenerateCharacter v0.10.0: 增强版生成（角色一致性 + 语义分割 + Live2D导出）
func (h *Handler) GenerateCharacter(c *gin.Context) {
	var req models.GenerateRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	originalReq := req
	if req.ClientTaskID == "" {
		req.ClientTaskID = services.NewGenerationTaskID()
	}
	taskID := req.ClientTaskID
	if !services.ValidGenerationTaskID(taskID) {
		c.JSON(http.StatusBadRequest, models.Response{
			Success: false,
			Error:   "client_task_id 只能包含字母、数字、下划线和短横线，长度为 1-80",
		})
		return
	}
	// request 保存默认尺寸/角色提示词展开前的请求，但补上服务端解析出的
	// 实际任务 ID，保证查询记录与 WS/HTTP 使用同一标识。
	originalReq.ClientTaskID = taskID
	c.Header("X-Task-ID", taskID)
	if h.generationTasks == nil {
		c.JSON(http.StatusInternalServerError, models.Response{
			Success: false,
			Error:   "生成任务存储不可用，请稍后重试",
			Data:    gin.H{"task_id": taskID},
		})
		return
	}

	// Start 先落盘 queued，再占用当前进程 active；succeeded 直接重放。
	replayed, err := h.generationTasks.Start(taskID, originalReq)
	if err != nil {
		switch {
		case errors.Is(err, services.ErrTaskActive), errors.Is(err, services.ErrTaskRequestMismatch):
			message := services.ErrTaskActive.Error()
			if errors.Is(err, services.ErrTaskRequestMismatch) {
				message = services.ErrTaskRequestMismatch.Error()
			}
			c.JSON(http.StatusConflict, models.Response{
				Success: false,
				Error:   message,
				Data:    gin.H{"task_id": taskID},
			})
		case errors.Is(err, services.ErrInvalidTaskID):
			c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "非法任务 ID"})
		default:
			log.Printf("[error] 创建生成任务 %s 失败: %v", taskID, err)
			c.JSON(http.StatusInternalServerError, models.Response{
				Success: false,
				Error:   "生成任务状态保存失败，请稍后重试",
				Data:    gin.H{"task_id": taskID},
			})
		}
		return
	}
	if replayed != nil {
		c.Header("X-Task-Replayed", "true")
		c.JSON(http.StatusOK, models.Response{
			Success: true,
			Message: "角色生成成功（已完成任务重放）",
			Data:    replayed.Result,
		})
		return
	}

	if req.Width <= 0 {
		req.Width = 1024
	}
	if req.Height <= 0 {
		req.Height = 1024
	}
	if !req.UseSemantic {
		req.UseSemantic = true
	}

	h.reportGenerationProgress(taskID, "starting", 5, "开始生成...")

	// 角色一致性会把设定文本拼进 req.Prompt；历史记录要留下用户原文。
	userPrompt := req.Prompt

	if req.CharacterID != "" {
		if prompt, err := h.charSvc.GetGenerationPrompt(req.CharacterID, req.Prompt); err == nil {
			req.Prompt = prompt
		}
		h.reportGenerationProgress(taskID, "generating", 25, "角色一致性已应用...")
	}

	h.reportGenerationProgress(taskID, "generating", 40, "正在生成图片...")
	generate := h.generateCharacter
	if generate == nil {
		generate = func(req models.GenerateRequest) (*models.GenerateImageResponse, error) {
			return h.imageGenerator.GenerateWithCharacter(req)
		}
	}
	result, err := generate(req)
	if err != nil {
		status := http.StatusInternalServerError
		safeMessage := services.GenerationTaskGenericFailure
		httpMessage := "角色生成服务暂不可用，请稍后重试"
		logInternal := true
		switch {
		case errors.Is(err, services.ErrInvalidEngineSelection):
			// 参数错，重试无用；文案由 services 生成，不含本机路径或上游原文。
			status = http.StatusBadRequest
			safeMessage = err.Error()
			httpMessage = safeMessage
			logInternal = false
		case errors.Is(err, services.ErrNoImageEngine):
			// 不是「稍后重试」能好的故障：把该做什么直接说出来。
			status = http.StatusBadRequest
			safeMessage = noImageEngineMsg
			httpMessage = noImageEngineMsg
			logInternal = false
			log.Printf("[info] 生成被拒：无可用图像引擎")
		case errors.Is(err, services.ErrLayeringQualityGate):
			// 分层没保住主体部件：换图比等待有效，不能提示「稍后重试」。
			status = http.StatusBadRequest
			safeMessage = "自动分层没能从这张图里分出可用部件：请改用单人、全身、背景干净的立绘重试。"
			httpMessage = safeMessage
			logInternal = false
			log.Printf("[info] 生成被拒：分层质量门禁未通过")
		case errors.Is(err, services.ErrPythonTimeout):
			safeMessage = "生成超时，请稍后重试"
			httpMessage = safeMessage
		}
		if logInternal {
			// 异常详情只进日志；WS、HTTP 与任务查询均不返回内部原文。
			log.Printf("[error] 角色生成: %v", err)
		}
		if h.wsHub != nil {
			h.wsHub.BroadcastProgress(taskID, "error", 0, safeMessage)
		}
		if finishErr := h.generationTasks.Finish(taskID, services.GenerationTaskFailed,
			"error", 0, safeMessage, safeMessage, nil); finishErr != nil {
			log.Printf("[error] 保存生成任务 %s 失败状态: %v", taskID, finishErr)
		}
		c.JSON(status, models.Response{
			Success: false,
			Error:   httpMessage,
			Data:    gin.H{"task_id": taskID},
		})
		return
	}
	if result == nil {
		result = &models.GenerateImageResponse{Success: false}
	}
	if result.PromptUser == "" {
		result.PromptUser = userPrompt
	}
	if h.wsHub != nil {
		h.wsHub.BroadcastProgress(taskID, "done", 100, "生成完成！")
	}
	if finishErr := h.generationTasks.Finish(taskID, services.GenerationTaskSucceeded,
		"done", 100, "生成完成", "", result); finishErr != nil {
		log.Printf("[error] 保存生成任务 %s 成功结果: %v", taskID, finishErr)
		// 生成产物已经存在时不能把它误报为未发生；任务落盘异常单独提示，
		// 用户仍可从作品列表确认结果。
		services.RecordLatestGeneration(h.cfg, result)
		c.JSON(http.StatusInternalServerError, models.Response{
			Success: false,
			Error:   "生成已完成，但任务结果保存失败；请先在作品列表确认产物",
			Data:    gin.H{"task_id": taskID},
		})
		return
	}
	// RecordLatestGeneration 无返回值且内部尽力而为；它的失败不影响任务成功。
	services.RecordLatestGeneration(h.cfg, result)
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "角色生成成功", Data: result})
}

// reportGenerationProgress 同时维护 WS 与可恢复任务快照。任务盘写入失败只
// 记日志，不中断实际生成；终态由 GenerateCharacter 通过 Finish 强制写入。
func (h *Handler) reportGenerationProgress(taskID, stage string, progress int, message string) {
	if h.wsHub != nil {
		h.wsHub.BroadcastProgress(taskID, stage, progress, message)
	}
	if h.generationTasks == nil {
		return
	}
	if err := h.generationTasks.Update(taskID, stage, progress, message); err != nil {
		log.Printf("[warn] 更新生成任务 %s 进度失败: %v", taskID, err)
	}
}

// GetGenerationTask 查询持久化任务状态，供页面刷新/断线恢复后轮询。
func (h *Handler) ListGenerationTasks(c *gin.Context) {
	if h.generationTasks == nil {
		c.JSON(http.StatusServiceUnavailable, models.Response{Error: "生成任务存储不可用"})
		return
	}
	tasks, skipped, err := h.generationTasks.Recent()
	if err != nil {
		h.serverError(c, "读取任务列表", err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: gin.H{"tasks": tasks, "skipped": skipped}})
}

func (h *Handler) GetGenerationTask(c *gin.Context) {
	id := c.Param("id")
	if !services.ValidGenerationTaskID(id) {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "非法任务 ID"})
		return
	}
	if h.generationTasks == nil {
		c.JSON(http.StatusInternalServerError, models.Response{Success: false, Error: "生成任务存储不可用"})
		return
	}
	task, err := h.generationTasks.Get(id)
	if err != nil {
		switch {
		case errors.Is(err, services.ErrInvalidTaskID):
			c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "非法任务 ID"})
		case errors.Is(err, services.ErrGenerationTaskNotFound):
			c.JSON(http.StatusNotFound, models.Response{Success: false, Error: "生成任务不存在"})
		default:
			log.Printf("[error] 查询生成任务 %s: %v", id, err)
			c.JSON(http.StatusInternalServerError, models.Response{Success: false, Error: "任务查询暂不可用，请稍后重试"})
		}
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: task})
}

// Chat 非流式聊天
func (h *Handler) Chat(c *gin.Context) {
	var req models.ChatRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	resp, err := h.chatSvc.Chat(req)
	if err != nil {
		h.serverError(c, "聊天", err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: resp})
}

// GetModels 端点已删除：它返回的是写死的 Stable Diffusion 模型清单，
// 本地生成器根本不消费模型选择，新用户却会把它当成「可选的模型」。
// 真正可下载的增强模型走 /api/models/optional。

// CreatePSDPlan 创建 PSD 分层规划
func (h *Handler) CreatePSDPlan(c *gin.Context) {
	var req models.PSDLayerRequest
	decoder := json.NewDecoder(c.Request.Body)
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{
			Success: false,
			Error:   "请求参数错误: " + err.Error(),
		})
		return
	}

	if req.LayersDir == "" && strings.TrimSpace(req.ImagePath) == "" {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "缺少 image_path 或 layers_dir"})
		return
	}
	result, err := h.createRequestedPSD(c.Request.Context(), req)
	if err != nil {
		switch {
		case errors.Is(err, services.ErrPathOutsideBase):
			c.JSON(http.StatusBadRequest, models.Response{
				Success: false,
				Error:   err.Error(),
			})
		case errors.Is(err, services.ErrPythonTimeout):
			// CPU 语义分层可能耗时数分钟，超时与 segment 一样走 504 契约
			c.JSON(http.StatusGatewayTimeout, models.Response{Success: false, Error: err.Error()})
		default:
			h.serverError(c, "PSD分层", err)
		}
		return
	}

	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Message: "PSD分层规划创建成功",
		Data:    result,
	})
}

// RunSeeThrough 运行 See-through 工作流
func (h *Handler) RunSeeThrough(c *gin.Context) {
	var req models.SeeThroughRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{
			Success: false,
			Error:   "请求参数错误: " + err.Error(),
		})
		return
	}

	result, err := h.pythonBridge.RunSeeThroughWorkflow(req.ImagePath)
	if err != nil {
		h.serverError(c, "See-through 工作流", err)
		return
	}

	// 诚实性修复：该接口从未真正执行抠图，过去却以 200 + success:true 返回，
	// 让用户以为已处理。现在改为 501，并说明可替代路径。
	c.JSON(http.StatusNotImplemented, models.Response{
		Success: false,
		Error: "See-through 抠图未实现：本版本不会执行背景移除。" +
			"请改用分层页的颜色/语义分层；如已安装 ComfyUI，可由后续版本接入。",
		Data: map[string]interface{}{
			"implemented": false,
			"detail":      result,
		},
	})
}

// GetPythonScripts 获取 Python 脚本列表
func (h *Handler) GetPythonScripts(c *gin.Context) {
	scripts := h.pythonBridge.GetPythonScripts()
	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Data:    scripts,
	})
}

// serverError 用于未预期的服务端错误（5xx）：异常详情（可能含绝对路径、
// 上游错误原文等内部信息）只写服务端日志，响应体统一返回固定文案，
// 不向前端/局域网客户端泄露实现细节。业务校验失败（400/404）不要用它。
func (h *Handler) serverError(c *gin.Context, where string, err error) {
	log.Printf("[error] %s: %v", where, err)
	c.JSON(http.StatusInternalServerError, models.Response{
		Success: false,
		Error:   where + "服务暂不可用，请稍后重试",
	})
}

// noImageEngineMsg 是「本机没有任何可用图像引擎」时给用户的原文。
// 它不属于 serverError 要折叠的那一类：这不是「稍后重试」能好的故障，
// 用户必须去配置一个引擎，所以文案要能照着做。
const noImageEngineMsg = "还没有可用的图像引擎：请在「设置」里配置 Seedream / SenseNova / " +
	"OpenAI 兼容端点的密钥，或在本机启动 ComfyUI / SD WebUI 后重试。"

// userFacingGenerateError 应答「用户能自己解决」的生成失败。
// 命中时返回 true（已写响应）；未命中返回 false，调用方继续走 serverError。
// 上游错误原文仍然不外泄，这里返回的是本文件里的固定文案。
func (h *Handler) userFacingGenerateError(c *gin.Context, err error) bool {
	if !errors.Is(err, services.ErrNoImageEngine) {
		return false
	}
	log.Printf("[info] 生成被拒：无可用图像引擎")
	c.JSON(http.StatusBadRequest, models.Response{
		Success: false,
		Error:   noImageEngineMsg,
	})
	return true
}

// ServeOutput 提供输出文件访问（支持子目录，如 /output/layers_123/hair.png）
func (h *Handler) ServeOutput(c *gin.Context) {
	// 路由从 /output/:filename 升级为 /output/*filepath 后，
	// filepath 形如 "/layers_123/hair.png"；同时兼容旧的单段参数名。
	filename := c.Param("filepath")
	if filename == "" {
		filename = c.Param("filename")
	}
	filename = strings.TrimPrefix(filename, "/")
	if filename == "" {
		c.JSON(http.StatusBadRequest, models.Response{
			Success: false,
			Error:   "文件名不能为空",
		})
		return
	}

	// 安全检查：防止目录遍历
	filePath := filepath.Join(h.cfg.Output.BaseDir, filename)
	if !isPathSafe(filePath, h.cfg.Output.BaseDir) {
		c.JSON(http.StatusForbidden, models.Response{
			Success: false,
			Error:   "非法的文件路径",
		})
		return
	}

	// 检查文件是否存在 & 拒绝目录请求（防目录列举泄露产物清单）
	info, err := os.Stat(filePath)
	if err != nil {
		c.JSON(http.StatusNotFound, models.Response{
			Success: false,
			Error:   "文件不存在",
		})
		return
	}
	if info.IsDir() {
		// gin 的 c.File 对目录会返回 http.ServeFile 的 HTML 目录列举，
		// 泄露 output 下全部产物（生成的图片、分层目录、导出模型等）。
		// 面捕/预览只需具体文件，目录一律按「不存在」处理。
		c.JSON(http.StatusNotFound, models.Response{
			Success: false,
			Error:   "文件不存在",
		})
		return
	}

	// 词法 isPathSafe 只挡住 "../"，挡不住 output 目录内的符号链接：若某个
	// 产物是指向 base 之外的软链（外部进程/导入产物植入），http.ServeFile
	// 会跟随链接读出任意文件。这里对最终路径 EvalSymlinks 求真实目标，再确
	// 认其仍在（同样求过真实目标的）base 内；随后直接服务已解析路径，避免
	// ServeFile 再次跟随。
	resolvedPath, err := filepath.EvalSymlinks(filePath)
	if err != nil {
		c.JSON(http.StatusNotFound, models.Response{
			Success: false,
			Error:   "文件不存在",
		})
		return
	}
	resolvedBase, baseErr := filepath.EvalSymlinks(h.cfg.Output.BaseDir)
	if baseErr != nil {
		// base 本身无法解析（极少见）时退回原 base 做词法比较。
		resolvedBase = h.cfg.Output.BaseDir
	}
	if !isPathSafe(resolvedPath, resolvedBase) {
		c.JSON(http.StatusForbidden, models.Response{
			Success: false,
			Error:   "非法的文件路径",
		})
		return
	}

	// 产物目录是可变的：重新导出会就地覆盖同名文件（singer_demo/motions/
	// singer_idle_00.motion3.json 每次都重写）。此前给 1 小时 max-age，实测
	// 重新构建后点「重载」拿到的仍是旧动作 —— 头部曲线三条轴一模一样。
	// no-cache 只要求每次带 If-Modified-Since 复验，未变的文件走 304。
	c.Header("Cache-Control", "no-cache")
	c.File(resolvedPath)
}

// isPathSafe 检查路径是否在允许的目录内
func isPathSafe(path, baseDir string) bool {
	absPath, err := filepath.Abs(path)
	if err != nil {
		return false
	}
	absBase, err := filepath.Abs(baseDir)
	if err != nil {
		return false
	}

	rel, err := filepath.Rel(absBase, absPath)
	if err != nil {
		return false
	}

	return !strings.HasPrefix(rel, "..") && rel != ".."
}

// ======================================================================
// 跨页面流水线接力：最近生成 / 分层 / 上传 / 角色参考图与 embedding
// ======================================================================

// LatestGeneration 返回最近一次成功生成的产物，供前端跨页面接力
// （生成 → 分层 → 导出 → 桌宠）。与 Python 后端 /api/generations/latest 同契约。
func (h *Handler) LatestGeneration(c *gin.Context) {
	record, err := services.GetLatestGeneration(h.cfg)
	if err != nil {
		c.JSON(http.StatusNotFound, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: record})
}

// ListGenerations 返回工作台左栏的作品历史（新的在前）。
// limit/offset 非法时按默认值（limit 默认 20，封顶见 services.maxGenerationHistory）；
// 两个参数都不传的旧客户端拿到的结果与分页改造前一致。
func (h *Handler) ListGenerations(c *gin.Context) {
	limit := 0
	if raw := c.Query("limit"); raw != "" {
		if parsed, err := strconv.Atoi(raw); err == nil {
			limit = parsed
		}
	}
	offset := 0
	if raw := c.Query("offset"); raw != "" {
		if parsed, err := strconv.Atoi(raw); err == nil && parsed > 0 {
			offset = parsed
		}
	}
	items := services.ListGenerationsPage(h.cfg, limit, offset)
	c.JSON(http.StatusOK, models.Response{Success: true, Data: map[string]interface{}{
		"generations": items,
		"count":       len(items),
	}})
}

// UpdateGeneration 修改作品名称 / 分类（PATCH /api/generations）。
// 只动记录里的元数据，不碰磁盘产物。
func (h *Handler) UpdateGeneration(c *gin.Context) {
	var req models.WorkMetaRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	record, err := services.UpdateGenerationMeta(h.cfg, req.ID, req.Name, req.Category)
	if err != nil {
		c.JSON(http.StatusNotFound, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "已更新", Data: record})
}

// CreateGeneration 登记一份"已有图片"的作品（POST /api/generations）。
// 用于「不想生成、直接从分层开始」的链路：只落记录，分层仍走 /api/segment。
func (h *Handler) CreateGeneration(c *gin.Context) {
	var req models.CreateWorkRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	record, err := services.RecordUploadedWork(h.cfg, req.ImagePath, "", req.Name, req.Category)
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "作品已登记", Data: record})
}

// ListLayers 把分层目录的 layer_guide.json 转成前端可直接加载的图层列表。
func (h *Handler) ListLayers(c *gin.Context) {
	dir := c.Query("dir")
	if strings.TrimSpace(dir) == "" {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "缺少分层目录参数 dir"})
		return
	}
	index, err := services.ListLayers(h.cfg, dir)
	if err != nil {
		status := http.StatusBadRequest
		if !errors.Is(err, services.ErrPathOutsideBase) {
			status = http.StatusNotFound
		}
		c.JSON(status, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: index})
}

func (h *Handler) UpdateLayers(c *gin.Context) {
	var req models.PSDLayerRequest
	decoder := json.NewDecoder(c.Request.Body)
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误"})
		return
	}
	index, err := services.SaveLayerEdits(h.cfg, req)
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: index})
}

func (h *Handler) createRequestedPSD(ctx context.Context, req models.PSDLayerRequest) (*models.PSDLayerResponse, error) {
	if req.LayersDir != "" {
		return h.pythonBridge.ExportEditedPSD(ctx, req)
	}
	return h.pythonBridge.CreatePSDPlan(ctx, req.ImagePath)
}

// UploadImage 接收一张图片（multipart 字段名 file），保存到 output/uploads/
// 并返回 {path, url}。path 供 /api/segment 与参考图端点使用。
func (h *Handler) UploadImage(c *gin.Context) {
	fh, err := c.FormFile("file")
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "缺少上传文件字段 file"})
		return
	}
	path, url, err := services.SaveUpload(h.cfg, fh)
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "上传成功", Data: map[string]string{"path": path, "url": url}})
}

// SegmentImage 对图片运行真实分层并写出 PSD。
// body: {"image_path": "...", "method": "semantic"|"kmeans"}；image_path 为空时
// 回退为最近一次生成图（与 Python 后端 /api/segment 行为一致）。
func (h *Handler) SegmentImage(c *gin.Context) {
	var req struct {
		ImagePath string `json:"image_path"`
		Method    string `json:"method"`
	}
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	imagePath := req.ImagePath
	if imagePath == "" {
		record, err := services.GetLatestGeneration(h.cfg)
		if err != nil {
			c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "未指定 image_path 且没有可用的最近生成图，请先上传图片或生成角色"})
			return
		}
		imagePath, _ = record["image_path"].(string)
		if imagePath == "" {
			c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "最近生成记录中没有源图片路径，请上传图片"})
			return
		}
	}
	// 相对路径按输出根解析：前端传来的合法源图（上传图/生成图）都在输出根内，
	// 桥接层随后还会做 validateWithinBase 归属校验，根之外的绝对路径一律拒绝。
	if !filepath.IsAbs(imagePath) {
		imagePath = filepath.Join(h.cfg.Output.BaseDir, imagePath)
	}

	result, err := h.pythonBridge.SegmentImage(c.Request.Context(), imagePath, req.Method)
	if err != nil {
		switch {
		case errors.Is(err, services.ErrPathOutsideBase):
			// 业务校验：文案不含路径细节，可直接回传
			c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		case errors.Is(err, services.ErrPythonTimeout):
			// 超时：文案只含预算提示，不含路径，保持既有 504 契约
			c.JSON(http.StatusGatewayTimeout, models.Response{Success: false, Error: err.Error()})
		case errors.Is(err, services.ErrCustomModelBlocked):
			// 自研统一分层模型硬阻断（用户 2026-12-13 定夺）：脚本给出的中文可读
			// 文案（未登记/推理失败/空掩码 + roots + 修复指引）必须原样透传给
			// 前端 StatusBar/LayersPanel，不能折叠成「服务暂不可用」。
			c.JSON(http.StatusUnprocessableEntity, models.Response{Success: false, Error: err.Error()})
		default:
			h.serverError(c, "图像分层", err)
		}
		return
	}

	// 补充前端可直接使用的 URL 字段
	layers, _ := result["layers"].([]interface{})
	outLayers := make([]map[string]interface{}, 0, len(layers))
	for _, l := range layers {
		lm, ok := l.(map[string]interface{})
		if !ok {
			continue
		}
		p, _ := lm["path"].(string)
		lm["url"] = services.OutputURLFor(h.cfg, p)
		outLayers = append(outLayers, lm)
	}
	result["layers"] = outLayers
	result["layer_count"] = len(outLayers)
	if psdPath, _ := result["psd_path"].(string); psdPath != "" {
		result["psd_url"] = services.OutputURLFor(h.cfg, psdPath)
	}
	if manifestPath, _ := result["manifest_path"].(string); manifestPath != "" {
		result["manifest_url"] = services.OutputURLFor(h.cfg, manifestPath)
	}
	if cp, _ := result["composite_preview"].(string); cp != "" {
		result["composite_preview_url"] = services.OutputURLFor(h.cfg, cp)
	}
	result["source_image_url"] = services.OutputURLFor(h.cfg, imagePath)
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "分层完成", Data: result})
}

// AddCharacterReference 为角色登记某个视角的参考图（先经 /api/upload 上传），
// 并尽力触发 Python 侧 embedding 提取；提取失败不影响路径落卡。
func (h *Handler) AddCharacterReference(c *gin.Context) {
	characterID := c.Param("id")
	var req struct {
		ImagePath string `json:"image_path" binding:"required"`
		View      string `json:"view"`
	}
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	if req.View == "" {
		req.View = "front"
	}
	if _, err := h.charSvc.GetCharacter(characterID); err != nil {
		c.JSON(http.StatusNotFound, models.Response{Success: false, Error: err.Error()})
		return
	}
	if err := services.ValidateUploadedImagePath(h.cfg, req.ImagePath); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}

	card, err := h.charSvc.UpdateReference(characterID, req.View, req.ImagePath)
	if err != nil {
		h.serverError(c, "登记参考图", err)
		return
	}
	// embedding 提取尽力而为：失败时参考图路径已在卡上，前端可稍后重算
	embedErr := h.pythonBridge.AddReferenceImage(c.Request.Context(), characterID, req.ImagePath, req.View)
	data := gin.H{"card": card, "embedding_extracted": embedErr == nil}
	if embedErr != nil {
		data["embedding_note"] = "参考图已登记，但 embedding 提取失败（可稍后重算）"
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "参考图已登记", Data: data})
}

// RecomputeCharacterEmbedding 为角色重新提取视觉 embedding。
func (h *Handler) RecomputeCharacterEmbedding(c *gin.Context) {
	characterID := c.Param("id")
	if _, err := h.charSvc.GetCharacter(characterID); err != nil {
		c.JSON(http.StatusNotFound, models.Response{Success: false, Error: err.Error()})
		return
	}
	result, err := h.pythonBridge.RecomputeCharacterEmbedding(c.Request.Context(), characterID)
	if err != nil {
		if errors.Is(err, services.ErrPythonTimeout) {
			c.JSON(http.StatusGatewayTimeout, models.Response{Success: false, Error: err.Error()})
			return
		}
		h.serverError(c, "embedding 重算", err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "embedding 已更新", Data: result})
}

// ======================================================================
// 上游生成服务状态 / 外部素材导入（PSD + 多 PNG）
// ======================================================================

// ListImageProviders 报告图像生成的上游路由状态：哪些 provider 已配置可用、
// 哪些已注册但缺 Key。detail 供前端渲染「可用 / 缺 Key / 离线」徽标。
func (h *Handler) ListImageProviders(c *gin.Context) {
	detail, vault, err := h.pythonBridge.ProviderDetail(c.Request.Context())
	if err != nil {
		// 查询失败不阻塞前端：给前端固定的业务状态，错误详情（可能含本机
		// 路径/上游原文）只记日志，不随响应体下发。
		log.Printf("[error] 上游状态查询: %v", err)
		c.JSON(http.StatusOK, models.Response{
			Success: true,
			Message: "上游状态暂不可用",
			Data: map[string]interface{}{
				"available": []map[string]interface{}{}, "registered": []string{},
				"detail": []map[string]interface{}{}, "vault_available": false, "query_ok": false,
			},
		})
		return
	}
	available := make([]map[string]interface{}, 0, len(detail))
	registered := make([]string, 0, len(detail))
	for _, item := range detail {
		name, _ := item["name"].(string)
		if name == "" {
			continue
		}
		registered = append(registered, name)
		if ok, _ := item["available"].(bool); ok {
			available = append(available, map[string]interface{}{
				"name":         name,
				"display_name": item["display_name"],
				"requires_key": item["requires_key"],
			})
		}
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: map[string]interface{}{
		"available":       available,
		"registered":      registered,
		"detail":          detail,
		"vault_available": vault,
		"query_ok":        true,
	}})
}

// GetGPUStatus 报告本机 GPU 与推理运行时的真实状态。
//
// 判定逻辑只在 Python 侧 core.gpu_probe 一份，这里透传结果；探测失败时
// 仍返回完整键集（前端自检页的项目数不能因为后端换了而跳变），
// 错误详情只进日志，不随响应体下发。
func (h *Handler) GetGPUStatus(c *gin.Context) {
	gpu, err := h.pythonBridge.ProbeGPU(c.Request.Context())
	if err != nil {
		log.Printf("[error] GPU 探测: %v", err)
		c.JSON(http.StatusOK, models.Response{
			Success: true,
			Message: "GPU 状态暂不可用",
			Data: map[string]interface{}{
				"available":      false,
				"adapters":       []interface{}{},
				"runtime":        map[string]interface{}{},
				"recommendation": map[string]interface{}{"device": "cpu"},
				"query_ok":       false,
			},
		})
		return
	}
	data := make(map[string]interface{}, len(gpu)+1)
	for k, v := range gpu {
		data[k] = v
	}
	data["query_ok"] = true
	c.JSON(http.StatusOK, models.Response{Success: true, Data: data})
}

// ListCapabilities 返回可选重型能力的可导入性 + 最近一次下载任务状态。
func (h *Handler) ListCapabilities(c *gin.Context) {
	probe, err := h.capMgr.Probe(c.Request.Context(), h.pythonBridge)
	if err != nil {
		log.Printf("[error] 能力探测: %v", err)
		probe = map[string]interface{}{"capabilities": []interface{}{}, "note": "探测暂不可用"}
	}
	if groups, ok := probe["capabilities"].([]interface{}); ok {
		for _, g := range groups {
			if m, ok := g.(map[string]interface{}); ok {
				if name, ok := m["group"].(string); ok {
					if job := h.capMgr.Status(name); job != nil {
						m["job_status"] = job.Status
						m["job_tail"] = job.Tail
						m["job_error"] = job.Error
					}
				}
			}
		}
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: probe})
}

// DownloadCapability 启动某重型能力组的后台 pip 安装（白名单校验）。
func (h *Handler) DownloadCapability(c *gin.Context) {
	var req struct {
		Group string `json:"group" binding:"required"`
	}
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	job, err := h.capMgr.Download(req.Group)
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "下载任务已启动", Data: job})
}

// CapabilityStatus 查询某组最近一次下载任务状态（轮询用）。
func (h *Handler) CapabilityStatus(c *gin.Context) {
	group := c.Param("group")
	job := h.capMgr.Status(group)
	if job == nil {
		c.JSON(http.StatusOK, models.Response{Success: true, Data: map[string]interface{}{"group": group, "status": "idle"}})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: job})
}

// ListExportedModels 列出 output 下全部已导出的 Live2D 模型（新→旧），
// 供预览页的模型选择列表使用。
func (h *Handler) ListExportedModels(c *gin.Context) {
	modelList := services.ListExportedModels(h.cfg)
	c.JSON(http.StatusOK, models.Response{Success: true, Data: map[string]interface{}{
		"models": modelList,
		"count":  len(modelList),
	}})
}

// ImportPSD 接收外部 PSD 文件，提取全部像素图层为整幅画布 PNG，
// 返回图层列表 + 图层目录，供分层工作台与后续导出直接使用。
func (h *Handler) ImportPSD(c *gin.Context) {
	fh, err := c.FormFile("file")
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "缺少上传文件字段 file"})
		return
	}
	if ext := strings.ToLower(filepath.Ext(fh.Filename)); ext != ".psd" {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "仅支持 .psd 文件"})
		return
	}
	if fh.Size > 500<<20 {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "PSD 文件超过 500MB 限制"})
		return
	}
	// 可选 project_id：导入成功后把产物追加进项目 links。先校验项目存在，
	// 避免解析完 PSD 才发现关联不了（与 ExportLive2D 的校验时机一致）。
	projectID := strings.TrimSpace(c.PostForm("project_id"))
	if projectID != "" {
		if !h.projectAvailable(c) {
			return
		}
		if _, err := h.projectSvc.Get(projectID); err != nil {
			h.projectError(c, err)
			return
		}
	}
	// 导入预设：minimal / default / full；非法值按 default 处理。
	preset := strings.ToLower(strings.TrimSpace(c.DefaultPostForm("preset", "default")))
	switch preset {
	case "minimal", "default", "full":
	default:
		preset = "default"
	}
	// 先落到 uploads，再交给 psd-tools 解析
	path, err := services.SavePSD(h.cfg, fh)
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}
	result, err := h.pythonBridge.ImportPSDLayers(c.Request.Context(), path, preset)
	if err != nil {
		if errors.Is(err, services.ErrPythonTimeout) {
			c.JSON(http.StatusGatewayTimeout, models.Response{Success: false, Error: err.Error()})
			return
		}
		h.serverError(c, "PSD 图层导入", err)
		return
	}
	layers, _ := result["layers"].([]interface{})
	for _, l := range layers {
		if lm, ok := l.(map[string]interface{}); ok {
			if p, _ := lm["path"].(string); p != "" {
				lm["url"] = services.OutputURLFor(h.cfg, p)
			}
		}
	}
	result["psd_url"] = services.OutputURLFor(h.cfg, path)
	if projectID != "" {
		layersDir, _ := result["layers_dir"].(string)
		if _, err := h.projectSvc.AppendArtifacts(projectID, layersDir, path); err != nil {
			result["project_id"] = projectID
			result["project_association_failed"] = true
			c.JSON(http.StatusInternalServerError, models.Response{Success: false, Error: "PSD 已导入，但保存项目关联失败", Data: result})
			return
		}
		result["project_id"] = projectID
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "PSD 导入完成", Data: result})
}

// ImportPNGs 接收多张 PNG（multipart 字段 files，可多选），按提交顺序
// 组装成一个图层集目录，供分层工作台与后续导出使用。
func (h *Handler) ImportPNGs(c *gin.Context) {
	form, err := c.MultipartForm()
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "解析 multipart 失败: " + err.Error()})
		return
	}
	files := form.File["files"]
	if len(files) == 0 {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "缺少上传文件字段 files"})
		return
	}
	// 可选 project_id：与 ImportPSD 同样先校验项目存在再干活。
	projectID := strings.TrimSpace(c.PostForm("project_id"))
	if projectID != "" {
		if !h.projectAvailable(c) {
			return
		}
		if _, err := h.projectSvc.Get(projectID); err != nil {
			h.projectError(c, err)
			return
		}
	}
	dir, layers, err := services.ImportPNGSet(h.cfg, files)
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}
	for _, l := range layers {
		if p, ok := l["path"].(string); ok {
			l["url"] = services.OutputURLFor(h.cfg, p)
		}
	}
	data := map[string]interface{}{
		"layers_dir":  dir,
		"layers":      layers,
		"layer_count": len(layers),
	}
	if projectID != "" {
		if _, err := h.projectSvc.AppendArtifacts(projectID, dir, ""); err != nil {
			data["project_id"] = projectID
			data["project_association_failed"] = true
			c.JSON(http.StatusInternalServerError, models.Response{Success: false, Error: "PNG 已导入，但保存项目关联失败", Data: data})
			return
		}
		data["project_id"] = projectID
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "PNG 导入完成", Data: data})
}

// GetAPIInfo 获取 API 信息
func (h *Handler) GetAPIInfo(c *gin.Context) {
	// 能力清单按实际探测生成：不再固定宣称「人脸追踪 / 请求缓存」可用。
	features := []string{
		"角色一致性系统",
		"语义分割分层",
		"LLM流式聊天(SSE)",
		"WebSocket实时通信",
		"Live2D模型导出",
		"Gzip压缩",
	}
	if h.nativeBridge != nil && h.nativeBridge.IsAvailable() {
		features = append(features, "原生人脸追踪")
	}
	if h.cache != nil {
		features = append(features, "请求缓存")
	}

	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Data: map[string]interface{}{
			"name":        "Pygmalion Studio API",
			"version":     Version,
			"backend":     "go",
			"description": "AI角色生成、一致性维护、LLM聊天、Live2D导出 API",
			"features":    features,
			"capabilities": map[string]bool{
				"layers_edit":        true,
				"rig_editor":         true,
				"rig_recompile":      true,
				"projects_crud":      true,
				"generations_crud":   true,
				"task_recovery":      true,
				"settings":           true,
				"capabilities_store": true,
				"desktop_status":     true,
				"see_through":        false,
			},
			"notes": []string{
				"See-through 抠图未实现：POST /api/see-through 返回 501",
			},
			"endpoints": []map[string]string{
				{"method": "GET", "path": "/api/health", "desc": "健康检查"},
				{"method": "GET", "path": "/api/gpu", "desc": "本机 GPU 与推理运行时探测"},
				{"method": "GET", "path": "/api/status", "desc": "系统状态"},
				{"method": "GET", "path": "/api/info", "desc": "API信息"},
				{"method": "POST", "path": "/api/generate", "desc": "生成图片（兼容旧版）"},
				{"method": "POST", "path": "/api/generate/character", "desc": "生成角色（含一致性，支持 client_task_id 幂等）"},
				{"method": "GET", "path": "/api/generate/tasks/:id", "desc": "查询生成任务状态与结果"},
				{"method": "GET", "path": "/api/characters", "desc": "角色列表"},
				{"method": "POST", "path": "/api/characters", "desc": "创建角色"},
				{"method": "GET", "path": "/api/characters/:id", "desc": "获取角色详情"},
				{"method": "PUT", "path": "/api/characters/:id", "desc": "更新角色"},
				{"method": "DELETE", "path": "/api/characters/:id", "desc": "删除角色"},
				{"method": "POST", "path": "/api/chat", "desc": "LLM聊天"},
				{"method": "POST", "path": "/api/chat/stream", "desc": "LLM聊天(SSE流式)"},
				{"method": "GET", "path": "/api/ws", "desc": "WebSocket连接"},
				{"method": "POST", "path": "/api/export/live2d", "desc": "导出Live2D模型"},
				{"method": "POST", "path": "/api/psd-plan", "desc": "PSD分层规划"},
				{"method": "POST", "path": "/api/see-through", "desc": "See-through工作流"},
			},
		},
	})
}

// GetCacheStats 获取缓存统计
func (h *Handler) GetCacheStats(c *gin.Context) {
	if h.cache == nil {
		c.JSON(http.StatusOK, models.Response{
			Success: true,
			Data: map[string]interface{}{
				"enabled": false,
				"message": "缓存服务未启用",
			},
		})
		return
	}

	stats := h.cache.Stats()
	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Data:    stats,
	})
}

// ClearCache 清除缓存
func (h *Handler) ClearCache(c *gin.Context) {
	if h.cache == nil {
		c.JSON(http.StatusOK, models.Response{
			Success: true,
			Message: "缓存服务未启用",
		})
		return
	}

	h.cache.Clear()
	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Message: "缓存已清除",
	})
}

// ======================================================================
// v0.10.0: 角色管理 API
// ======================================================================

// ListCharacters 获取角色列表
func (h *Handler) ListCharacters(c *gin.Context) {
	chars, err := h.charSvc.ListCharacters()
	if err != nil {
		h.serverError(c, "角色列表读取", err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: chars})
}

// CreateCharacter 创建角色
func (h *Handler) CreateCharacter(c *gin.Context) {
	var req models.CharacterRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	// ref_image 必须来自 /api/upload 产物（output/uploads 内），与
	// AddCharacterReference 入口同一道防线；否则会把任意服务端可读文件
	// 经 Python 复制进 assets（本地文件访问控制缺口）。
	if req.RefImage != "" {
		if err := services.ValidateUploadedImagePath(h.cfg, req.RefImage); err != nil {
			c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
			return
		}
	}
	card, err := h.charSvc.CreateCharacter(req)
	if err != nil {
		h.serverError(c, "角色创建", err)
		return
	}
	c.JSON(http.StatusCreated, models.Response{Success: true, Message: "角色创建成功", Data: card})
}

// GetCharacter 获取角色详情
func (h *Handler) GetCharacter(c *gin.Context) {
	id := c.Param("id")
	card, err := h.charSvc.GetCharacter(id)
	if err != nil {
		c.JSON(http.StatusNotFound, models.Response{Success: false, Error: "角色不存在"})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: card})
}

// UpdateCharacter 更新角色
func (h *Handler) UpdateCharacter(c *gin.Context) {
	id := c.Param("id")
	var req models.CharacterRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	card, err := h.charSvc.UpdateCharacter(id, req)
	if err != nil {
		h.serverError(c, "角色更新", err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "角色已更新", Data: card})
}

// DeleteCharacter 删除角色
func (h *Handler) DeleteCharacter(c *gin.Context) {
	id := c.Param("id")
	if err := h.charSvc.DeleteCharacter(id); err != nil {
		h.serverError(c, "角色删除", err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "角色已删除"})
}

// ======================================================================
// v0.10.0: LLM 聊天 API (SSE 流式)
// ======================================================================

// ChatStream 流式聊天 (SSE)
func (h *Handler) ChatStream(c *gin.Context) {
	var req models.ChatRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}

	c.Header("Content-Type", "text/event-stream")
	c.Header("Cache-Control", "no-cache")
	c.Header("Connection", "keep-alive")
	c.Header("X-Accel-Buffering", "no")

	c.Status(http.StatusOK)

	flusher, ok := c.Writer.(http.Flusher)
	if !ok {
		c.JSON(http.StatusInternalServerError, models.Response{Success: false, Error: "streaming not supported"})
		return
	}

	// Stream chat via chat service
	err := h.chatSvc.ChatStream(req, func(chunk services.ChatStreamChunk) {
		data, _ := json.Marshal(chunk)
		c.Writer.Write([]byte("data: " + string(data) + "\n\n"))
		flusher.Flush()
	})

	if err != nil {
		// 流已开始无法改状态码：异常详情只进日志，推给浏览器固定文案。
		log.Printf("[error] 流式聊天: %v", err)
		errChunk := services.ChatStreamChunk{Type: "error", Error: "聊天服务暂不可用，请稍后重试"}
		data, _ := json.Marshal(errChunk)
		c.Writer.Write([]byte("data: " + string(data) + "\n\n"))
		flusher.Flush()
	}

	doneChunk := services.ChatStreamChunk{Type: "done", Finished: true}
	data, _ := json.Marshal(doneChunk)
	c.Writer.Write([]byte("data: " + string(data) + "\n\n"))
	flusher.Flush()
}

// ======================================================================
// v0.10.0: WebSocket 连接
// ======================================================================

// WSHandle WebSocket 连接处理
func (h *Handler) WSHandle(c *gin.Context) {
	h.wsHub.HandleConnection(c)
}

// ======================================================================
// v0.10.0: Live2D 模型导出
// ======================================================================

// exportFailureResponse 把导出失败映射成对外状态码。
//
// 超时不是模型的错，也不该伪装成 500：回 504 并带上预算，调用方才能区分
// 「素材太大要改异步」和「构建真的坏了」。
func (h *Handler) exportFailureResponse(c *gin.Context, err error) {
	if errors.Is(err, services.ErrPythonTimeout) {
		c.JSON(http.StatusGatewayTimeout, models.Response{
			Success: false,
			Error:   err.Error(),
			Data: map[string]interface{}{
				"blocker": fmt.Sprintf("导出在 %s 预算内没有完成",
					h.exportTimeoutBudget()),
				"timeout_budget_seconds": int(h.exportTimeoutBudget().Seconds()),
			},
		})
		return
	}
	// 默认 500：导出构建错误原文可能含临时目录/内部路径，只记日志，
	// 客户端拿固定文案（504 超时分支在上面保留含预算的业务提示）。
	log.Printf("[error] Live2D 导出: %v", err)
	c.JSON(http.StatusInternalServerError, models.Response{
		Success: false, Error: "导出服务暂不可用，请稍后重试",
	})
}

// exportTimeoutBudget 返回当前配置的完整导出预算。
func (h *Handler) exportTimeoutBudget() time.Duration {
	if h.cfg == nil {
		return 150 * time.Second
	}
	return h.cfg.GetExportTimeout()
}

// ExportLive2D 导出 Live2D 模型
func (h *Handler) ExportLive2D(c *gin.Context) {
	var req models.ExportModelRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	if req.ClientTaskID != "" && !services.ValidGenerationTaskID(req.ClientTaskID) {
		c.JSON(http.StatusBadRequest, models.Response{
			Success: false,
			Error:   "client_task_id 只能包含字母、数字、下划线和短横线，长度为 1-80",
		})
		return
	}

	if req.ProjectID != "" {
		if !h.projectAvailable(c) {
			return
		}
		if _, err := h.projectSvc.Get(req.ProjectID); err != nil {
			h.projectError(c, err)
			return
		}
	}
	if req.CharacterID == "" {
		req.CharacterID = "character"
	}

	// 多模型：同一作品下每个模型各自一个目录（<work_id>/<model_name>），
	// 否则同名作品（都叫 character）会互相覆盖，只剩最后一个模型。
	// workID 允许是前端按产物路径推导的临时 id，这里先对齐成后端记录 id。
	workID := services.ResolveWorkID(h.cfg, req.WorkID, req.LayersDir)
	if req.OutputDir == "" && workID != "" && h.cfg != nil {
		dirName := safeModelSegment(req.ModelName)
		if dirName == "" {
			dirName = time.Now().Format("20060102-150405")
		}
		req.OutputDir = filepath.Join(h.cfg.Output.BaseDir, "live2d_exports",
			safeModelSegment(workID), dirName)
	}

	// Zip download mode (used by the web preview's Export button).
	if req.Download {
		modelDir, err := h.resolveExportModelDir(c.Request.Context(), req)
		if err != nil {
			if errors.Is(err, services.ErrPythonTimeout) {
				h.exportFailureResponse(c, err)
			} else {
				c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
			}
			return
		}
		// 打包闸门：被官方 Cubism Core 拒绝的产物不许进 zip。
		// 早先这条路径只查「目录是否为空」，于是「内核拒绝但文件躺在磁盘上」的
		// 模型照样被打包发出去，用户装进 Cubism / VTube Studio 才发现加载不了。
		if ready, blocker := modelDirReadiness(modelDir); !ready {
			c.JSON(http.StatusConflict, models.Response{
				Success: false,
				Error:   "模型未通过官方 Cubism Core 验收，拒绝打包: " + blocker,
			})
			return
		}
		if req.Motion != "" {
			var motion struct {
				Version int
				Meta    struct{ Duration float64 }
				Curves  []struct {
					Id       string
					Segments []float64
				}
			}
			if len(req.Motion) > 8<<20 || json.Unmarshal([]byte(req.Motion), &motion) != nil || motion.Version != 3 || motion.Meta.Duration <= 0 || len(motion.Curves) == 0 {
				c.JSON(http.StatusBadRequest, models.Response{Error: "无效的 motion3 动作"})
				return
			}
			for _, curve := range motion.Curves {
				if curve.Id == "" || len(curve.Segments) < 2 {
					c.JSON(http.StatusBadRequest, models.Response{Error: "动作曲线为空"})
					return
				}
			}
		}
		zipBytes, err := zipWithMotion(modelDir, req.Motion)
		if err != nil {
			h.serverError(c, "模型打包", err)
			return
		}
		if err := validateModelArchive(zipBytes); err != nil {
			c.JSON(http.StatusConflict, models.Response{Success: false, Error: err.Error()})
			return
		}
		c.Header("Content-Disposition",
			"attachment; filename=live2d_model.zip")
		c.Data(http.StatusOK, "application/zip", zipBytes)
		return
	}

	// JSON mode (backward compatible).
	exportModel := h.exportModel
	if exportModel == nil {
		exportModel = func(ctx context.Context, characterID, layersDir, outputDir string) (map[string]interface{}, error) {
			return h.exportLive2DModelTracked(ctx, characterID, layersDir, outputDir, req.ClientTaskID)
		}
	}
	result, err := exportModel(c.Request.Context(), req.CharacterID, req.LayersDir, req.OutputDir)
	if err != nil {
		h.exportFailureResponse(c, err)
		return
	}
	data := exportResponseData(result)
	if req.ClientTaskID != "" {
		data["task_id"] = req.ClientTaskID
	}
	if ok, _ := data["success"].(bool); !ok {
		message, _ := data["message"].(string)
		if message == "" {
			message = "导出未产生模型"
		}
		c.JSON(http.StatusUnprocessableEntity, models.Response{
			Success: false, Error: message, Data: data,
		})
		return
	}
	// 导出成功：把模型产物并入最近生成记录 —— 这是「导出 → 预览 / 桌宠」
	// 的交接点，预览页自动加载与桌宠部署的 model_dir 都来自这份记录。
	model3JSON, _ := data["model3_json"].(string)
	if model3JSON == "" {
		if m, ok := data["model_dir"].(string); ok {
			model3JSON = filepath.Join(m, filepath.Base(m)+".model3.json")
		}
	}
	outputDir, _ := data["output_dir"].(string)
	if outputDir == "" && model3JSON != "" {
		outputDir = filepath.Dir(model3JSON)
	}
	runtimeReady, _ := data["runtime_ready"].(bool)
	services.RecordWorkExport(h.cfg, workID, req.LayersDir, model3JSON, outputDir, runtimeReady)
	// 作品下挂模型：模型库里"一个作品多个模型"就是这个数组。
	if workID != "" && runtimeReady && model3JSON != "" {
		modelName := strings.TrimSpace(req.ModelName)
		if modelName == "" {
			modelName = "模型 " + time.Now().Format("01-02 15:04")
		}
		services.AppendWorkModel(h.cfg, workID, map[string]interface{}{
			"id":            "m_" + safeModelSegment(workID) + "_" + safeModelSegment(modelName),
			"name":          modelName,
			"model3_json":   model3JSON,
			"model3_url":    services.OutputURLFor(h.cfg, model3JSON),
			"model_dir":     filepath.Dir(model3JSON),
			"runtime_ready": runtimeReady,
			"created_at":    time.Now().Format(time.RFC3339),
		})
	}
	if req.ProjectID != "" {
		if _, err := h.projectSvc.Update(req.ProjectID, models.UpdateProjectRequest{WorkID: &workID}); err != nil {
			data["project_id"] = req.ProjectID
			data["project_association_failed"] = true
			c.JSON(http.StatusInternalServerError, models.Response{Success: false, Error: "模型已产生，但保存项目关联失败", Data: data})
			return
		}
		data["project_id"] = req.ProjectID
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "模型导出成功", Data: data})
}

// safeModelSegment 把用户起的模型名 / 作品 id 变成可做目录名的片段：
// 保留字母、数字、CJK 与 -_，其余折叠成 '-'，并限制长度。
func safeModelSegment(raw string) string {
	raw = strings.TrimSpace(raw)
	var b strings.Builder
	lastDash := false
	for _, r := range raw {
		switch {
		case unicode.IsLetter(r) || unicode.IsDigit(r) || r == '_':
			b.WriteRune(r)
			lastDash = false
		case r == '-' || r == ' ' || r == '/' || r == '\\' || r == ':' || r == '.':
			if !lastDash && b.Len() > 0 {
				b.WriteRune('-')
				lastDash = true
			}
		}
	}
	out := strings.Trim(b.String(), "-")
	if runes := []rune(out); len(runes) > 48 {
		out = string(runes[:48])
	}
	return out
}

// unwrapPythonResult 摊平 runInlinePython 的 {"result": ...} 包装。
//
// 桥接层总是把 Python 返回的字典塞在 "result" 键下，直接读顶层键的代码
// 因此永远读不到值（导出下载模式就是这样丢掉 output_dir 的）。
func unwrapPythonResult(raw map[string]interface{}) map[string]interface{} {
	if inner, ok := raw["result"].(map[string]interface{}); ok {
		return inner
	}
	return raw
}

// exportResponseData 把 Python 的导出结果整理成对外 data 字段。
//
// moc3 的编译 / 验收状态摊平成前端直接读取的 runtime_ready 与 blocker；
// 任何缺字段的情况一律按「未就绪」处理，不默认成功。
func exportResponseData(raw map[string]interface{}) map[string]interface{} {
	inner := unwrapPythonResult(raw)
	data := make(map[string]interface{}, len(inner)+3)
	for key, value := range inner {
		if key != "moc3" {
			data[key] = value
		}
	}
	moc3, _ := inner["moc3"].(map[string]interface{})
	data["moc3"] = moc3
	data["runtime_ready"], data["blocker"] = moc3Readiness(inner, moc3)
	// success 必须与 runtime_ready 一致：Python 桥脚本里的 success 只表示「构建跑完了」，
	// 直接透传会让同一个 payload 同时出现 success=true 与 runtime_ready=false，
	// 任何只读 success 的消费者都会把被内核拒绝的产物当成可用。
	data["success"] = data["runtime_ready"]
	return data
}

func moc3Readiness(inner, moc3 map[string]interface{}) (bool, string) {
	if ready, _ := moc3["runtime_ready"].(bool); ready {
		return true, ""
	}
	for _, candidate := range []string{
		stringField(moc3, "moc3_blocker"),
		stringField(inner, "message"),
	} {
		if candidate != "" {
			return false, candidate
		}
	}
	return false, "导出结果缺少 moc3 就绪信息：未经官方 Cubism Core 验收，不能视为可部署"
}

func stringField(values map[string]interface{}, key string) string {
	if text, ok := values[key].(string); ok {
		return text
	}
	return ""
}

// modelDirReadiness 从模型目录的 build_meta.json 读取官方内核验收结论与层序结论。
//
// 打包下载路径可能拿不到 Python 的返回值（目录由前端直接指定），只能以落盘的
// build_meta.json 为凭据。该文件由 live2d_builder/pipeline.py 在构建收尾时写出，
// moc3.runtime_ready 即官方 Cubism Core 的实测结论；layer_order 是 FF-2
// 「18 层顺序契约」的测量结果（权威表 vs moc3 渲染层序）。
//
// 缺文件 / 缺字段一律按「未就绪」处理：宁可拒绝下载并说明原因，也不要发出一个
// 用户装进 Cubism / VTube Studio 才发现加载不了、或图层前后关系是错的包。
func modelDirReadiness(modelDir string) (bool, string) {
	raw, err := os.ReadFile(filepath.Join(modelDir, "build_meta.json"))
	if err != nil {
		return false, "模型目录缺少 build_meta.json，无法证明已通过官方内核验收"
	}
	var meta struct {
		Moc3       map[string]interface{} `json:"moc3"`
		LayerOrder map[string]interface{} `json:"layer_order"`
	}
	if err := json.Unmarshal(raw, &meta); err != nil {
		return false, "build_meta.json 解析失败: " + err.Error()
	}
	if ready, _ := meta.Moc3["runtime_ready"].(bool); !ready {
		if blocker := stringField(meta.Moc3, "moc3_blocker"); blocker != "" {
			return false, blocker
		}
		return false, "产物未经官方 Cubism Core 验收，不能视为可部署"
	}
	// 内核接受只说明「能加载」，不说明「图层前后关系是对的」（FF-2）。
	if issueCount, _ := meta.LayerOrder["issue_count"].(float64); issueCount > 0 {
		return false, firstLayerOrderIssue(meta.LayerOrder)
	}
	return true, ""
}

// firstLayerOrderIssue 取出第一条层序错位的说明，取不到时给一句可读兜底。
func firstLayerOrderIssue(layerOrder map[string]interface{}) string {
	if issues, ok := layerOrder["issues"].([]interface{}); ok {
		for _, raw := range issues {
			if issue, ok := raw.(map[string]interface{}); ok {
				if msg := stringField(issue, "message"); msg != "" {
					return msg
				}
			}
		}
	}
	return "图层顺序与 STANDARD_LAYER_ORDER 不一致（FF-2），产物层级关系不可信"
}

// resolveExportModelDir determines the on-disk model directory to zip.
//
// Precedence:
//  1. An explicit model_dir (resolved under Output.BaseDir, traversal-safe).
//  2. A fresh export via the Python bridge; its output_dir is used.
func (h *Handler) resolveExportModelDir(ctx context.Context, req models.ExportModelRequest) (string, error) {
	if req.ModelDir != "" {
		candidate := req.ModelDir
		if !filepath.IsAbs(candidate) {
			candidate = filepath.Join(h.cfg.Output.BaseDir, candidate)
		}
		candidate = filepath.Clean(candidate)
		if !isPathSafe(candidate, h.cfg.Output.BaseDir) {
			return "", fmt.Errorf("非法的模型目录")
		}
		info, err := os.Stat(candidate)
		if err != nil || !info.IsDir() {
			return "", fmt.Errorf("模型目录不存在: %s", req.ModelDir)
		}
		return candidate, nil
	}

	result, err := h.exportLive2DModelTracked(ctx, req.CharacterID, req.LayersDir, req.OutputDir)
	if err != nil {
		return "", err
	}
	inner := unwrapPythonResult(result)
	if d := stringField(inner, "output_dir"); d != "" {
		return d, nil
	}
	if d := stringField(inner, "model3_json"); d != "" {
		return filepath.Dir(d), nil
	}
	return "", fmt.Errorf("导出未产生模型目录")
}

// ExportPSD 导出 PSD 分层文件
func (h *Handler) ExportPSD(c *gin.Context) {
	var req models.PSDLayerRequest
	decoder := json.NewDecoder(c.Request.Body)
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	if req.LayersDir == "" && strings.TrimSpace(req.ImagePath) == "" {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "缺少 image_path 或 layers_dir"})
		return
	}
	result, err := h.createRequestedPSD(c.Request.Context(), req)
	if err != nil {
		switch {
		case errors.Is(err, services.ErrPathOutsideBase):
			c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		case errors.Is(err, services.ErrPythonTimeout):
			c.JSON(http.StatusGatewayTimeout, models.Response{Success: false, Error: err.Error()})
		default:
			h.serverError(c, "PSD导出", err)
		}
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "PSD导出成功", Data: result})
}

type trackingStartRequest struct {
	Source    string `json:"source"`
	CameraID  *int   `json:"camera_id"`
	VideoPath string `json:"video_path"`
	VideoLoop *bool  `json:"video_loop"`
}

var trackingVideoExtensions = map[string]bool{
	".mp4": true, ".mov": true, ".webm": true, ".mkv": true, ".avi": true,
}

// StartTracking 启动原生面捕。
//
// 输入源支持：
//   - camera（默认）：Rust/C++ face_tracker 实时摄像头，可传 camera_id；
//   - video：本地视频文件，由 Python/OpenCV worker 逐帧检测并输出相同协议。
//
// 如果所选输入源不可用，返回显式错误（不伪造成功）。
func (h *Handler) StartTracking(c *gin.Context) {
	// 配置级 kill-switch：native_tracker.enabled=false 时禁用面捕
	if !h.cfg.NativeTracker.Enabled {
		c.JSON(http.StatusNotImplemented, models.Response{
			Success: false,
			Error:   "原生面捕已在配置中禁用（native_tracker.enabled=false）",
		})
		return
	}

	var req trackingStartRequest
	if c.Request.Body != nil {
		decoder := json.NewDecoder(c.Request.Body)
		body := &req
		err := decoder.Decode(&body)
		if body == nil || (err != nil && !errors.Is(err, io.EOF)) ||
			(err == nil && !errors.Is(decoder.Decode(new(interface{})), io.EOF)) {
			c.JSON(http.StatusBadRequest, models.Response{
				Success: false,
				Error:   "面捕启动参数不是有效 JSON",
			})
			return
		}
	}

	source := strings.ToLower(strings.TrimSpace(req.Source))
	if source == "" {
		source = services.TrackingSourceCamera
	}
	opts := services.TrackingOptions{
		Source:    source,
		CameraID:  h.cfg.NativeTracker.CameraID,
		Width:     h.cfg.NativeTracker.Width,
		Height:    h.cfg.NativeTracker.Height,
		FPS:       h.cfg.NativeTracker.FPS,
		VideoPath: strings.TrimSpace(req.VideoPath),
		VideoLoop: true,
	}
	if req.CameraID != nil {
		opts.CameraID = *req.CameraID
	}
	if req.VideoLoop != nil {
		opts.VideoLoop = *req.VideoLoop
	}

	switch opts.Source {
	case services.TrackingSourceCamera:
		if opts.CameraID < 0 || opts.CameraID > 32 {
			c.JSON(http.StatusBadRequest, models.Response{
				Success: false,
				Error:   fmt.Sprintf("摄像头设备号超出范围：%d（允许 0–32）", opts.CameraID),
			})
			return
		}
		if !h.nativeBridge.IsAvailable() {
			c.JSON(http.StatusNotImplemented, models.Response{
				Success: false,
				Error:   "原生面捕未编译。请运行：cd native/face_tracker && cargo build --release",
				Data: map[string]interface{}{
					"backend":   "go",
					"available": false,
					"hint":      "cd native/face_tracker && cargo build --release",
				},
			})
			return
		}
	case services.TrackingSourceVideo:
		if opts.VideoPath == "" {
			c.JSON(http.StatusBadRequest, models.Response{
				Success: false,
				Error:   "视频文件面捕需要提供 video_path",
			})
			return
		}
		ext := strings.ToLower(filepath.Ext(opts.VideoPath))
		if !trackingVideoExtensions[ext] {
			c.JSON(http.StatusBadRequest, models.Response{
				Success: false,
				Error:   "视频文件仅支持 mp4 / mov / webm / mkv / avi",
			})
			return
		}
		info, err := os.Stat(opts.VideoPath)
		if err != nil || !info.Mode().IsRegular() {
			c.JSON(http.StatusBadRequest, models.Response{
				Success: false,
				Error:   fmt.Sprintf("视频文件不存在或不可读：%s", opts.VideoPath),
			})
			return
		}
		if abs, err := filepath.Abs(opts.VideoPath); err == nil {
			opts.VideoPath = abs
		}
		if !h.nativeBridge.VideoAvailable() {
			c.JSON(http.StatusNotImplemented, models.Response{
				Success: false,
				Error:   "视频面捕脚本缺失：需要 scripts/face_video_tracker.py 与本地 Python/OpenCV",
			})
			return
		}
	default:
		c.JSON(http.StatusBadRequest, models.Response{
			Success: false,
			Error:   fmt.Sprintf("不支持的输入源：%s（仅支持 camera / video）", opts.Source),
		})
		return
	}

	if h.nativeBridge.IsRunning() {
		if current := h.nativeBridge.ActiveSource(); current != "" && current != opts.Source {
			c.JSON(http.StatusConflict, models.Response{
				Success: false, Error: "请先停止当前面捕，再切换输入源",
			})
			return
		}
		c.JSON(http.StatusOK, models.Response{
			Success: true,
			Message: "面捕已在运行",
		})
		return
	}

	if err := h.nativeBridge.StartTracking(opts); err != nil {
		c.JSON(http.StatusInternalServerError, models.Response{
			Success: false,
			Error:   err.Error(),
		})
		return
	}

	data := map[string]interface{}{
		"source": opts.Source,
		"width":  opts.Width,
		"height": opts.Height,
		"fps":    opts.FPS,
	}
	if opts.Source == services.TrackingSourceVideo {
		data["video_path"] = opts.VideoPath
		data["video_loop"] = opts.VideoLoop
	} else {
		data["camera_id"] = opts.CameraID
	}
	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Message: "原生面捕已启动",
		Data:    data,
	})
}

// StopTracking 停止原生面捕。
func (h *Handler) StopTracking(c *gin.Context) {
	if !h.nativeBridge.IsRunning() {
		c.JSON(http.StatusOK, models.Response{
			Success: true,
			Message: "面捕未在运行",
		})
		return
	}

	if err := h.nativeBridge.StopTracking(); err != nil {
		c.JSON(http.StatusInternalServerError, models.Response{
			Success: false,
			Error:   err.Error(),
		})
		return
	}

	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Message: "面捕已停止",
	})
}

// TrackingStatus 返回面捕状态。
func (h *Handler) TrackingStatus(c *gin.Context) {
	c.JSON(http.StatusOK, models.Response{
		Success: true,
		Data: map[string]interface{}{
			"running":         h.nativeBridge.IsRunning(),
			"available":       h.nativeBridge.IsAvailable(),
			"video_available": h.nativeBridge.VideoAvailable(),
			"enabled":         h.cfg.NativeTracker.Enabled,
			"source":          "native",
			"input_source":    h.nativeBridge.ActiveSource(),
			"last_error":      h.nativeBridge.LastError(),
			"camera_id":       h.cfg.NativeTracker.CameraID,
			"smoothing":       h.cfg.NativeTracker.Smoothing,
			"deadzone":        h.cfg.NativeTracker.Deadzone,
		},
	})
}

// TrackingFrame 返回最新一帧原生面捕参数，供原生工作台轮询（无帧时 data 为 null）。
func (h *Handler) TrackingFrame(c *gin.Context) {
	frame, ok := h.nativeBridge.LatestFrame()
	if !ok {
		// A typed nil map serializes as JSON null despite Response.Data's omitempty.
		c.JSON(http.StatusOK, models.Response{Success: true, Data: frame})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: frame})
}

// ShutdownNativeBridge 彻底关闭面捕子进程（供 main.go 退出信号处理调用）。
func (h *Handler) ShutdownNativeBridge() {
	if h.cubismPreview != nil {
		h.cubismPreview.Close()
	}
	if h.production != nil {
		h.production.Close()
	}
	h.nativeBridge.Shutdown()
}

// DeployDesktop verifies model pixels, then waits for the native pet first frame.
func (h *Handler) DeployDesktop(c *gin.Context) {
	var req models.ExportModelRequest
	if err := c.ShouldBindJSON(&req); err != nil || req.ModelDir == "" {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Message: "需要提供真实导出模型的 model_dir"})
		return
	}
	result, err := h.pythonBridge.DeployDesktopModel(
		c.Request.Context(), req.ModelDir, h.petTrackingAttach(),
	)
	if err != nil {
		c.JSON(http.StatusUnprocessableEntity, models.Response{Success: false, Message: err.Error(), Data: map[string]interface{}{"deployed": false, "runtime_verified": false}})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "桌宠已完成真实模型验收并绘制首帧；桌面透明外观仍需视觉确认", Data: result})
}

// petTrackingAttach 返回桌宠参数源接入函数：把原生面捕的每帧参数以 JSON Lines
// 写进桌宠 stdin，让桌宠跟随真实表情与头部姿态。
//
// 面捕不可用（二进制缺失/配置禁用/无摄像头/启动失败）时静默降级——桌宠退回
// 自带待机动画；若本次部署启动了面捕，则桌宠退出时一并关闭，避免摄像头常亮。
func (h *Handler) petTrackingAttach() func(io.Writer) func() {
	if h.nativeBridge == nil {
		return nil
	}
	return func(stdin io.Writer) func() {
		if !h.nativeBridge.IsAvailable() {
			log.Printf("[deploy] 未找到原生面捕二进制，桌宠将使用自带待机动画")
			return func() {}
		}
		owned := !h.nativeBridge.IsRunning()
		if owned {
			opts := services.TrackingOptions{
				Source:   services.TrackingSourceCamera,
				CameraID: h.cfg.NativeTracker.CameraID,
				Width:    h.cfg.NativeTracker.Width,
				Height:   h.cfg.NativeTracker.Height,
				FPS:      h.cfg.NativeTracker.FPS,
			}
			if err := h.nativeBridge.StartTracking(opts); err != nil {
				log.Printf("[deploy] 原生面捕启动失败，桌宠将使用自带待机动画: %v", err)
				return func() {}
			}
		}
		encoder := json.NewEncoder(stdin)
		h.nativeBridge.SetFrameSink(func(params map[string]float64) {
			// 编码失败（桌宠已退出/管道关闭）无需处理：下一帧或拆除逻辑兜底。
			_ = encoder.Encode(map[string]interface{}{"live2d_params": params})
		})
		log.Printf("[deploy] 桌宠已接入原生面捕（本次启动=%v）", owned)
		return func() {
			h.nativeBridge.SetFrameSink(nil)
			if owned {
				_ = h.nativeBridge.StopTracking()
			}
		}
	}
}

func (h *Handler) DesktopStatus(c *gin.Context) {
	c.JSON(http.StatusOK, models.Response{Success: true, Data: services.DesktopDeploymentStatus()})
}

// WSProgress WebSocket 进度推送端点（/ws/progress 的兼容别名）。
func (h *Handler) WSProgress(c *gin.Context) {
	h.wsHub.HandleConnection(c)
}

// GetExpressions 端点已删除：它返回写死的 10 条表情，与当前加载的模型无关。
// 真表情来自产物自带的 exp3，由前端播放器从 model3.json 读（见
// web/lib/preview-runtime.tsx —— 那里本来就是「产物优先，内置表只兜底」）。

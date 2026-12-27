package main

import (
	"bufio"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"log"
	"net"
	"net/http"
	// 副作用导入：把 /debug/pprof/* 的 handler 注册到 http.DefaultServeMux。
	// 只有显式设置 LIVE2D_PPROF=1 且监听回环时，main 才会把这些路由转发给它。
	_ "net/http/pprof"
	"net/url"
	"os"
	"os/signal"
	"path"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/gin-contrib/gzip"
	"github.com/gin-gonic/gin"

	"live2d-api/config"
	"live2d-api/handlers"
	"live2d-api/models"
	"live2d-api/services"
	"live2d-api/webui"
)

func main() {
	// 命令行参数
	var (
		configPath     = flag.String("config", "", "配置文件路径")
		host           = flag.String("host", "", "服务器地址")
		port           = flag.Int("port", 0, "服务器端口")
		desktopManaged = flag.Bool("desktop-managed", false, "由桌面宿主管理生命周期与会话")
	)
	flag.Parse()

	var desktopToken string
	var desktopInput *bufio.Reader
	if *desktopManaged {
		if *port < 1 || *port > 65535 {
			log.Fatal("desktop-managed requires -port between 1 and 65535")
		}
		dist := webui.Dist()
		if dist == nil {
			log.Fatal("desktop-managed requires embedded webui")
		}
		if _, err := fs.Stat(dist, "studio.html"); err != nil {
			log.Fatal("desktop-managed requires embedded studio.html")
		}
		desktopInput = bufio.NewReader(os.Stdin)
		var err error
		desktopToken, err = readDesktopToken(desktopInput)
		if err != nil {
			log.Fatal(err)
		}
	}

	// 加载配置
	cfg, err := config.LoadConfig(*configPath)
	if err != nil {
		log.Fatalf("加载配置失败: %v", err)
	}

	// 桌面打包布局：发现 <res>/app/core/workflow.py 时，把解释器/源码/用户数据
	// 目录解析到安装资源目录与 %APPDATA%/文档（ADR-010）。开发源码树不触发。
	config.ApplyDesktopLayout(cfg, *configPath != "")

	// 设置页保存的非敏感项落在用户可写目录；把路径交给所有 Python 子进程，
	// 让「保存即生效」无需重启（每次生成都会重新读盘）。
	_ = os.Setenv("LIVE2D_SETTINGS_FILE", config.SettingsPath(cfg))

	// Go 侧日志落盘。桌面壳 spawn 后端时把 stdout/stderr 都接到 NUL
	// （desktop/src/lib.rs），handlers.serverError 记录的真实原因此前只写进
	// 无人读取的 stdout —— 安装版出故障时用户只能看到「服务暂不可用」。
	if logFile, err := setupBackendLog(cfg.LogsDir()); err != nil {
		log.Printf("[warn] 后端日志落盘失败（仅输出到 stderr）: %v", err)
	} else if logFile != nil {
		// 信号退出走 os.Exit，defer 不会执行；os.File 无缓冲，每次 Write 已落盘，
		// 这里的 Close 只是给测试与正常返回路径收尾。
		defer logFile.Close()
	}

	// 把可写数据根交给所有 Python 子进程。core/logger.py 与 core/secure_storage.py
	// 用它决定日志与保险库落在哪；不注入时它们退回 LIVE2D_PROJECT_ROOT，也就是
	// **安装目录** —— 装在 Program Files 下写不进去，卸载还会把诊断证据与密钥
	// 一起删掉。这里在进程级设一次，而不是在 8 个 exec 调用点各 append 一遍：
	// cmd.Env 未显式赋值时子进程继承父环境，显式赋值的那些也是从 os.Environ()
	// 起步，两条路都覆盖到；逐点拼接迟早漏一处（本仓库为这类漂移付过代价）。
	if cfg.DataDir != "" {
		applyDesktopProcessEnv(cfg.DataDir)
	}

	// 环境变量覆盖默认配置（部署场景，如 Docker/LAN）；命令行参数优先级最高。
	// LIVE2D_API_HOST 是 README 文档化的主变量，GO_API_HOST 为容器镜像的兼容变量。
	if envHost := hostFromEnv(os.Getenv); envHost != "" {
		cfg.Server.Host = envHost
	}

	// 命令行参数覆盖配置
	if *host != "" {
		cfg.Server.Host = *host
	}
	if *port != 0 {
		cfg.Server.Port = *port
	}
	if *desktopManaged {
		cfg.Server.Host = "127.0.0.1"
		cfg.Server.AllowedOrigins = []string{fmt.Sprintf("http://127.0.0.1:%d", *port)}
	}

	// 显式绑定到非回环地址意味着局域网/公网可达，而本服务无登录鉴权，
	// 必须在启动横幅里给出明确警告和收紧指引。
	if !isLoopbackHost(cfg.Server.Host) {
		log.Printf("[warn] 服务监听在 %s（非本机回环）：同一网络内的任何设备都可不经验证访问全部接口。"+
			"如仅本机使用，请设 LIVE2D_API_HOST=127.0.0.1；确需远程访问请配合防火墙与 LIVE2D_ALLOWED_HOSTS。",
			cfg.Server.Host)
	}

	// 设置最大并发数为 CPU 核心数的 2 倍
	runtime.GOMAXPROCS(runtime.NumCPU() * 2)

	// 确保输出目录存在
	os.MkdirAll(cfg.Output.BaseDir, 0755)

	// 设置 Gin 模式
	gin.SetMode(gin.ReleaseMode)

	// 创建路由
	r := gin.Default()
	if *desktopManaged {
		// Do not log request URLs: credentials must never enter access logs.
		r = gin.New()
		r.Use(gin.CustomRecoveryWithWriter(io.Discard, func(c *gin.Context, _ any) {
			c.AbortWithStatus(http.StatusInternalServerError)
		}))
	}

	// 不信任任何代理转发的客户端 IP 头（X-Forwarded-For / X-Real-IP）。
	// gin 默认信任所有来源，攻击者可伪造 XFF: 127.0.0.1 绕过限流的回环豁免。
	// 本服务直连客户端（桌面形态 / Docker 端口映射经 NAT 后 RemoteAddr 即真实 IP）。
	// 若未来部署在 nginx 等反向代理之后，应改为 r.SetTrustedProxies([]string{"<代理 CIDR>"})。
	if err := r.SetTrustedProxies(nil); err != nil {
		log.Printf("[warn] SetTrustedProxies 失败（忽略）: %v", err)
	}

	// ========== 安全中间件 ==========

	// Gzip 压缩中间件（提升响应速度）
	r.Use(gzip.Gzip(gzip.DefaultCompression))

	// 请求体大小限制中间件（按路由区分：JSON 默认 10MB；上传 25MB；
	// PSD 导入与 PNG 批量导入 500MB。全局统一 10MB 会让大文件上传必然失败）
	r.Use(func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(
			c.Writer, c.Request.Body, requestBodyLimit(cfg, c.Request.URL.Path),
		)
		c.Next()
	})

	// Host 白名单中间件（P2-2：防 DNS rebinding。浏览器对本地服务的 HTTP
	// 请求可被攻击者控制的域名借 DNS 重绑定直达，Origin/CORS 拦不住这种同源
	// 伪装；只接受本机回环主机名 + CORS 白名单来源的主机名 + 显式扩展）。
	allowedHosts := buildAllowedHosts(cfg.Server.AllowedOrigins, os.Getenv("LIVE2D_ALLOWED_HOSTS"))
	r.Use(allowedHostMiddleware(allowedHosts))

	// 跨站请求护栏（P3-2：本地服务 CSRF 防御）。multipart/urlencoded 表单
	// POST 是 CORS「简单请求」不触发预检，恶意网页可直接对 127.0.0.1 发起
	// 状态变更（Host 白名单拦不住，因为目标主机名本来就合法）。
	r.Use(crossSiteGuardMiddleware(cfg.Server.AllowedOrigins))

	// 请求超时中间件
	r.Use(func(c *gin.Context) {
		c.Request.Header.Set("Connection", "keep-alive")
		c.Next()
	})

	// 安全响应头中间件（提取为具名函数以便测试覆盖）
	r.Use(securityHeadersMiddleware())

	// 输入验证中间件 - 防止恶意请求
	r.Use(validateRequestMiddleware())

	// 速率限制中间件 - 防止API滥用
	r.Use(rateLimitMiddleware(cfg))

	// CORS 中间件
	// 白名单与跨站护栏共用同一条判定（originAllowed）：否则会出现「护栏放行了
	// 本机任意端口的开发前端，CORS 头却没回」——直连 API（NEXT_PUBLIC_API_URL）
	// 时浏览器仍然拦掉响应，表现为「请求成功但界面无数据」。
	corsAllowed := make(map[string]struct{}, len(cfg.Server.AllowedOrigins))
	for _, o := range cfg.Server.AllowedOrigins {
		corsAllowed[strings.TrimSuffix(strings.ToLower(strings.TrimSpace(o)), "/")] = struct{}{}
	}
	r.Use(func(c *gin.Context) {
		origin := c.Request.Header.Get("Origin")
		if origin != "" {
			// 严格白名单 + 同源 + 本机回环：其它来源不回 CORS 头（空列表也不等于
			// "放行所有"，否则任意站点都能携带凭据调用本服务）。
			if originAllowed(origin, corsAllowed, c.Request.Host) {
				c.Header("Access-Control-Allow-Origin", origin)
				c.Header("Vary", "Origin")
				c.Header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, PUT, DELETE")
				c.Header("Access-Control-Allow-Headers", "Content-Type, Authorization")
				c.Header("Access-Control-Expose-Headers", "X-Cubism-Renderer, X-Cubism-Pixel-Format, X-Cubism-Frame, X-Cubism-Render-Ms")
				c.Header("Access-Control-Allow-Credentials", "true")
			}
		}
		if c.Request.Method == "OPTIONS" {
			c.AbortWithStatus(http.StatusNoContent)
			return
		}
		c.Next()
	})

	// ========== 创建服务和处理器 ==========

	// 创建图像生成服务（带缓存）
	imageService := services.NewImageGenerator(cfg)
	cacheService := services.NewRequestCache(cfg.Cache)

	// 创建处理器
	h := handlers.NewHandler(cfg, imageService, cacheService)

	// ========== 注册路由 ==========
	setupRoutes(r, h)

	// ========== 启动服务器 ==========
	addr := fmt.Sprintf("%s:%d", cfg.Server.Host, cfg.Server.Port)

	// ========== 性能剖析（默认关闭，双重闸门） ==========
	//
	// pprof 会暴露堆分配明细、goroutine 栈（含实参与局部变量），是排障利器
	// 但也直接泄露运行信息，因此**绝不能默认开放**。这里要求两个条件同时满足：
	//   1. 显式设置 LIVE2D_PPROF=1；
	//   2. 服务只监听回环地址。
	// 只满足第 1 条时（例如有人照文档设了变量但把 host 改成 0.0.0.0），
	// 仍然不挂载并打警告 —— 免得把剖析接口暴露到局域网。
	if os.Getenv("LIVE2D_PPROF") == "1" {
		host := cfg.Server.Host
		if host == "127.0.0.1" || host == "localhost" || host == "::1" {
			// 用标准库 pprof：它把 handler 注册在 DefaultServeMux 上，
			// 这里整体转发过去，避免额外引入 gin-contrib/pprof 依赖。
			r.GET("/debug/pprof/*any", gin.WrapH(http.DefaultServeMux))
			r.POST("/debug/pprof/*any", gin.WrapH(http.DefaultServeMux))
			log.Printf("[info] pprof 已启用（仅回环）: http://%s/debug/pprof/", addr)
		} else {
			log.Printf("[warn] LIVE2D_PPROF=1 但监听在 %s（非回环），为安全起见不挂载 pprof", host)
		}
	}

	printServerInfo(cfg, addr)

	var handler http.Handler = r
	if *desktopManaged {
		handler = desktopManagedHandler(r, *port, desktopToken)
	}
	// 配置高性能 HTTP 服务器
	server := &http.Server{
		Addr:              addr,
		Handler:           handler,
		ReadHeaderTimeout: cfg.Server.ReadHeaderTimeout,
		ReadTimeout:       cfg.Server.ReadTimeout,
		WriteTimeout:      cfg.Server.WriteTimeout,
		IdleTimeout:       cfg.Server.IdleTimeout,
		MaxHeaderBytes:    cfg.Server.MaxHeaderBytes,
	}

	// v0.10.3: 绑定前探测端口，被占时给出中文友好提示而非直接崩。
	// 小白最容易做的事就是双击两次 exe —— 第二次撞端口，原实现 log.Fatalf
	// 直接退出且无任何可读提示。
	ln, err := net.Listen("tcp", addr)
	if err != nil {
		log.Fatalf(
			"端口 %s 已被占用或无法绑定。\n"+
				"可能原因：\n"+
				"  1. 程序已在运行（请检查任务栏/系统托盘）\n"+
				"  2. 其他程序占用了该端口\n"+
				"解决方法：\n"+
				"  • 关闭已运行的实例后重试\n"+
				"  • 或用 -config 指定其他端口\n"+
				"原始错误: %v", addr, err)
	}

	// 捕获退出信号（Ctrl+C / SIGTERM），优雅关闭面捕子进程，
	// 避免退出时 face_tracker.exe 残留并占用摄像头。
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, os.Interrupt, syscall.SIGTERM)
	if *desktopManaged {
		fmt.Fprintf(os.Stdout, "PYGMALION_READY:%d\n", *port)
		stdinClosed := make(chan struct{})
		shutdownDone := make(chan struct{})
		go func() {
			_, _ = io.Copy(io.Discard, desktopInput)
			close(stdinClosed)
		}()
		go func() {
			select {
			case <-sigCh:
			case <-stdinClosed:
			}
			shutdownDesktopServer(server, h.ShutdownNativeBridge)
			close(shutdownDone)
		}()
		defer func() {
			signal.Stop(sigCh)
			<-shutdownDone
		}()
	} else {
		go func() {
			<-sigCh
			log.Println("[main] 收到退出信号，正在关闭面捕子进程...")
			h.ShutdownNativeBridge()
			os.Exit(0)
		}()
	}

	if err := server.Serve(ln); err != nil && err != http.ErrServerClosed {
		log.Fatalf("服务器运行异常: %v", err)
	}
}

// backendLogMaxBytes 是单份 backend.log 的轮转阈值：超过就在启动时挪成
// backend.log.1，避免长期运行把用户数据目录撑大。
const backendLogMaxBytes = 8 << 20

// setupBackendLog 把 Go 侧日志（含 serverError 记录的真实原因、gin 访问日志）
// 同时写到 logs/backend.log 与 stderr，返回日志文件句柄供调用方收尾。
//
// 背景：桌面壳 spawn 后端时把 stdout/stderr 接到 NUL（desktop/src/lib.rs），
// 而 handlers.serverError 只把异常原文写日志、响应固定为「服务暂不可用，
// 请稍后重试」。结果安装版出故障时，唯一能定位根因的那行 log.Printf 被直接
// 丢弃 —— 内置 Python 缺 numpy 导致分层失败那次就是这样，用户拿到的只有
// 一句无从下手的提示。落盘后可在「设置 → 诊断」显示的 logs 目录里直接取证。
func setupBackendLog(logDir string) (*os.File, error) {
	if strings.TrimSpace(logDir) == "" {
		return nil, nil
	}
	if err := os.MkdirAll(logDir, 0o755); err != nil {
		return nil, err
	}
	logPath := filepath.Join(logDir, "backend.log")
	if info, err := os.Stat(logPath); err == nil && info.Size() >= backendLogMaxBytes {
		_ = os.Rename(logPath, logPath+".1")
	}
	f, err := os.OpenFile(logPath, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		return nil, err
	}
	w := io.MultiWriter(os.Stderr, f)
	log.SetOutput(w)
	gin.DefaultWriter = w
	gin.DefaultErrorWriter = w
	return f, nil
}

func setupRoutes(r *gin.Engine, h *handlers.Handler) {
	// API 路由组
	api := r.Group("/api")
	{
		// 基础
		api.GET("/health", h.HealthCheck)
		api.GET("/status", h.GetSystemStatus)
		api.GET("/diagnostics", h.GetDiagnostics)
		api.GET("/info", h.GetAPIInfo)
		// /api/models 与 /api/expressions 已删除：两者返回写死的内置示例清单
		// （SD 模型名 / 与当前模型无关的 10 条表情），新用户会误当成真实可选项。
		// 可下载的增强模型走 /api/models/optional，真表情由前端从产物 exp3 读。

		// 生成 & 导出
		api.POST("/generate", h.GenerateImage)
		api.POST("/generate/character", h.GenerateCharacter) // v0.10: 角色一致性生成
		api.GET("/generate/tasks", h.ListGenerationTasks)
		api.GET("/generate/tasks/:id", h.GetGenerationTask) // 生成任务恢复/轮询
		api.POST("/psd-plan", h.CreatePSDPlan)
		api.POST("/see-through", h.RunSeeThrough)
		api.POST("/export/live2d", h.ExportLive2D)
		api.POST("/export/psd", h.ExportPSD)
		h.RegisterArtworkRoutes(api)
		h.RegisterManualLayerRoutes(api)
		h.RegisterRigRoutes(api)
		h.RegisterProductionRoutes(api)
		h.RegisterCubismPreviewRoutes(api)
		api.POST("/deploy/desktop", h.DeployDesktop)
		api.GET("/deploy/desktop/status", h.DesktopStatus)

		// 角色管理 v0.10
		chars := api.Group("/characters")
		{
			chars.GET("", h.ListCharacters)
			chars.POST("", h.CreateCharacter)
			chars.GET("/:id", h.GetCharacter)
			chars.PUT("/:id", h.UpdateCharacter)
			chars.DELETE("/:id", h.DeleteCharacter)
			chars.POST("/:id/references", h.AddCharacterReference)
			chars.POST("/:id/embedding", h.RecomputeCharacterEmbedding)
		}

		// LLM 聊天 v0.10
		api.POST("/chat", h.Chat)
		api.POST("/chat/stream", h.ChatStream)

		// WebSocket v0.10
		api.GET("/ws", h.WSHandle)

		// 原生面捕（Rust face_tracker 子进程）
		api.POST("/tracking/start", h.StartTracking)
		api.POST("/tracking/stop", h.StopTracking)
		api.GET("/tracking/status", h.TrackingStatus)
		api.GET("/tracking/frame", h.TrackingFrame)
		api.GET("/tracking/face.task", h.FaceLandmarkerModel)

		// 跨页面流水线接力 v0.10.1：最近生成 / 真实分层 / 图片上传
		api.GET("/projects", h.ListProjects)
		api.POST("/projects", h.CreateProject)
		api.GET("/projects/:id", h.GetProject)
		api.PATCH("/projects/:id", h.UpdateProject)
		api.PUT("/projects/:id", h.UpdateProject)
		api.DELETE("/projects/:id", h.DeleteProject)

		api.GET("/generations", h.ListGenerations)
		api.POST("/generations", h.CreateGeneration)
		api.PATCH("/generations", h.UpdateGeneration)
		api.GET("/generations/latest", h.LatestGeneration)
		api.GET("/generations/models", h.ListExportedModels)
		// 作品回收站：先进回收站才能永久删除，永久删除必须 confirm=true。
		api.GET("/generations/trash", h.ListTrashedGenerations)
		api.POST("/generations/trash", h.TrashGeneration)
		api.POST("/generations/restore", h.RestoreGeneration)
		api.GET("/generations/purge-plan", h.PurgePlanGeneration)
		api.DELETE("/generations", h.PurgeGeneration)
		api.GET("/layers", h.ListLayers)
		api.PUT("/layers", h.UpdateLayers)
		api.POST("/segment", h.SegmentImage)
		api.POST("/upload", h.UploadImage)

		// 生成上游状态 + 外部素材导入 v0.10.1
		api.GET("/providers", h.ListImageProviders)
		// 设置页：非敏感项写 settings.json，API Key 写 Python 加密保险库
		api.GET("/settings", h.GetSettings)
		api.PUT("/settings", h.UpdateSettings)
		api.POST("/settings/test", h.TestProvider)
		api.GET("/gpu", h.GetGPUStatus)
		api.POST("/import/psd", h.ImportPSD)
		api.POST("/import/model", h.ImportCubismArchive)
		api.POST("/import/pngs", h.ImportPNGs)

		// 可选重模型按需下载：清单/状态、开始、取消（断点续传+SHA256）
		api.GET("/models/optional", h.ListOptionalModels)
		api.POST("/models/optional/download", h.StartOptionalModel)
		api.POST("/models/optional/cancel", h.CancelOptionalModel)

		// 可选重型能力按需下载（rembg/mediapipe/ASR/TTS/diffusion）
		api.GET("/capabilities", h.ListCapabilities)
		api.POST("/capabilities/download", h.DownloadCapability)
		api.GET("/capabilities/:group", h.CapabilityStatus)

		// 工具
		api.GET("/scripts", h.GetPythonScripts)
		api.GET("/cache/stats", h.GetCacheStats)
		api.POST("/cache/clear", h.ClearCache)
	}

	// 静态文件服务（带缓存，支持子目录：/output/layers_123/hair.png）
	r.GET("/output/*filepath", h.ServeOutput)

	// 桌面版：内嵌工作台静态站点（go:embed），UI 与 API 同源。
	// 未打包 UI 时退回原有行为（根路径返回 API 信息）。
	if dist := webui.Dist(); dist != nil {
		fileServer := http.FileServer(http.FS(dist))
		// 静态导出的路由约定：/preview → preview.html（无 trailingSlash）
		serveHTML := func(c *gin.Context, name string) bool {
			f, err := dist.Open(name)
			if err != nil {
				return false
			}
			data, readErr := fs.ReadFile(dist, name)
			f.Close()
			if readErr != nil {
				return false
			}
			// HTML 壳必须 no-cache：SPA 路由的 HTML 会随后端升级被替换，
			// 让浏览器缓存旧壳会导致「页面内容与路由不符」的幽灵状态
			c.Header("Cache-Control", "no-cache")
			c.Data(http.StatusOK, "text/html; charset=utf-8", data)
			return true
		}
		// 首次访问根路径时清空本站 HTTP 缓存： healed 老版本升级后残留的
		// 「路由→旧壳」缓存条目（旧壳无验证器，浏览器可能长期复用）。
		// 只在根响应上发一次，不影响 _next 资源的 immutable 缓存策略。
		rootHeal := func(c *gin.Context) {
			c.Header("Clear-Site-Data", `"cache"`)
			serveHTML(c, "index.html")
		}
		r.NoRoute(func(c *gin.Context) {
			p := c.Request.URL.Path
			// API / 输出 / WS 走 JSON 404，不吞进 SPA
			if strings.HasPrefix(p, "/api/") || strings.HasPrefix(p, "/output/") || strings.HasPrefix(p, "/ws") {
				c.JSON(http.StatusNotFound, models.Response{Success: false, Error: "接口不存在"})
				return
			}
			// 桌面版版本化资源前缀：/_next-<buildTs>/... → 内嵌 _next/...。
			// 每次构建 ts 变化，浏览器端旧资源 URL 全部失效，杜绝缓存错版。
			p = stripNextPrefix(p)
			clean := strings.Trim(p, "/")
			// 1) 命中真实静态文件（含 _next/assets 子路径）；带内容哈希的
			//    _next 资源可永久缓存，其余静态文件用 no-cache 保证及时更新
			if clean != "" {
				if f, err := dist.Open(clean); err == nil {
					stat, statErr := f.Stat()
					f.Close()
					if statErr == nil && !stat.IsDir() {
						if strings.HasPrefix(clean, "_next/static/") {
							c.Header("Cache-Control", "public, max-age=31536000, immutable")
						} else {
							c.Header("Cache-Control", "no-cache")
						}
						// 版本化前缀已在上面重写进 p；fileServer 按原始 URL 查找，
						// 因此克隆请求并改写路径后再交给它。
						req := c.Request.Clone(c.Request.Context())
						req.URL.Path = p
						fileServer.ServeHTTP(c.Writer, req)
						return
					}
				}
			}
			// 2) 静态导出路由约定：<route>.html；3) 目录 index.html；
			// 4) 动态路由：<dir>/[id].html（如 /characters/<id>）；
			// 5) 仅当路径像前端路由（无扩展名）时回退根 index.html —— 带扩展名的
			//    未知文件请求一律 404，避免把任意路径都吞成 200 HTML
			if clean != "" && serveHTML(c, clean+".html") {
				return
			}
			if serveHTML(c, strings.TrimSuffix(p, "/")+"/index.html") {
				return
			}
			if dir := path.Dir(clean); dir != "." && dir != "/" && serveHTML(c, dir+"/[id].html") {
				return
			}
			if clean == "" {
				rootHeal(c)
				return
			}
			if path.Ext(clean) == "" && serveHTML(c, "index.html") {
				return
			}
			c.JSON(http.StatusNotFound, models.Response{Success: false, Error: "资源不存在"})
		})
	} else {
		// 根路径
		r.GET("/", h.GetAPIInfo)
	}
}

// stripNextPrefix maps versioned asset URLs back onto the embedded _next/ tree.
//
// Accepted forms:
//
//	/_next-<ts>/static/...          → /_next/static/...
//	/_next-<ts>/_next/static/...    → /_next/static/...
//
// Stacked prefixes are stripped layer by layer. assetPrefix and the
// post-build versioning script once both applied, yielding
// /_next-<ts1>/_next-<ts2>/static/... which mapped to a missing directory and
// made every CSS/JS request 404 (the v0.10.8 unstyled-page bug).
func stripNextPrefix(p string) string {
	for strings.HasPrefix(p, "/_next-") {
		rest := p[len("/_next-"):]
		idx := strings.Index(rest, "/")
		if idx < 0 {
			break
		}
		rest = strings.TrimPrefix(rest[idx:], "/_next")
		p = "/_next" + rest
	}
	return p
}

func printServerInfo(cfg *config.Config, addr string) {
	separator := strings.Repeat("=", 80)
	fmt.Println("\n" + separator)
	fmt.Printf("║     🎨 Pygmalion Studio API %s (Go Edition)       ║\n", handlers.Version)
	fmt.Println("║     高性能优化版本 - 支持连接池、并发处理、请求缓存          ║")
	fmt.Println(separator)
	fmt.Printf("║  服务地址: http://%s\n", addr)
	if webui.Dist() != nil {
		fmt.Printf("║  💡 工作台: http://%s/  （桌面版 UI 已内嵌）\n", addr)
	}
	fmt.Printf("║  输出目录: %s\n", cfg.Output.BaseDir)
	fmt.Printf("║  Python:   %s\n", cfg.Python.PythonPath)
	fmt.Printf("║  最大并发: %d\n", runtime.NumCPU()*2)
	fmt.Printf("║  缓存大小: %dMB\n", cfg.Cache.MaxSizeMB)
	fmt.Println(separator)
	fmt.Println("║  API 端点:                                                   ║")
	fmt.Println("║    GET  /api/health      - 健康检查                         ║")
	fmt.Println("║    GET  /api/status      - 系统状态                         ║")
	fmt.Println("║    GET  /api/info        - API信息                          ║")
	fmt.Println("║    GET  /api/models      - 可用模型列表                     ║")
	fmt.Println("║    POST /api/generate    - 生成图片（支持缓存）              ║")
	fmt.Println("║    POST /api/psd-plan    - PSD分层规划                      ║")
	fmt.Println("║    POST /api/see-through - See-through工作流                ║")
	fmt.Println("║    GET  /api/scripts     - Python脚本列表                   ║")
	fmt.Println("║    GET  /api/cache/stats - 缓存统计                         ║")
	fmt.Println("║    POST /api/cache/clear - 清除缓存                         ║")
	fmt.Println("║    GET  /output/:file    - 获取输出文件                     ║")
	fmt.Println(separator)
	fmt.Println()
}

func contains(slice []string, item string) bool {
	for _, s := range slice {
		if s == item {
			return true
		}
	}
	return false
}

// ========== 安全中间件实现 ==========

// applyDesktopProcessEnv 在桌面布局下给整个进程设环境变量，所有 Python
// 子进程自动继承（cmd.Env 未赋值时继承父环境，显式赋值的也从 os.Environ()
// 起步）。只在 main 里调一次，不在各 exec 点逐处拼接。
func applyDesktopProcessEnv(dataDir string) {
	_ = os.Setenv("LIVE2D_DATA_DIR", dataDir)
	// 随包解释器不得把 __pycache__ 写回安装目录：实测安装版跑过一次后
	// app/core、app/drivers 下长出运行时字节码（装进 Program Files 时静默
	// 失败，可写盘上则污染安装目录、卸载留垃圾）。PYTHONPYCACHEPREFIX 把
	// 缓存重定向到用户可写目录，保留 import 加速。嵌入式 ._pth 虽是
	// isolated 模式（PYTHONPATH 被忽略），实测该变量与
	// PYTHONDONTWRITEBYTECODE 仍然生效；sitecustomize 里另有同语义兜底。
	_ = os.Setenv("PYTHONPYCACHEPREFIX", filepath.Join(dataDir, "pycache"))
}

// hostFromEnv 解析监听地址的环境变量覆盖。LIVE2D_API_HOST 优先（文档化
// 主变量），GO_API_HOST 为容器镜像历史兼容变量；均未设置时返回空串，
// 调用方继续使用配置文件/默认值。
func hostFromEnv(getenv func(string) string) string {
	if v := strings.TrimSpace(getenv("LIVE2D_API_HOST")); v != "" {
		return v
	}
	return strings.TrimSpace(getenv("GO_API_HOST"))
}

// isLoopbackHost 判断绑定地址是否仅本机可达。主机名 localhost 同样按
// 回环对待；0.0.0.0、::、局域网 IP 等一律视为对外暴露。
func isLoopbackHost(host string) bool {
	host = strings.TrimSpace(host)
	// 注意空串不算回环：Go 对空主机名的 ":port" 会绑定到所有接口。
	if host == "localhost" {
		return true
	}
	if host == "" {
		return false
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}

// canonicalHostname 把 Host 头归一化为可比较的小写无端口主机名：
// "localhost:8080"→"localhost"、"[::1]:8080"→"::1"、去掉根域尾点。
func canonicalHostname(rawHost string) string {
	h := strings.ToLower(strings.TrimSpace(rawHost))
	if h == "" {
		return ""
	}
	// 优先用标准库剥离端口（同时处理 "host:port" 与 "[v6]:port"）
	if host, _, err := net.SplitHostPort(h); err == nil {
		h = host
	}
	h = strings.TrimPrefix(h, "[")
	h = strings.TrimSuffix(h, "]")
	return strings.TrimSuffix(h, ".")
}

// buildAllowedHosts 汇总允许的 HTTP Host 集合：
//  1. 本机回环主机名（桌面/Tauri/本机 curl）；
//  2. CORS 白名单各 Origin 的主机名（部署在自定义域名后同源访问天然合法）；
//  3. LIVE2D_ALLOWED_HOSTS 逗号分隔的显式扩展（局域网 IP/域名）。
func buildAllowedHosts(allowedOrigins []string, extraCSV string) map[string]struct{} {
	hosts := map[string]struct{}{
		"localhost": {}, "127.0.0.1": {}, "::1": {},
	}
	add := func(h string) {
		h = canonicalHostname(h)
		if h != "" && h != "*" {
			hosts[h] = struct{}{}
		}
	}
	for _, origin := range allowedOrigins {
		if u, err := url.Parse(strings.TrimSpace(origin)); err == nil && u.Host != "" {
			add(u.Hostname())
		}
	}
	for _, h := range strings.Split(extraCSV, ",") {
		add(h)
	}
	return hosts
}

// allowedHostMiddleware 在所有路由（含 WebSocket 升级）前校验 Host 头。
// 空 Host（畸形/HTTP/1.0 探测）与不在白名单的主机名一律 400：此时还未
// 执行业务逻辑，DNS rebinding 拿不到任何响应体。
func allowedHostMiddleware(allowed map[string]struct{}) gin.HandlerFunc {
	return func(c *gin.Context) {
		host := canonicalHostname(c.Request.Host)
		if host == "" {
			c.AbortWithStatusJSON(http.StatusBadRequest, gin.H{"error": "缺少合法的 Host 头"})
			return
		}
		if _, ok := allowed[host]; !ok {
			c.AbortWithStatusJSON(http.StatusBadRequest, gin.H{"error": "非法的 Host 来源"})
			return
		}
		c.Next()
	}
}

// securityCSP 是桌面/内嵌 UI 的内容安全策略。
//
// 面捕（MediaPipe FaceLandmarker WASM）的资源需求：
//   - script-src 'unsafe-eval'：WASM 运行时与 vision_wasm_internal.js 的动态求值；
//   - connect-src 放行 jsdelivr（WASM CDN 回退）与 googleapis（模型 CDN 回退）：
//     本地 vendor 缺失时浏览器端面捕不会全功能失效；
//   - img-src/media-src blob:：摄像头帧经 createObjectURL 后是 blob: URL；
//   - frame-ancestors 'none'：防嵌入（与 _headers 部署侧保持一致）。
//
// worker-src 必须单独列，不能靠 script-src 带过去：worker-src 未设时浏览器
// 回退到 script-src，而 script-src 里没有 blob:（也不该为渲染器把它加进去，
// 那等于允许任意 blob 脚本当页面脚本跑），于是 Pixi 渲染器创建的 blob worker
// 被拦，内嵌 UI 的 Live2D 预览彻底不出几何
// （0 FPS / 三角面 0 / 「网格几何 缺失」，且 model3.json 之后不再有 .moc3 请求）。
// 该缺陷只在 Go 内嵌 UI 下出现——dev 与 standalone 走 Next，不发这个头。
// 放宽只给 worker-src，script-src 保持不含 blob:。
const securityCSP = "default-src 'self'; " +
	"script-src 'self' 'unsafe-inline' 'unsafe-eval'; " +
	"worker-src 'self' blob:; " +
	"style-src 'self' 'unsafe-inline'; " +
	"img-src 'self' data: blob:; " +
	"media-src 'self' blob:; " +
	"connect-src 'self' https://cdn.jsdelivr.net https://storage.googleapis.com; " +
	"font-src 'self'; " +
	"frame-ancestors 'none'; " +
	"base-uri 'self'"

// securityPermissionsPolicy 锁定浏览器端能力面。
//
// Same-origin camera and microphone still require explicit browser permission.
// Both are used by opt-in local tracking and lip synchronization.
const securityPermissionsPolicy = "camera=(self), microphone=(self), geolocation=()"

// securityHeadersMiddleware 设置统一安全响应头（桌面版与内嵌 UI 共用）。
func securityHeadersMiddleware() gin.HandlerFunc {
	return func(c *gin.Context) {
		c.Header("X-Content-Type-Options", "nosniff")
		c.Header("X-Frame-Options", "DENY")
		c.Header("X-XSS-Protection", "1; mode=block")
		c.Header("Referrer-Policy", "strict-origin-when-cross-origin")
		c.Header("Content-Security-Policy", securityCSP)
		c.Header("Permissions-Policy", securityPermissionsPolicy)
		c.Header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
		c.Next()
	}
}

// requestBodyLimit 按路由返回请求体字节上限。
// 默认 JSON 接口用配置的 10MB；multipart 上传按业务承诺放宽：
// 单图上传 25MB，PSD 与 PNG 批量导入 500MB（批量另有聚合总量校验）。
func requestBodyLimit(cfg *config.Config, urlPath string) int64 {
	switch {
	case strings.HasSuffix(urlPath, "/import/model"):
		return 129 << 20
	case strings.HasSuffix(urlPath, "/import/psd"), strings.HasSuffix(urlPath, "/import/pngs"):
		return 500 << 20
	case strings.HasSuffix(urlPath, "/upload"):
		return 25 << 20
	default:
		return cfg.Server.MaxRequestBodySize
	}
}

// isSafeHTTPMethod 按 RFC 9110 判定安全方法（只读/元数据，不改变服务状态）。
func isSafeHTTPMethod(method string) bool {
	switch method {
	case http.MethodGet, http.MethodHead, http.MethodOptions, http.MethodTrace:
		return true
	default:
		return false
	}
}

// effectivePort 返回 host:port 中显式端口；缺省时按 scheme 补 80/443，
// 使 "http://127.0.0.1" 与 Host "127.0.0.1:80" 视为同源。
func effectivePort(hostPort, scheme string) string {
	if _, p, err := net.SplitHostPort(hostPort); err == nil && p != "" {
		return p
	}
	if strings.EqualFold(scheme, "https") {
		return "443"
	}
	return "80"
}

// originAllowed 判定请求来源是否合法：
//  1. 精确命中 CORS 白名单（部署在自定义域名后显式登记的来源）；
//  2. 与被请求 Host 完全同源（主机名 + 端口一致，覆盖 Go 托管前端/Tauri）；
//  3. 本机回环来源任意端口 —— 前端在局域网/本机换端口跑（3000 被占用、
//     多实例并行开发）时必须照常可写。
//
// 第 3 条为什么安全：Origin 由浏览器设置，恶意站点拿不到 `http://127.0.0.1:*`
// 这个来源；而**本机**另一个进程本来就能不带 Origin 直接调 API（curl），
// 放行回环 Origin 不构成新的攻击面。同时还要求请求 Host 本身是回环，
// 服务被显式绑到局域网地址时这条不生效（此时只有同源/白名单可用）。
//
// 注意：Chrome 对**同源 POST 也会带 Origin**（不是只有跨站才带），所以
// 早先「同源请求不带 Origin，走 rewrites 不受影响」的假设不成立 —— 这正是
// 开发端口一换就 403 的根因。
func originAllowed(origin string, allowedExact map[string]struct{}, requestHost string) bool {
	o := strings.ToLower(strings.TrimSpace(origin))
	if o == "" {
		return false
	}
	if _, ok := allowedExact[o]; ok {
		return true
	}
	u, err := url.Parse(o)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
		return false
	}
	if canonicalHostname(u.Host) == canonicalHostname(requestHost) &&
		effectivePort(u.Host, u.Scheme) == effectivePort(requestHost, u.Scheme) {
		return true
	}
	return isLoopbackHost(canonicalHostname(u.Host)) &&
		isLoopbackHost(canonicalHostname(requestHost))
}

// crossSiteGuardMiddleware 拦截针对本地无鉴权服务的跨站状态变更请求。
// 规则（仅作用于非安全方法；OPTIONS 预检交给 CORS 中间件）：
//   - 带 Origin 且非白名单/非同源/非回环 → 403（Chrome/Firefox/Safari 的同源 POST
//     也会带 Origin，所以这里必须把「本机任意端口的开发前端」算作合法来源）；
//   - Fetch Metadata 显示 cross-site → 403（覆盖无 Origin 的旧浏览器路径）；
//   - 完全无 Origin/Sec-Fetch-Site（curl、脚本、Tauri 原生调用）放行——
//     CSRF 的威胁模型是浏览器环境，非浏览器客户端不受其约束。
func crossSiteGuardMiddleware(allowedOrigins []string) gin.HandlerFunc {
	allowedExact := make(map[string]struct{}, len(allowedOrigins))
	for _, o := range allowedOrigins {
		allowedExact[strings.TrimSuffix(strings.ToLower(strings.TrimSpace(o)), "/")] = struct{}{}
	}
	return func(c *gin.Context) {
		if isSafeHTTPMethod(c.Request.Method) {
			c.Next()
			return
		}
		if origin := c.Request.Header.Get("Origin"); origin != "" {
			if !originAllowed(origin, allowedExact, c.Request.Host) {
				c.AbortWithStatusJSON(http.StatusForbidden, gin.H{"error": "非法的请求来源"})
				return
			}
		} else if c.Request.Header.Get("Sec-Fetch-Site") == "cross-site" {
			c.AbortWithStatusJSON(http.StatusForbidden, gin.H{"error": "拒绝跨站请求"})
			return
		}
		c.Next()
	}
}

// validateRequestMiddleware 输入验证中间件
func validateRequestMiddleware() gin.HandlerFunc {
	return func(c *gin.Context) {
		// 验证Content-Type
		if c.Request.Method == "POST" || c.Request.Method == "PUT" {
			contentType := c.ContentType()
			if contentType != "application/json" && contentType != "multipart/form-data" {
				c.AbortWithStatusJSON(http.StatusBadRequest, gin.H{
					"error": "Content-Type必须是application/json或multipart/form-data",
				})
				return
			}
		}

		// 验证请求路径 - 防止路径遍历
		requestPath := c.Request.URL.Path
		if strings.Contains(requestPath, "..") || strings.Contains(requestPath, "//") {
			c.AbortWithStatusJSON(http.StatusBadRequest, gin.H{
				"error": "非法的请求路径",
			})
			return
		}

		// 验证User-Agent - 防止简单的爬虫
		userAgent := c.Request.UserAgent()
		if userAgent == "" && c.Request.Method != "OPTIONS" {
			c.AbortWithStatusJSON(http.StatusBadRequest, gin.H{
				"error": "缺少User-Agent头",
			})
			return
		}

		// Windows 工具（PowerShell 的 Set-Content -Encoding UTF8、记事本另存
		// UTF-8）会给 JSON 加 UTF-8 BOM。Go 的 encoding/json 不认 BOM，会直接
		// 报 "invalid character '\ufeff' looking for beginning of value" —— 用户
		// 只看到「参数错误」，看不出是编码问题。这里在解析前剥掉 3 字节 BOM；
		// 只处理 application/json，multipart 上传与 WS 升级的 body 一律不动。
		if c.ContentType() == "application/json" && c.Request.Body != nil {
			reader := bufio.NewReader(c.Request.Body)
			if head, _ := reader.Peek(3); len(head) == 3 &&
				head[0] == 0xEF && head[1] == 0xBB && head[2] == 0xBF {
				_, _ = reader.Discard(3)
			}
			c.Request.Body = io.NopCloser(reader)
		}

		c.Next()
	}
}

// rateLimitMiddleware 速率限制中间件
func rateLimitMiddleware(cfg *config.Config) gin.HandlerFunc {
	type clientInfo struct {
		count     int
		resetTime time.Time
	}
	// mu 保护 clients：清理 goroutine 的遍历/删除与请求 goroutine 的读写
	// 必须互斥，否则 Go runtime 检测到并发 map 读写会 fatal error 终止整个进程。
	var mu sync.Mutex
	clients := make(map[string]*clientInfo)

	// 清理过期客户端的goroutine
	go func() {
		ticker := time.NewTicker(1 * time.Minute)
		defer ticker.Stop()
		for range ticker.C {
			now := time.Now()
			mu.Lock()
			for ip, info := range clients {
				if now.After(info.resetTime) {
					delete(clients, ip)
				}
			}
			mu.Unlock()
		}
	}()

	return func(c *gin.Context) {
		// 本机回环访问不限流：桌面形态下 UI 与服务同机，健康轮询 +
		// 用户操作很容易触顶，限流只会误伤本地功能；远程访问仍按
		// 60 req/min 限流。
		if ip := c.ClientIP(); ip == "127.0.0.1" || ip == "::1" || ip == "localhost" {
			c.Next()
			return
		}

		// 获取客户端IP
		clientIP := c.ClientIP()

		now := time.Now()
		mu.Lock()
		info, exists := clients[clientIP]

		if !exists || now.After(info.resetTime) {
			// 新客户端或已过期，重置计数
			clients[clientIP] = &clientInfo{
				count:     1,
				resetTime: now.Add(1 * time.Minute),
			}
			mu.Unlock()
			c.Next()
			return
		}

		// 检查是否超过限制（每分钟60请求）
		if info.count >= 60 {
			retryAfter := int(info.resetTime.Sub(now).Seconds())
			mu.Unlock()
			c.AbortWithStatusJSON(http.StatusTooManyRequests, gin.H{
				"error":       "请求过于频繁，请稍后再试",
				"retry_after": retryAfter,
			})
			return
		}

		info.count++
		mu.Unlock()
		c.Next()
	}
}

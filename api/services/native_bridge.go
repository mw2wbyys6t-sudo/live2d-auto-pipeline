package services

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"maps"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"live2d-api/config"
	"live2d-api/models"
)

const (
	// TrackingSourceCamera 表示摄像头实时面捕（Rust/C++ face_tracker）。
	TrackingSourceCamera = "camera"
	// TrackingSourceVideo 表示本地视频文件面捕（Python/OpenCV worker）。
	TrackingSourceVideo = "video"
	// latestFrameMaxAge 防止停止或丢脸后把最后一帧永久当作实时帧轮询。
	latestFrameMaxAge = time.Second
)

// TrackingOptions 是原生工作台传给面捕子进程的输入参数。
type TrackingOptions struct {
	Source    string
	CameraID  int
	Width     int
	Height    int
	FPS       int
	VideoPath string
	VideoLoop bool
}

func normalizeTrackingOptions(opts TrackingOptions) TrackingOptions {
	if opts.Source == "" {
		opts.Source = TrackingSourceCamera
	}
	opts.Source = strings.ToLower(strings.TrimSpace(opts.Source))
	if opts.Width <= 0 {
		opts.Width = 640
	}
	if opts.Height <= 0 {
		opts.Height = 480
	}
	if opts.FPS <= 0 {
		opts.FPS = 30
	}
	opts.VideoPath = strings.TrimSpace(opts.VideoPath)
	return opts
}

func trackingStartCommand(opts TrackingOptions) map[string]interface{} {
	return map[string]interface{}{
		"cmd":       "start",
		"camera_id": opts.CameraID,
		"width":     opts.Width,
		"height":    opts.Height,
		"fps":       opts.FPS,
	}
}

func videoWorkerArgs(script string, opts TrackingOptions) []string {
	args := []string{
		"-u", "-B", script,
		"--video", opts.VideoPath,
		"--width", strconv.Itoa(opts.Width),
		"--height", strconv.Itoa(opts.Height),
		"--fps", strconv.Itoa(opts.FPS),
	}
	if opts.VideoLoop {
		args = append(args, "--loop")
	}
	return args
}

// NativeBridge 管理 Rust face_tracker 子进程。
//
// 生命周期：StartTracking() → spawn 进程 + 发送 start 命令 →
// 后台 goroutine 持续读 stdout → 每帧经 WS Hub 推送 →
// StopTracking() → 发送 stop → Shutdown() → 发送 quit + 杀进程。
type NativeBridge struct {
	cfg     *config.Config
	hub     *WSHub
	mu      sync.Mutex
	cmd     *exec.Cmd
	stdin   io.WriteCloser
	running atomic.Bool
	// frameSink 是每帧参数回调（桌宠 stdin 管道消费）。在 readLoop goroutine
	// 上同步调用，必须立即返回；同一时刻只支持一个消费者。
	sinkMu    sync.RWMutex
	frameSink func(params map[string]float64)
	// latestFrame keeps the newest parsed tracking frame for local polling
	// clients (native workbench); cleared on stop/shutdown.
	frameMu       sync.RWMutex
	latestFrame   map[string]interface{}
	latestFrameAt time.Time
	// source 记录当前运行中的输入源（camera/video），供状态接口与排障使用。
	source atomic.Value
	// lastError 记录子进程上报的最近错误，供状态接口与前端提示。
	lastError atomic.Value
}

// LatestFrame returns a copy of the newest native tracking frame, if any.
func (nb *NativeBridge) LatestFrame() (map[string]interface{}, bool) {
	nb.frameMu.RLock()
	defer nb.frameMu.RUnlock()
	if nb.latestFrame == nil || nb.latestFrameAt.IsZero() || time.Since(nb.latestFrameAt) > latestFrameMaxAge {
		return nil, false
	}
	copied := make(map[string]interface{}, len(nb.latestFrame))
	for key, value := range nb.latestFrame {
		if numbers, ok := value.(map[string]float64); ok {
			copied[key] = maps.Clone(numbers)
		} else {
			copied[key] = value
		}
	}
	return copied, true
}

func (nb *NativeBridge) setLatestFrame(frame map[string]interface{}) {
	nb.frameMu.Lock()
	if frame == nil {
		nb.latestFrame = nil
		nb.latestFrameAt = time.Time{}
	} else {
		nb.latestFrame = frame
		nb.latestFrameAt = time.Now()
	}
	nb.frameMu.Unlock()
}

// ActiveSource 返回当前或最近一次使用的输入源（camera/video），未运行时为空。
func (nb *NativeBridge) ActiveSource() string {
	if nb == nil {
		return ""
	}
	if value, ok := nb.source.Load().(string); ok {
		return value
	}
	return ""
}

// LastError 返回最近一次面捕子进程错误消息。
func (nb *NativeBridge) LastError() string {
	if nb == nil {
		return ""
	}
	if value, ok := nb.lastError.Load().(string); ok {
		return value
	}
	return ""
}

// VideoAvailable 检查视频面捕所需脚本是否存在（不要求 face_tracker 二进制）。
func (nb *NativeBridge) VideoAvailable() bool {
	if nb == nil || nb.cfg == nil {
		return false
	}
	script := filepath.Join(nb.cfg.Python.ScriptsDir, "scripts", "face_video_tracker.py")
	info, err := os.Stat(script)
	return err == nil && !info.IsDir()
}

// NewNativeBridge 创建原生面捕桥接服务。
func NewNativeBridge(cfg *config.Config, hub *WSHub) *NativeBridge {
	return &NativeBridge{cfg: cfg, hub: hub}
}

// FindBinary 查找 face_tracker 可执行文件。
// 搜索顺序：配置路径 → 开发构建目录 → 生产部署目录。
func (nb *NativeBridge) FindBinary() string {
	if nb == nil || nb.cfg == nil {
		return ""
	}
	// 1. 配置指定的路径
	if p := nb.cfg.NativeTracker.BinaryPath; p != "" {
		if _, err := os.Stat(p); err == nil {
			return p
		}
	}

	exeName := "face_tracker"
	if runtime.GOOS == "windows" {
		exeName = "face_tracker.exe"
	}

	// 2. 开发模式（首选 C++ 版）：项目根/native/face_tracker_cpp/build/
	cppPath := filepath.Join(nb.cfg.Python.ScriptsDir, "native", "face_tracker_cpp", "build", exeName)
	if _, err := os.Stat(cppPath); err == nil {
		return cppPath
	}

	// 3. 开发模式（Rust 版回退）：项目根/native/face_tracker/target/release/
	devPath := filepath.Join(nb.cfg.Python.ScriptsDir, "native", "face_tracker", "target", "release", exeName)
	if _, err := os.Stat(devPath); err == nil {
		return devPath
	}

	// 4. 生产模式：与 Go 二进制同目录
	if exe, err := os.Executable(); err == nil {
		exeDir := filepath.Dir(exe)
		prodPath := filepath.Join(exeDir, exeName)
		if _, err := os.Stat(prodPath); err == nil {
			return prodPath
		}
	}

	return ""
}

// IsAvailable 检查面捕二进制是否可用。
func (nb *NativeBridge) IsAvailable() bool {
	return nb.FindBinary() != ""
}

// IsRunning 返回面捕是否正在运行。
func (nb *NativeBridge) IsRunning() bool {
	return nb.running.Load()
}

// SetFrameSink 注册每帧参数回调（传 nil 取消）。回调只在检测到人脸时触发，
// 无人脸时不回调，让消费者（如桌宠）自行回落到待机动画。
func (nb *NativeBridge) SetFrameSink(fn func(params map[string]float64)) {
	nb.sinkMu.Lock()
	nb.frameSink = fn
	nb.sinkMu.Unlock()
}

// emitFrame 把一帧参数分发给已注册的消费者。
func (nb *NativeBridge) emitFrame(params map[string]float64) {
	nb.sinkMu.RLock()
	fn := nb.frameSink
	nb.sinkMu.RUnlock()
	if fn != nil {
		fn(params)
	}
}

// StartTracking 启动面捕子进程（摄像头或本地视频文件）。
func (nb *NativeBridge) StartTracking(opts TrackingOptions) error {
	nb.mu.Lock()
	defer nb.mu.Unlock()

	opts = normalizeTrackingOptions(opts)
	if nb.running.Load() {
		return fmt.Errorf("面捕已在运行")
	}

	var cmd *exec.Cmd
	switch opts.Source {
	case TrackingSourceCamera:
		binary := nb.FindBinary()
		if binary == "" {
			return fmt.Errorf("未找到 face_tracker 二进制文件，请先编译：native/face_tracker_cpp/build.bat（或 cd native/face_tracker && cargo build --release）")
		}
		cmd = exec.Command(binary)
	case TrackingSourceVideo:
		if nb.cfg == nil {
			return fmt.Errorf("后端配置不可用，无法启动视频面捕")
		}
		if opts.VideoPath == "" {
			return fmt.Errorf("视频面捕缺少视频文件路径")
		}
		script := filepath.Join(nb.cfg.Python.ScriptsDir, "scripts", "face_video_tracker.py")
		if info, err := os.Stat(script); err != nil || info.IsDir() {
			return fmt.Errorf("未找到视频面捕脚本：%s", script)
		}
		python := strings.TrimSpace(nb.cfg.Python.PythonPath)
		if python == "" {
			if runtime.GOOS == "windows" {
				python = "python"
			} else {
				python = "python3"
			}
		}
		cmd = exec.Command(python, videoWorkerArgs(script, opts)...)
	default:
		return fmt.Errorf("不支持的输入源：%s", opts.Source)
	}
	// Use the same hidden child-process policy as the existing inference workers.
	configurePythonProcess(cmd)
	cmd.Stderr = os.Stderr // 面捕的调试日志走 stderr，不污染 stdout 协议

	stdin, err := cmd.StdinPipe()
	if err != nil {
		return fmt.Errorf("创建 stdin 管道失败: %v", err)
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		stdin.Close()
		return fmt.Errorf("创建 stdout 管道失败: %v", err)
	}

	if err := cmd.Start(); err != nil {
		stdin.Close()
		stdout.Close()
		return fmt.Errorf("启动面捕进程失败: %v", err)
	}

	nb.cmd = cmd
	nb.stdin = stdin
	nb.running.Store(true)
	nb.source.Store(opts.Source)
	nb.lastError.Store("")
	nb.setLatestFrame(nil)

	log.Printf("[native_bridge] 面捕进程已启动 (pid=%d, source=%s)", cmd.Process.Pid, opts.Source)

	// 启动 stdout 读取循环
	go nb.readSession(cmd, stdout)

	if opts.Source == TrackingSourceVideo {
		// 视频 worker 通过命令行参数启动，无需发送 start 命令。
		return nil
	}

	// 发送 start 命令
	if err := nb.sendCommand(trackingStartCommand(opts)); err != nil {
		nb.shutdownLocked()
		return err
	}
	return nil
}

// StopTracking 停止面捕并回收子进程。
//
// 采用「终止进程」而不是「发送 stop 命令」是有意为之：nokhwa 0.10 的 Windows
// 后端 stop_stream() 只重置内部状态，并不释放 Media Foundation 的 source
// reader，再次 open_stream() 会因硬件 MFT 未释放而失败（0xC00D3704）；而它的
// Drop 又在释放 COM 对象之前就调用 MFShutdown()，直接析构会触发访问冲突。
// 终止进程由 OS 释放摄像头，下次启动开一个全新进程，两端的资源都干净。
func (nb *NativeBridge) StopTracking() error {
	nb.mu.Lock()
	defer nb.mu.Unlock()

	if !nb.running.Load() && nb.cmd == nil {
		nb.setLatestFrame(nil)
		return nil
	}
	nb.shutdownLocked()
	return nil
}

// Shutdown 彻底关闭面捕子进程（供进程退出时的信号处理调用）。
func (nb *NativeBridge) Shutdown() {
	nb.mu.Lock()
	defer nb.mu.Unlock()
	nb.shutdownLocked()
}

// shutdownLocked 关闭子进程并释放资源；调用方必须已持有 nb.mu。
func (nb *NativeBridge) shutdownLocked() {
	nb.running.Store(false)
	nb.source.Store("")
	nb.setLatestFrame(nil)
	if nb.stdin != nil {
		// 尽力让子进程优雅退出（失败无妨，随后 Kill 兜底）
		_ = nb.sendCommand(map[string]interface{}{"cmd": "quit"})
		nb.stdin.Close()
		nb.stdin = nil
	}

	if nb.cmd != nil && nb.cmd.Process != nil {
		nb.cmd.Process.Kill()
		nb.cmd.Wait()
	}
	nb.cmd = nil
	log.Printf("[native_bridge] 面捕进程已关闭")
}

// sendCommand 通过 stdin 发送 JSON 命令。
func (nb *NativeBridge) sendCommand(cmd map[string]interface{}) error {
	if nb.stdin == nil {
		return fmt.Errorf("面捕进程未运行")
	}
	data, err := json.Marshal(cmd)
	if err != nil {
		return fmt.Errorf("序列化命令失败: %v", err)
	}
	data = append(data, '\n')
	_, err = nb.stdin.Write(data)
	return err
}

// readLoop 也用于离线读取没有关联子进程的协议样本。
func (nb *NativeBridge) readLoop(stdout io.Reader) {
	nb.readSession(nil, stdout)
}

// stdout 的归属必须和当前进程一致。旧进程退出时不能清除下一次面捕的状态。
func (nb *NativeBridge) readSession(owner *exec.Cmd, stdout io.Reader) {
	scanner := bufio.NewScanner(stdout)
	// 面捕帧可能包含较大的 blendshape/live2d_params 字段，扩大缓冲区
	scanner.Buffer(make([]byte, 0, 64*1024), 10*1024*1024)

	for scanner.Scan() {
		line := scanner.Bytes()
		if len(line) == 0 {
			continue
		}

		var msg struct {
			Type             string             `json:"type"`
			Source           string             `json:"source,omitempty"`
			Version          string             `json:"version,omitempty"`
			HasCamera        bool               `json:"has_camera,omitempty"`
			HasModel         bool               `json:"has_model,omitempty"`
			HasFace          *bool              `json:"has_face,omitempty"`
			LandmarkCount    *int               `json:"landmark_count,omitempty"`
			BlendshapeSource string             `json:"blendshape_source,omitempty"`
			CameraID         uint32             `json:"camera_id,omitempty"`
			Width            uint32             `json:"width,omitempty"`
			Height           uint32             `json:"height,omitempty"`
			Blendshapes      map[string]float64 `json:"blendshapes,omitempty"`
			HeadRotation     *struct {
				Pitch float64 `json:"pitch"`
				Yaw   float64 `json:"yaw"`
				Roll  float64 `json:"roll"`
			} `json:"head_rotation,omitempty"`
			Live2DParams        map[string]float64 `json:"live2d_params,omitempty"`
			FPS                 float64            `json:"fps,omitempty"`
			DetectionConfidence *float64           `json:"detection_confidence,omitempty"`
			TimestampMs         *uint64            `json:"timestamp_ms,omitempty"`
			Message             string             `json:"message,omitempty"`
			Running             bool               `json:"running,omitempty"`
			Smoothing           float64            `json:"smoothing,omitempty"`
			Deadzone            float64            `json:"deadzone,omitempty"`
		}

		if err := json.Unmarshal(line, &msg); err != nil {
			log.Printf("[native_bridge] JSON 解析失败: %v (line: %.200s)", err, string(line))
			continue
		}

		var timestamp uint64
		if msg.TimestampMs != nil {
			timestamp = *msg.TimestampMs
		}
		nb.mu.Lock()
		if nb.cmd != owner {
			nb.mu.Unlock()
			return
		}
		var params map[string]float64
		switch msg.Type {
		case "ready":
			log.Printf("[native_bridge] 面捕就绪 (version=%s, camera=%v, model=%v)",
				msg.Version, msg.HasCamera, msg.HasModel)

		case "started":
			log.Printf("[native_bridge] 面捕已启动 (camera=%d, %dx%d)", msg.CameraID, msg.Width, msg.Height)
			if nb.hub != nil {
				source := msg.Source
				if source == "" {
					source = "native"
				}
				nb.publish("tracking_status", map[string]interface{}{
					"status":    "started",
					"camera_id": msg.CameraID,
					"width":     msg.Width,
					"height":    msg.Height,
					"source":    source,
				})
			}

		case "frame":
			// 无脸时原生摄像头也会发送中性参数。旧协议依靠非空
			// blendshapes 区分检测和待机，新协议优先采用显式 has_face。
			face := len(msg.Blendshapes) > 0
			if msg.HasFace != nil {
				face = *msg.HasFace
			}
			face = face && len(msg.Live2DParams) > 0
			// 相同时间戳的重复帧不刷新有效期，0 是视频合法的首帧。
			if face && msg.TimestampMs != nil {
				nb.frameMu.RLock()
				repeated := nb.latestFrame["has_face"] == true && nb.latestFrame["timestamp"] == timestamp
				nb.frameMu.RUnlock()
				if repeated {
					nb.mu.Unlock()
					continue
				}
			}
			frameData := map[string]interface{}{
				"source":       "native",
				"input_source": nb.ActiveSource(),
				"timestamp":    timestamp,
				"fps":          msg.FPS,
				"has_face":     face,
			}
			if face {
				frameData["live2d_params"] = msg.Live2DParams
				if v := msg.DetectionConfidence; v != nil && *v >= 0 && *v <= 1 {
					frameData["detection_confidence"] = *v
				}
				params = msg.Live2DParams
			}
			if msg.LandmarkCount != nil {
				frameData["landmark_count"] = *msg.LandmarkCount
				frameData["blendshape_source"] = msg.BlendshapeSource
			}
			if face && len(msg.Blendshapes) > 0 {
				frameData["blendshapes"] = msg.Blendshapes
			}
			if face && msg.HeadRotation != nil {
				rot := msg.HeadRotation
				frameData["head_rotation"] = map[string]float64{"pitch": rot.Pitch, "yaw": rot.Yaw, "roll": rot.Roll}
			}
			// Keep the newest frame for local pollers even without WS clients.
			nb.setLatestFrame(frameData)
			// 每帧通过 WebSocket 推送给前端
			nb.publish("tracking_frame", frameData)

		case "stopped":
			log.Printf("[native_bridge] 面捕已停止")
			if nb.hub != nil {
				nb.publish("tracking_status", map[string]interface{}{
					"status": "stopped",
					"source": "native",
				})
			}

		case "status":
			// 状态查询响应（日志记录即可）
			log.Printf("[native_bridge] 面捕状态: running=%v, fps=%.1f", msg.Running, msg.FPS)

		case "error":
			log.Printf("[native_bridge] 面捕错误: %s", msg.Message)
			nb.lastError.Store(msg.Message)
			if nb.hub != nil {
				nb.publish("tracking_error", models.WSMessage{
					Type:    "tracking_error",
					Message: msg.Message,
					Time:    int64(timestamp),
				})
			}
		}
		if msg.Type == "stopped" || msg.Type == "error" {
			nb.shutdownLocked()
			nb.mu.Unlock()
			return
		}
		nb.mu.Unlock()
		// 回调可能主动停止跟踪，不能持有进程锁或泄露缓存内的映射。
		if params != nil {
			nb.emitFrame(maps.Clone(params))
		}
	}

	// stdout 关闭后先核对会话归属再清理，避免旧进程退出覆盖新会话状态。
	nb.mu.Lock()
	defer nb.mu.Unlock()
	if nb.cmd != owner {
		return
	}
	if err := scanner.Err(); err != nil {
		nb.lastError.Store("面捕数据读取失败: " + err.Error())
	}
	if owner != nil || nb.running.Load() {
		nb.shutdownLocked()
	}
}

// 不允许缓慢的 WebSocket 消费者阻塞面捕停止与重新启动。
func (nb *NativeBridge) publish(kind string, data interface{}) {
	if nb.hub != nil {
		nb.hub.Publish(models.WSMessage{Type: kind, Time: time.Now().UnixMilli(), Data: data})
	}
}

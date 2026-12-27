package services

import (
	"bufio"
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"live2d-api/config"
)

var ErrCubismPreviewBusy = errors.New("原生预览正忙，请稍后重试")
var ErrCubismPreviewMissing = errors.New("原生预览会话已结束，请重新加载模型")

type CubismPreviewParameter struct {
	ID      string  `json:"id"`
	Min     float64 `json:"min"`
	Max     float64 `json:"max"`
	Default float64 `json:"default"`
}

type CubismPreviewMetadata struct {
	Backend       string                   `json:"backend"`
	Width         int                      `json:"width"`
	Height        int                      `json:"height"`
	Parameters    []CubismPreviewParameter `json:"parameters"`
	DrawableCount int                      `json:"drawable_count"`
	Canvas        []float64                `json:"canvas"`
	MaxFrameRate  int                      `json:"max_frame_rate"`
	MeshEditing   bool                     `json:"mesh_editing"`
	PixelFormats  []string                 `json:"pixel_formats"`
}

type CubismPreviewInfo struct {
	ID       string                `json:"id"`
	Metadata CubismPreviewMetadata `json:"metadata"`
}

type cubismPreviewReply struct {
	OK          bool                  `json:"ok"`
	Type        string                `json:"type"`
	Error       string                `json:"error"`
	PNG         string                `json:"png"`
	Data        string                `json:"data"`
	PixelFormat string                `json:"pixel_format"`
	Index       int                   `json:"index"`
	RenderMS    float64               `json:"render_ms"`
	Metadata    CubismPreviewMetadata `json:"metadata"`
}

type cubismPreviewSession struct {
	mu       sync.Mutex
	info     CubismPreviewInfo
	input    io.WriteCloser
	replies  chan cubismPreviewReply
	done     chan struct{}
	cancel   context.CancelFunc
	lastUsed atomic.Int64
	once     sync.Once
}

// CubismPreviewManager keeps each native GL context in its own child process.
// A stalled or rejected model cannot retain the API's rendering thread.
type CubismPreviewManager struct {
	mu       sync.Mutex
	cfg      *config.Config
	sessions map[string]*cubismPreviewSession
	starting int
	closed   bool
	ctx      context.Context
	cancel   context.CancelFunc
	wg       sync.WaitGroup
}

func NewCubismPreviewManager(cfg *config.Config) *CubismPreviewManager {
	ctx, cancel := context.WithCancel(context.Background())
	m := &CubismPreviewManager{cfg: cfg, sessions: make(map[string]*cubismPreviewSession), ctx: ctx, cancel: cancel}
	m.wg.Add(1)
	go func() {
		defer m.wg.Done()
		ticker := time.NewTicker(30 * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case now := <-ticker.C:
				m.mu.Lock()
				var expired []*cubismPreviewSession
				for id, s := range m.sessions {
					if now.UnixNano()-s.lastUsed.Load() > int64(90*time.Second) {
						delete(m.sessions, id)
						expired = append(expired, s)
					}
				}
				m.mu.Unlock()
				for _, s := range expired {
					s.close()
				}
			}
		}
	}()
	return m
}

// ResolveCubismPreviewModel authorizes existing output assets without fetching
// remote URLs. Production artifact URLs must name a committed checkpoint.
func ResolveCubismPreviewModel(cfg *config.Config, queue *ProductionQueue, value string) (string, error) {
	if cfg == nil {
		return "", errors.New("模型存储未就绪")
	}
	u, err := url.Parse(value)
	if err != nil || u.Fragment != "" || (u.Scheme != "" && u.Scheme != "http") || u.User != nil {
		return "", ErrRigEditorInvalid
	}
	if u.Host != "" && u.Hostname() != "localhost" && u.Hostname() != "127.0.0.1" && u.Hostname() != "::1" {
		return "", ErrRigEditorInvalid
	}
	path := u.Path
	if strings.ContainsAny(path, "\\%:\x00") || !strings.HasSuffix(path, ".model3.json") {
		return "", ErrRigEditorInvalid
	}
	for _, part := range strings.Split(strings.TrimPrefix(path, "/"), "/") {
		if part == "" || part == "." || part == ".." {
			return "", ErrRigEditorInvalid
		}
	}
	if strings.HasPrefix(path, "/output/") {
		root, e := filepath.Abs(cfg.Output.BaseDir)
		if e != nil {
			return "", e
		}
		root, e = filepath.EvalSymlinks(root)
		if e != nil {
			return "", e
		}
		local, e := ownedProductionPath(root, strings.TrimPrefix(path, "/output/"))
		if e != nil {
			return "", e
		}
		info, e := os.Stat(local)
		if e != nil {
			return "", e
		}
		if !info.Mode().IsRegular() || info.Size() > 32<<20 {
			return "", ErrRigEditorInvalid
		}
		return local, nil
	}
	const prefix = "/api/production/jobs/"
	if queue != nil && strings.HasPrefix(path, prefix) {
		parts := strings.SplitN(strings.TrimPrefix(path, prefix), "/", 3)
		if len(parts) == 3 && parts[1] == "artifacts" {
			return queue.Artifact(parts[0], parts[2])
		}
	}
	return "", ErrRigEditorInvalid
}

func (m *CubismPreviewManager) Create(ctx context.Context, manifest string, width, height int) (*CubismPreviewInfo, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	if m.cfg == nil || m.cfg.Python.PythonPath == "" || m.cfg.Python.ScriptsDir == "" {
		return nil, errors.New("本机 Cubism 运行时未配置")
	}
	if width < 128 || width > 1024 || height < 128 || height > 1024 || width*height > 1048576 {
		return nil, errors.New("预览尺寸超出范围")
	}
	m.mu.Lock()
	if m.closed {
		m.mu.Unlock()
		return nil, ErrCubismPreviewMissing
	}
	if len(m.sessions)+m.starting >= 2 {
		m.mu.Unlock()
		return nil, ErrCubismPreviewBusy
	}
	m.starting++
	m.mu.Unlock()
	defer func() { m.mu.Lock(); m.starting--; m.mu.Unlock() }()
	workerCtx, cancel := context.WithCancel(m.ctx)
	cmd := exec.CommandContext(workerCtx, m.cfg.Python.PythonPath, "-u", "-B", "-m", "drivers.live2d_runtime.preview_worker", manifest, "--width", strconv.Itoa(width), "--height", strconv.Itoa(height))
	cmd.Dir = m.cfg.Python.ScriptsDir
	cmd.Env = append(os.Environ(), "PYTHONIOENCODING=utf-8", "PYTHONUTF8=1", "PYTHONPATH="+m.cfg.Python.ScriptsDir, "PYGAME_HIDE_SUPPORT_PROMPT=1")
	configurePythonProcess(cmd)
	cmd.Cancel = func() error { killPythonProcess(cmd); return os.ErrProcessDone }
	cmd.WaitDelay = 3 * time.Second
	input, err := cmd.StdinPipe()
	if err != nil {
		cancel()
		return nil, err
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		input.Close()
		cancel()
		return nil, err
	}
	// Protocol errors are returned explicitly. SDK diagnostic chatter must not
	// become a potentially unbounded in-memory log in the API process.
	cmd.Stderr = io.Discard
	if err = cmd.Start(); err != nil {
		input.Close()
		cancel()
		return nil, fmt.Errorf("无法启动本机 Cubism 预览，请检查桌面运行时。%w", err)
	}
	s := &cubismPreviewSession{input: input, replies: make(chan cubismPreviewReply, 1), done: make(chan struct{}), cancel: cancel}
	go func() { _ = cmd.Wait(); close(s.done) }()
	go func() {
		defer close(s.replies)
		scanner := bufio.NewScanner(stdout)
		scanner.Buffer(make([]byte, 64<<10), 16<<20)
		for scanner.Scan() {
			line := scanner.Text()
			at := strings.Index(line, "PYGMALION_CUBISM=")
			if at < 0 {
				continue
			}
			var reply cubismPreviewReply
			if json.Unmarshal([]byte(line[at+len("PYGMALION_CUBISM="):]), &reply) != nil {
				continue
			}
			select {
			case s.replies <- reply:
			case <-workerCtx.Done():
				return
			}
		}
	}()
	startup, cancelStartup := context.WithTimeout(ctx, 35*time.Second)
	defer cancelStartup()
	reply, err := s.receive(startup)
	if err != nil || reply.Type != "ready" {
		s.close()
		if err == nil {
			err = errors.New("原生预览没有返回模型信息")
		}
		return nil, err
	}
	var token [16]byte
	if _, err = rand.Read(token[:]); err != nil {
		s.close()
		return nil, err
	}
	s.info = CubismPreviewInfo{ID: "native_" + hex.EncodeToString(token[:]), Metadata: reply.Metadata}
	s.lastUsed.Store(time.Now().UnixNano())
	m.mu.Lock()
	if m.closed || ctx.Err() != nil {
		m.mu.Unlock()
		s.close()
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		return nil, ErrCubismPreviewMissing
	}
	m.sessions[s.info.ID] = s
	m.mu.Unlock()
	info := s.info
	return &info, nil
}

func (s *cubismPreviewSession) receive(ctx context.Context) (cubismPreviewReply, error) {
	select {
	case reply, ok := <-s.replies:
		if !ok {
			return reply, errors.New("Cubism 预览进程已退出，模型可能不受当前内核支持")
		}
		if !reply.OK {
			return reply, fmt.Errorf("Cubism 预览失败。%s", reply.Error)
		}
		return reply, nil
	case <-ctx.Done():
		return cubismPreviewReply{}, ctx.Err()
	}
}

func (s *cubismPreviewSession) close() {
	s.once.Do(func() {
		s.cancel()
		_ = s.input.Close()
		select {
		case <-s.done:
		case <-time.After(4 * time.Second):
		}
	})
}

func (m *CubismPreviewManager) Frame(ctx context.Context, id string, parameters map[string]float64) ([]byte, int, float64, error) {
	return m.FrameFormat(ctx, id, parameters, "png")
}

func (m *CubismPreviewManager) FrameFormat(ctx context.Context, id string, parameters map[string]float64, pixelFormat string) ([]byte, int, float64, error) {
	if pixelFormat != "png" && pixelFormat != "rgba_premultiplied_deflate" {
		return nil, 0, 0, errors.New("不支持的预览像素格式")
	}
	if len(parameters) > 512 {
		return nil, 0, 0, errors.New("参数数量超出范围")
	}
	for name, value := range parameters {
		if len(name) == 0 || len(name) > 128 || math.IsNaN(value) || math.IsInf(value, 0) {
			return nil, 0, 0, errors.New("预览参数无效")
		}
	}
	m.mu.Lock()
	s := m.sessions[id]
	m.mu.Unlock()
	if s == nil {
		return nil, 0, 0, ErrCubismPreviewMissing
	}
	if !s.mu.TryLock() {
		return nil, 0, 0, ErrCubismPreviewBusy
	}
	defer s.mu.Unlock()
	s.lastUsed.Store(time.Now().UnixNano())
	data, err := json.Marshal(map[string]interface{}{"action": "frame", "parameters": parameters, "pixel_format": pixelFormat})
	if err != nil {
		return nil, 0, 0, err
	}
	if len(data) > 96*1024-1 {
		return nil, 0, 0, errors.New("预览请求过大")
	}
	request, cancel := context.WithTimeout(ctx, 12*time.Second)
	defer cancel()
	written := make(chan error, 1)
	go func() { _, e := s.input.Write(append(data, '\n')); written <- e }()
	select {
	case err = <-written:
	case <-request.Done():
		err = request.Err()
	}
	if err != nil {
		m.Remove(id)
		return nil, 0, 0, err
	}
	reply, err := s.receive(request)
	if err != nil {
		m.Remove(id)
		return nil, 0, 0, err
	}
	if reply.Type != "frame" {
		m.Remove(id)
		return nil, 0, 0, errors.New("原生预览帧类型错误")
	}
	payload := reply.PNG
	if pixelFormat != "png" {
		payload = reply.Data
	}
	decoded, err := base64.StdEncoding.DecodeString(payload)
	valid := len(decoded) >= 8 && string(decoded[:8]) == "\x89PNG\r\n\x1a\n"
	if pixelFormat != "png" {
		valid = reply.PixelFormat == pixelFormat && len(decoded) > 2 && decoded[0] == 0x78 && (int(decoded[0])*256+int(decoded[1]))%31 == 0
	}
	if err != nil || !valid {
		m.Remove(id)
		return nil, 0, 0, errors.New("原生预览未返回有效像素数据")
	}
	return decoded, reply.Index, reply.RenderMS, nil
}

func (m *CubismPreviewManager) Remove(id string) {
	m.mu.Lock()
	s := m.sessions[id]
	delete(m.sessions, id)
	m.mu.Unlock()
	if s != nil {
		s.close()
	}
}

func (m *CubismPreviewManager) Close() {
	m.mu.Lock()
	if m.closed {
		m.mu.Unlock()
		return
	}
	m.closed = true
	sessions := m.sessions
	m.sessions = make(map[string]*cubismPreviewSession)
	m.mu.Unlock()
	m.cancel()
	for _, s := range sessions {
		s.close()
	}
	m.wg.Wait()
}

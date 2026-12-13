package services

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"live2d-api/config"
	"live2d-api/models"
)

const (
	GenerationTaskQueued      = "queued"
	GenerationTaskRunning     = "running"
	GenerationTaskSucceeded   = "succeeded"
	GenerationTaskFailed      = "failed"
	GenerationTaskInterrupted = "interrupted"

	GenerationTaskInterruptedMessage = "服务重启，任务已中断；请先在作品列表确认结果，再重新生成"
	GenerationTaskGenericFailure     = "生成服务暂不可用，请稍后重试"
)

var (
	// ErrTaskActive 表示同一任务 ID 仍在当前进程中执行。
	ErrTaskActive = errors.New("该任务正在执行，请勿重复提交")
	// ErrInvalidTaskID 同时覆盖空 ID 与路径穿越等非法字符。
	ErrInvalidTaskID = errors.New("非法任务 ID")
	// ErrGenerationTaskNotFound 表示磁盘上没有对应任务记录。
	ErrGenerationTaskNotFound = errors.New("生成任务不存在")
	// ErrTaskRequestMismatch 防止同一 ID 被用于另一组参数后取回旧结果。
	ErrTaskRequestMismatch = errors.New("任务 ID 已用于不同的生成参数，请使用新任务 ID")

	generationTaskIDPattern  = regexp.MustCompile(`^[A-Za-z0-9_-]{1,80}$`)
	generationTaskFallbackID uint64
)

// GenerationTask 是可跨重启查询的生成任务快照。Request 保存进入生成流程前
// 的请求；GenerateRequest 不含任何密钥。Result 仅在成功时保存。
type GenerationTask struct {
	ID        string                        `json:"id"`
	Status    string                        `json:"status"`
	Stage     string                        `json:"stage"`
	Progress  int                           `json:"progress"`
	Message   string                        `json:"message"`
	ErrorSafe string                        `json:"error_safe"`
	CreatedAt time.Time                     `json:"created_at"`
	UpdatedAt time.Time                     `json:"updated_at"`
	Request   *models.GenerateRequest       `json:"request"`
	Result    *models.GenerateImageResponse `json:"result"`
}

// GenerationTaskStore 以 <output>/generation_tasks/<id>.json 为事实源。
// active 只用于当前进程的快速去重；queued/running 的磁盘状态也会阻止并发启动。
type GenerationTaskStore struct {
	cfg    *config.Config
	dir    string
	mu     sync.Mutex
	active map[string]struct{}
}

// NewGenerationTaskStore 创建目录并恢复上次进程遗留的未完成任务。
// 单个损坏/不可读记录只记日志，不阻止服务启动。
func NewGenerationTaskStore(cfg *config.Config) (*GenerationTaskStore, error) {
	if cfg == nil || strings.TrimSpace(cfg.Output.BaseDir) == "" {
		return nil, errors.New("生成任务存储缺少 output.base_dir 配置")
	}
	store := &GenerationTaskStore{
		cfg:    cfg,
		dir:    filepath.Join(cfg.Output.BaseDir, "generation_tasks"),
		active: make(map[string]struct{}),
	}
	if err := os.MkdirAll(store.dir, 0o755); err != nil {
		return nil, fmt.Errorf("创建生成任务目录失败: %w", err)
	}
	store.recoverInterrupted()
	return store, nil
}

// ValidGenerationTaskID 校验客户端提供的任务 ID，杜绝把 ID 当成路径片段。
func ValidGenerationTaskID(id string) bool {
	return generationTaskIDPattern.MatchString(id)
}

// NewGenerationTaskID 生成带 UnixNano 与随机后缀的服务端任务 ID。
func NewGenerationTaskID() string {
	var suffix [6]byte
	if _, err := rand.Read(suffix[:]); err == nil {
		return fmt.Sprintf("gen_%d_%s", time.Now().UnixNano(), hex.EncodeToString(suffix[:]))
	}
	n := atomic.AddUint64(&generationTaskFallbackID, 1)
	return fmt.Sprintf("gen_%d_%d", time.Now().UnixNano(), n)
}

// Start 持久化 queued 记录后才把 ID 标记为 active。
// 返回非 nil task 且 err == nil 表示命中 succeeded 重放，调用方不得再次生成。
func (s *GenerationTaskStore) Start(id string, req models.GenerateRequest) (*GenerationTask, error) {
	if s == nil {
		return nil, errors.New("生成任务存储不可用")
	}
	if !ValidGenerationTaskID(id) {
		return nil, ErrInvalidTaskID
	}

	s.mu.Lock()
	defer s.mu.Unlock()

	if _, ok := s.active[id]; ok {
		return nil, ErrTaskActive
	}
	existing, err := s.readUnlocked(id)
	if err != nil && !errors.Is(err, ErrGenerationTaskNotFound) {
		return nil, err
	}
	createdAt := time.Now().UTC()
	if existing != nil {
		switch existing.Status {
		case GenerationTaskSucceeded:
			if !sameGenerationRequest(existing.Request, &req) {
				return nil, ErrTaskRequestMismatch
			}
			return existing, nil
		case GenerationTaskQueued, GenerationTaskRunning:
			// 进程内 map 不是唯一事实源：其它写入者或异常退出留下的活动状态
			// 同样不能被当作可并行执行的终态覆盖。
			return nil, ErrTaskActive
		case GenerationTaskFailed, GenerationTaskInterrupted:
			if !existing.CreatedAt.IsZero() {
				createdAt = existing.CreatedAt
			}
		default:
			return nil, fmt.Errorf("生成任务 %s 的状态无法识别: %q", id, existing.Status)
		}
	}

	req.ClientTaskID = id
	now := time.Now().UTC()
	task := &GenerationTask{
		ID:        id,
		Status:    GenerationTaskQueued,
		Stage:     "queued",
		Progress:  0,
		Message:   "任务已排队",
		ErrorSafe: "",
		CreatedAt: createdAt,
		UpdatedAt: now,
		Request:   &req,
		Result:    nil,
	}
	if err := s.writeUnlocked(task); err != nil {
		return nil, err
	}
	s.active[id] = struct{}{}
	return nil, nil
}

// Update 更新阶段与进度。同一阶段且进度变化不足 5% 时跳过本次落盘，
// WS 广播仍由 handler 照常发送。终态必须调用 Finish。
func (s *GenerationTaskStore) Update(id, stage string, progress int, message string) error {
	if s == nil {
		return errors.New("生成任务存储不可用")
	}
	if !ValidGenerationTaskID(id) {
		return ErrInvalidTaskID
	}
	if progress < 0 {
		progress = 0
	}
	if progress > 100 {
		progress = 100
	}

	s.mu.Lock()
	defer s.mu.Unlock()

	task, err := s.readUnlocked(id)
	if err != nil {
		return err
	}
	if terminalGenerationStatus(task.Status) {
		return nil
	}
	stageChanged := task.Stage != stage
	progressChanged := absInt(progress-task.Progress) >= 5
	if !stageChanged && !progressChanged {
		return nil
	}

	task.Status = GenerationTaskRunning
	task.Stage = stage
	task.Progress = progress
	task.Message = message
	task.UpdatedAt = time.Now().UTC()
	return s.writeUnlocked(task)
}

// Finish 写入终态并释放 active。即使终态落盘失败也释放 active，避免进程内
// 永久拒绝同 ID；调用方会记录写盘错误。
func (s *GenerationTaskStore) Finish(id, status, stage string, progress int, message, errorSafe string, result *models.GenerateImageResponse) error {
	if s == nil {
		return errors.New("生成任务存储不可用")
	}
	if !ValidGenerationTaskID(id) {
		return ErrInvalidTaskID
	}
	if progress < 0 {
		progress = 0
	}
	if progress > 100 {
		progress = 100
	}

	s.mu.Lock()
	defer s.mu.Unlock()
	defer delete(s.active, id)

	task, err := s.readUnlocked(id)
	if err != nil {
		return err
	}
	task.Status = status
	task.Stage = stage
	task.Progress = progress
	task.Message = message
	task.ErrorSafe = errorSafe
	task.UpdatedAt = time.Now().UTC()
	if status == GenerationTaskSucceeded {
		task.Result = sanitizeGenerationResult(result)
	} else {
		task.Result = nil
	}
	return s.writeUnlocked(task)
}

// Get 读取任务快照。
func (s *GenerationTaskStore) Get(id string) (*GenerationTask, error) {
	if s == nil {
		return nil, errors.New("生成任务存储不可用")
	}
	if !ValidGenerationTaskID(id) {
		return nil, ErrInvalidTaskID
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.readUnlocked(id)
}

func (s *GenerationTaskStore) Recent() ([]*GenerationTask, int, error) {
	entries, err := os.ReadDir(s.dir)
	if err != nil {
		return nil, 0, err
	}
	tasks := make([]*GenerationTask, 0)
	skipped := 0
	for _, entry := range entries {
		if !entry.Type().IsRegular() || !strings.HasSuffix(entry.Name(), ".json") {
			continue
		}
		id := strings.TrimSuffix(entry.Name(), ".json")
		task, err := s.Get(id)
		if err != nil || task.ID != id {
			skipped++
			continue
		}
		task.Request, task.Result = nil, nil
		tasks = append(tasks, task)
	}
	sort.SliceStable(tasks, func(i, j int) bool { return tasks[i].UpdatedAt.After(tasks[j].UpdatedAt) })
	if len(tasks) > 100 {
		tasks = tasks[:100]
	}
	return tasks, skipped, nil
}

func (s *GenerationTaskStore) recoverInterrupted() {
	entries, err := os.ReadDir(s.dir)
	if err != nil {
		log.Printf("[warn] 扫描生成任务目录失败（不阻止启动）: %v", err)
		return
	}
	for _, entry := range entries {
		if entry.IsDir() || !strings.HasSuffix(entry.Name(), ".json") {
			continue
		}
		id := strings.TrimSuffix(entry.Name(), ".json")
		if !ValidGenerationTaskID(id) {
			continue
		}
		task, err := s.readUnlocked(id)
		if err != nil {
			log.Printf("[warn] 读取生成任务 %s 失败，跳过恢复: %v", id, err)
			continue
		}
		if task.Status != GenerationTaskQueued && task.Status != GenerationTaskRunning {
			continue
		}
		task.Status = GenerationTaskInterrupted
		task.Stage = "interrupted"
		task.Message = GenerationTaskInterruptedMessage
		task.ErrorSafe = GenerationTaskInterruptedMessage
		task.UpdatedAt = time.Now().UTC()
		if err := s.writeUnlocked(task); err != nil {
			log.Printf("[warn] 标记生成任务 %s 中断失败: %v", id, err)
		}
	}
}

func (s *GenerationTaskStore) taskPath(id string) string {
	return filepath.Join(s.dir, id+".json")
}

func (s *GenerationTaskStore) readUnlocked(id string) (*GenerationTask, error) {
	raw, err := os.ReadFile(s.taskPath(id))
	if err != nil {
		if os.IsNotExist(err) {
			return nil, ErrGenerationTaskNotFound
		}
		return nil, fmt.Errorf("读取生成任务 %s 失败: %w", id, err)
	}
	var task GenerationTask
	if err := json.Unmarshal(raw, &task); err != nil {
		return nil, fmt.Errorf("解析生成任务 %s 失败: %w", id, err)
	}
	return &task, nil
}

// writeUnlocked 必须在 s.mu 内调用。临时文件与目标同目录，write+sync+close
// 后 rename，避免进程崩溃留下半截 JSON；临时文件默认权限也是 0600。
func (s *GenerationTaskStore) writeUnlocked(task *GenerationTask) error {
	raw, err := json.MarshalIndent(task, "", "  ")
	if err != nil {
		return fmt.Errorf("序列化生成任务失败: %w", err)
	}
	if err := os.MkdirAll(s.dir, 0o755); err != nil {
		return fmt.Errorf("创建生成任务目录失败: %w", err)
	}
	tmp, err := os.CreateTemp(s.dir, "."+task.ID+".*.tmp")
	if err != nil {
		return fmt.Errorf("创建生成任务临时文件失败: %w", err)
	}
	tmpName := tmp.Name()
	renamed := false
	defer func() {
		_ = tmp.Close()
		if !renamed {
			_ = os.Remove(tmpName)
		}
	}()
	_ = tmp.Chmod(0o600)
	if _, err := tmp.Write(raw); err != nil {
		return fmt.Errorf("写入生成任务失败: %w", err)
	}
	if err := tmp.Sync(); err != nil {
		return fmt.Errorf("同步生成任务失败: %w", err)
	}
	if err := tmp.Close(); err != nil {
		return fmt.Errorf("关闭生成任务文件失败: %w", err)
	}
	if err := os.Rename(tmpName, s.taskPath(task.ID)); err != nil {
		return fmt.Errorf("替换生成任务文件失败: %w", err)
	}
	renamed = true
	return nil
}

// sameGenerationRequest 比较实际影响生成结果的参数；ClientTaskID 是记录关联
// 字段，不参与比较。空 NormalizeCanvas 与显式 false 必须区分，不能盲目归一化。
func sameGenerationRequest(saved, incoming *models.GenerateRequest) bool {
	if saved == nil || incoming == nil {
		return saved == incoming
	}
	left := *saved
	right := *incoming
	left.ClientTaskID = ""
	right.ClientTaskID = ""
	a, errA := json.Marshal(left)
	b, errB := json.Marshal(right)
	return errA == nil && errB == nil && string(a) == string(b)
}

func terminalGenerationStatus(status string) bool {
	switch status {
	case GenerationTaskSucceeded, GenerationTaskFailed, GenerationTaskInterrupted:
		return true
	default:
		return false
	}
}

func absInt(v int) int {
	if v < 0 {
		return -v
	}
	return v
}

// sanitizeGenerationResult 复制结果后清除/折叠可能包含上游原文或本机路径
// 的字段。ImagePath 等产物路径属于既有成功响应契约，予以保留。
func sanitizeGenerationResult(result *models.GenerateImageResponse) *models.GenerateImageResponse {
	if result == nil {
		return nil
	}
	safe := *result
	safe.Error = ""
	// Steps 是工作流调试摘要，可能包含上游原始输出或本机路径；任务文件只
	// 保存前端恢复所需的正式产物字段，完整 Steps 仍保留在当次 HTTP 响应中。
	safe.Steps = nil
	if safe.Fallback {
		safe.FallbackReason = "使用本地离线占位图；这不是 AI 生成的人物。配置图像服务后可重新生成。"
	} else {
		safe.FallbackReason = ""
	}
	if safe.Incomplete {
		safe.IncompleteReason = "立绘已生成，但后续分层、绑定或导出步骤未全部完成；请在作品列表确认可用产物。"
	} else {
		safe.IncompleteReason = ""
	}
	return &safe
}

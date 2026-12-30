package services

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"live2d-api/config"
)

var ProductionStages = []string{"analysis", "layers", "rig", "validation", "delivery"}

var ErrProductionNotFound = errors.New("生产任务不存在")
var ErrProductionState = errors.New("当前任务状态不支持此操作")

type ProductionOptions struct {
	Tier               string  `json:"tier"`
	Priority           int     `json:"priority"`
	MaxRetries         int     `json:"max_retries"`
	TimeBudgetSeconds  float64 `json:"time_budget_seconds"`
	ComputeRatePerHour float64 `json:"compute_rate_per_hour"`
	ComputeBudget      float64 `json:"compute_budget"`
}

type ProductionArtifact struct {
	Path   string `json:"path"`
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

type ProductionStageResult struct {
	Stage            string                 `json:"stage"`
	InputFingerprint string                 `json:"input_fingerprint,omitempty"`
	Data             map[string]interface{} `json:"data"`
	Artifacts        []ProductionArtifact   `json:"artifacts"`
	Metrics          map[string]interface{} `json:"metrics"`
}

type ProductionAttempt struct {
	Stage       string                 `json:"stage"`
	Output      string                 `json:"output"`
	StartedAt   time.Time              `json:"started_at"`
	FinishedAt  *time.Time             `json:"finished_at"`
	WallSeconds *float64               `json:"wall_seconds"`
	Status      string                 `json:"status"`
	Error       string                 `json:"error,omitempty"`
	Metrics     map[string]interface{} `json:"metrics,omitempty"`
}

type ProductionJob struct {
	SchemaVersion        int                               `json:"schema_version"`
	ID                   string                            `json:"id"`
	Name                 string                            `json:"name"`
	Source               string                            `json:"source"`
	SourceSHA256         string                            `json:"source_sha256"`
	Options              ProductionOptions                 `json:"options"`
	Status               string                            `json:"status"`
	Stage                string                            `json:"stage"`
	Progress             int                               `json:"progress"`
	CreatedAt            time.Time                         `json:"created_at"`
	UpdatedAt            time.Time                         `json:"updated_at"`
	Error                string                            `json:"error,omitempty"`
	Checkpoints          map[string]*ProductionStageResult `json:"checkpoints"`
	Attempts             []ProductionAttempt               `json:"attempts"`
	Revision             int                               `json:"revision"`
	MeasuredSeconds      float64                           `json:"measured_seconds"`
	EstimatedComputeCost float64                           `json:"estimated_compute_cost"`
	UnmeasuredAttempts   int                               `json:"unmeasured_attempts"`
	Qualified            bool                              `json:"qualified"`
	ManualInput          string                            `json:"manual_input,omitempty"`
	ManualWorkID         string                            `json:"manual_work_id,omitempty"`
	ManualArtifacts      []ProductionArtifact              `json:"manual_artifacts,omitempty"`
}

type ProductionRunner func(context.Context, map[string]interface{}) (*ProductionStageResult, error)

// ProductionQueue runs one local stage at a time on memory-constrained machines.
// It never holds its state lock while Python runs. All attempts, including failed
// and cancelled work, remain in the durable record. Original source files and old
// attempts are retained when checkpoints are invalidated.
type ProductionQueue struct {
	mu               sync.Mutex
	dir              string
	cfg              *config.Config
	runner           ProductionRunner
	jobs             map[string]*ProductionJob
	active           map[string]context.CancelFunc
	wake             chan struct{}
	ctx              context.Context
	cancel           context.CancelFunc
	wg               sync.WaitGroup
	closed           bool
	skipped          int
	fingerprintMu    sync.Mutex
	fingerprintFiles map[string]productionFingerprintFile
}

func NewProductionQueue(cfg *config.Config, runner ProductionRunner) (*ProductionQueue, error) {
	if cfg == nil || cfg.Output.BaseDir == "" || runner == nil {
		return nil, errors.New("生产队列配置不完整")
	}
	dir, err := filepath.Abs(filepath.Join(cfg.Output.BaseDir, "production"))
	if err != nil {
		return nil, err
	}
	if err = os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	ctx, cancel := context.WithCancel(context.Background())
	q := &ProductionQueue{dir: dir, cfg: cfg, runner: runner, jobs: map[string]*ProductionJob{}, active: map[string]context.CancelFunc{}, wake: make(chan struct{}, 1), ctx: ctx, cancel: cancel}
	entries, err := os.ReadDir(dir)
	if err != nil {
		cancel()
		return nil, err
	}
	for _, entry := range entries {
		if !entry.IsDir() || !ValidGenerationTaskID(entry.Name()) {
			continue
		}
		path := filepath.Join(dir, entry.Name(), "job.json")
		data, readErr := os.ReadFile(path)
		if readErr != nil {
			q.skipped++
			continue
		}
		var job ProductionJob
		if json.Unmarshal(data, &job) != nil || job.ID != entry.Name() || job.SchemaVersion != 1 || job.Checkpoints == nil {
			q.skipped++
			continue
		}
		if job.Status == "running" {
			job.Status = "interrupted"
			job.Error = "服务中断。已完成的检查点保留，可继续执行。"
			for i := range job.Attempts {
				if job.Attempts[i].Status == "running" {
					job.Attempts[i].Status = "interrupted"
					job.UnmeasuredAttempts++
				}
			}
			job.UpdatedAt = time.Now().UTC()
			if err = q.save(&job); err != nil {
				cancel()
				return nil, err
			}
		}
		q.jobs[job.ID] = &job
	}
	q.wg.Add(1)
	go q.loop()
	q.notify()
	return q, nil
}

func (q *ProductionQueue) notify() {
	select {
	case q.wake <- struct{}{}:
	default:
	}
}

func validateProductionOptions(o *ProductionOptions) error {
	if o.Tier == "" {
		o.Tier = "standard"
	}
	if o.Tier != "fast" && o.Tier != "standard" && o.Tier != "professional" {
		return errors.New("未知质量等级")
	}
	if o.Priority < -100 || o.Priority > 100 || o.MaxRetries < 0 || o.MaxRetries > 3 {
		return errors.New("优先级或重试次数超出范围")
	}
	for _, n := range []float64{o.TimeBudgetSeconds, o.ComputeRatePerHour, o.ComputeBudget} {
		if math.IsNaN(n) || math.IsInf(n, 0) || n < 0 {
			return errors.New("预算与单价必须为有限非负数")
		}
	}
	return nil
}

func productionHash(path string) (string, error) {
	return productionHashContext(context.Background(), path)
}

type productionHashReader struct {
	ctx  context.Context
	file *os.File
}

func (r productionHashReader) Read(buf []byte) (int, error) {
	if err := r.ctx.Err(); err != nil {
		return 0, err
	}
	return r.file.Read(buf)
}

func productionHashContext(ctx context.Context, path string) (string, error) {
	file, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer file.Close()
	h := sha256.New()
	if _, err = io.Copy(h, productionHashReader{ctx, file}); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

func ownedProductionPath(root, relative string) (string, error) {
	if relative == "" || filepath.IsAbs(relative) || strings.Contains(relative, "\\") {
		return "", errors.New("非法产物路径")
	}
	path := filepath.Join(root, filepath.FromSlash(relative))
	rel, err := filepath.Rel(root, path)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || rel == "." {
		return "", errors.New("产物路径越界")
	}
	// Resolve existing paths to prevent junction or symlink escapes.
	resolved, err := filepath.EvalSymlinks(path)
	if err == nil {
		r, relErr := filepath.Rel(root, resolved)
		if relErr != nil || r == ".." || strings.HasPrefix(r, ".."+string(filepath.Separator)) {
			return "", errors.New("产物链接越界")
		}
	} else if !os.IsNotExist(err) {
		return "", err
	}
	return path, nil
}

func (q *ProductionQueue) save(job *ProductionJob) error {
	data, err := json.MarshalIndent(job, "", "  ")
	if err != nil {
		return err
	}
	path := filepath.Join(q.dir, job.ID, "job.json")
	temp, err := os.CreateTemp(filepath.Dir(path), ".job-*.tmp")
	if err != nil {
		return err
	}
	name := temp.Name()
	defer os.Remove(name)
	if _, err = temp.Write(data); err != nil {
		temp.Close()
		return err
	}
	if err = temp.Sync(); err != nil {
		temp.Close()
		return err
	}
	if err = temp.Close(); err != nil {
		return err
	}
	return os.Rename(name, path)
}

func cloneProductionJob(job *ProductionJob) *ProductionJob {
	data, _ := json.Marshal(job)
	var copy ProductionJob
	_ = json.Unmarshal(data, &copy)
	return &copy
}

func (q *ProductionQueue) Enqueue(source string, options ProductionOptions) (*ProductionJob, error) {
	if err := validateProductionOptions(&options); err != nil {
		return nil, err
	}
	if err := ValidateUploadedImagePath(q.cfg, source); err != nil {
		return nil, err
	}
	resolved, err := filepath.EvalSymlinks(source)
	if err != nil {
		return nil, err
	}
	uploads, err := filepath.EvalSymlinks(filepath.Join(q.cfg.Output.BaseDir, "uploads"))
	if err != nil {
		return nil, err
	}
	rel, err := filepath.Rel(uploads, resolved)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return nil, errors.New("上传文件链接越界")
	}
	info, err := os.Stat(resolved)
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() || info.Size() > 64<<20 {
		return nil, errors.New("上传图片必须是 64 MB 以内的普通文件")
	}
	q.mu.Lock()
	defer q.mu.Unlock()
	if q.closed {
		return nil, errors.New("生产队列已关闭")
	}
	id := "prod_" + strings.TrimPrefix(NewGenerationTaskID(), "gen_")
	root := filepath.Join(q.dir, id)
	if err = os.MkdirAll(filepath.Join(root, "input"), 0o700); err != nil {
		return nil, err
	}
	input, err := os.Open(resolved)
	if err != nil {
		return nil, err
	}
	defer input.Close()
	target, err := os.OpenFile(filepath.Join(root, "input", "source"), os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return nil, err
	}
	h := sha256.New()
	_, copyErr := io.Copy(io.MultiWriter(target, h), input)
	syncErr := target.Sync()
	closeErr := target.Close()
	if copyErr != nil {
		return nil, copyErr
	}
	if syncErr != nil {
		return nil, syncErr
	}
	if closeErr != nil {
		return nil, closeErr
	}
	now := time.Now().UTC()
	job := &ProductionJob{SchemaVersion: 1, ID: id, Name: filepath.Base(source), Source: "input/source", SourceSHA256: hex.EncodeToString(h.Sum(nil)), Options: options, Status: "queued", Stage: "analysis", CreatedAt: now, UpdatedAt: now, Checkpoints: map[string]*ProductionStageResult{}, Attempts: []ProductionAttempt{}}
	if err = q.save(job); err != nil {
		return nil, err
	}
	q.jobs[id] = job
	q.notify()
	return cloneProductionJob(job), nil
}

func (q *ProductionQueue) List() ([]*ProductionJob, int) {
	q.mu.Lock()
	defer q.mu.Unlock()
	jobs := make([]*ProductionJob, 0, len(q.jobs))
	for _, job := range q.jobs {
		jobs = append(jobs, cloneProductionJob(job))
	}
	sort.Slice(jobs, func(i, j int) bool { return jobs[i].CreatedAt.After(jobs[j].CreatedAt) })
	return jobs, q.skipped
}

func (q *ProductionQueue) Get(id string) (*ProductionJob, error) {
	q.mu.Lock()
	defer q.mu.Unlock()
	job := q.jobs[id]
	if job == nil {
		return nil, ErrProductionNotFound
	}
	return cloneProductionJob(job), nil
}

func (q *ProductionQueue) Control(id, action string, value int) (*ProductionJob, error) {
	q.mu.Lock()
	defer q.mu.Unlock()
	job := q.jobs[id]
	if job == nil {
		return nil, ErrProductionNotFound
	}
	before := cloneProductionJob(job)
	switch action {
	case "pause":
		if job.Status != "queued" && job.Status != "running" {
			return nil, ErrProductionState
		}
		job.Status = "paused"
	case "cancel":
		if job.Status != "queued" && job.Status != "running" && job.Status != "paused" && job.Status != "interrupted" {
			return nil, ErrProductionState
		}
		job.Status = "cancelled"
	case "resume", "retry":
		if job.Status != "paused" && job.Status != "interrupted" && job.Status != "failed" && job.Status != "budget_exceeded" && job.Status != "cancelled" {
			return nil, ErrProductionState
		}
		if _, active := q.active[id]; active {
			return nil, errors.New("正在停止当前阶段，请稍后继续")
		}
		job.Status = "queued"
		job.Error = ""
	case "priority":
		if value < -100 || value > 100 {
			return nil, errors.New("优先级应在 -100 到 100 之间")
		}
		job.Options.Priority = value
	case "rebuild":
		if value < 0 || value >= len(ProductionStages) {
			return nil, errors.New("未知重建阶段")
		}
		if _, active := q.active[id]; active {
			return nil, errors.New("请先暂停当前阶段并等待停止")
		}
		// Rebuilding analysis or segmentation uses the original image. Later
		// stages retain adopted manual input. Its files always remain intact.
		if value <= 1 {
			job.ManualInput = ""
			job.ManualWorkID = ""
			job.ManualArtifacts = nil
		}
		for _, stage := range ProductionStages[value:] {
			delete(job.Checkpoints, stage)
		}
		job.Stage = ProductionStages[value]
		job.Progress = value * 100 / len(ProductionStages)
		job.Status = "queued"
		job.Error = ""
		job.Qualified = false
	default:
		return nil, errors.New("未知任务操作")
	}
	// A scheduling-only change must not invalidate a running attempt and
	// leave its job stuck in "running" with no active worker.
	if action != "priority" || job.Status != "running" {
		job.Revision++
	}
	job.UpdatedAt = time.Now().UTC()
	if err := q.save(job); err != nil {
		q.jobs[id] = before
		return nil, err
	}
	if action == "pause" || action == "cancel" {
		if cancel := q.active[id]; cancel != nil {
			cancel()
		}
	}
	q.notify()
	return cloneProductionJob(job), nil
}

func (q *ProductionQueue) Artifact(id, relative string) (string, error) {
	q.mu.Lock()
	defer q.mu.Unlock()
	job := q.jobs[id]
	if job == nil {
		return "", ErrProductionNotFound
	}
	// Only committed artifacts are downloadable. Partially written attempts and
	// private job state are deliberately absent from this allowlist.
	for _, checkpoint := range job.Checkpoints {
		for _, artifact := range checkpoint.Artifacts {
			if artifact.Path == relative {
				return ownedProductionPath(filepath.Join(q.dir, id), relative)
			}
		}
	}
	return "", errors.New("产物尚未提交或不存在")
}

func (q *ProductionQueue) verifyCheckpoint(job *ProductionJob, result *ProductionStageResult) error {
	return q.verifyCheckpointContext(context.Background(), job, result)
}

func (q *ProductionQueue) verifyCheckpointContext(ctx context.Context, job *ProductionJob, result *ProductionStageResult) error {
	if result == nil || len(result.Artifacts) == 0 {
		return errors.New("检查点没有产物")
	}
	for _, artifact := range result.Artifacts {
		path, err := ownedProductionPath(filepath.Join(q.dir, job.ID), artifact.Path)
		if err != nil {
			return err
		}
		info, err := os.Stat(path)
		if err != nil || !info.Mode().IsRegular() || info.Size() != artifact.Size {
			return errors.New("检查点产物缺失或大小发生变化")
		}
		hash, err := productionHashContext(ctx, path)
		if err != nil || hash != artifact.SHA256 {
			return errors.New("检查点产物校验值发生变化")
		}
	}
	return nil
}

func (q *ProductionQueue) loop() {
	defer q.wg.Done()
	for {
		select {
		case <-q.ctx.Done():
			return
		case <-q.wake:
			for q.runNext() {
			}
		}
	}
}

func (q *ProductionQueue) runNext() bool {
	q.mu.Lock()
	if q.closed {
		q.mu.Unlock()
		return false
	}
	var job *ProductionJob
	for _, candidate := range q.jobs {
		if candidate.Status == "queued" && (job == nil || candidate.Options.Priority > job.Options.Priority || (candidate.Options.Priority == job.Options.Priority && candidate.CreatedAt.Before(job.CreatedAt))) {
			job = candidate
		}
	}
	if job == nil {
		q.mu.Unlock()
		return false
	}
	// The model tree can be several GB. Validate a private copy so status,
	// pause and cancellation remain available throughout the scan.
	snapshot := cloneProductionJob(job)
	checkCtx, stopChecking := context.WithCancel(q.ctx)
	q.active[job.ID] = stopChecking
	q.mu.Unlock()
	index, fingerprint := q.prepareStage(checkCtx, snapshot)
	stopChecking()
	q.mu.Lock()
	delete(q.active, snapshot.ID)
	job = q.jobs[snapshot.ID]
	if q.closed || job == nil || job.Status != "queued" || job.Revision != snapshot.Revision {
		keepRunning := !q.closed
		q.mu.Unlock()
		return keepRunning
	}
	q.jobs[job.ID] = snapshot
	job = snapshot
	if job.Status != "queued" {
		_ = q.save(job)
		q.mu.Unlock()
		return true
	}
	return q.runPreparedStage(job, index, fingerprint)
}

// prepareStage mutates only the worker's snapshot. Non-queued states are
// committed by runNext after checking the live job's revision.
func (q *ProductionQueue) prepareStage(ctx context.Context, job *ProductionJob) (int, string) {
	root := filepath.Join(q.dir, job.ID)
	source, sourceErr := ownedProductionPath(root, job.Source)
	if sourceErr == nil {
		var hash string
		hash, sourceErr = productionHashContext(ctx, source)
		if sourceErr == nil && hash != job.SourceSHA256 {
			sourceErr = errors.New("任务原图已被更改，请创建新任务")
		}
	}
	if sourceErr != nil {
		job.Status = "failed"
		job.Error = sourceErr.Error()
		return 0, ""
	}
	if job.ManualInput != "" {
		if err := q.verifyCheckpointContext(ctx, job, &ProductionStageResult{Artifacts: job.ManualArtifacts}); err != nil {
			job.Status = "failed"
			job.Error = "手工版本快照校验失败，原始图层和旧检查点已保留。" + err.Error()
			return 0, ""
		}
	}
	index := 0
	for ; index < len(ProductionStages); index++ {
		stage := ProductionStages[index]
		checkpoint := job.Checkpoints[stage]
		if checkpoint == nil {
			break
		}
		fingerprint, fingerprintErr := q.stageFingerprint(ctx, job, stage)
		if fingerprintErr != nil || checkpoint.InputFingerprint == "" || checkpoint.InputFingerprint != fingerprint || q.verifyCheckpointContext(ctx, job, checkpoint) != nil {
			for _, downstream := range ProductionStages[index:] {
				delete(job.Checkpoints, downstream)
			}
			job.Error = "已使受影响的检查点失效，保留原文件。"
			break
		}
	}
	if index == len(ProductionStages) {
		job.Status = "review_required"
		if validation := job.Checkpoints["validation"]; validation != nil && validation.Data["state"] == "blocked" {
			job.Status = "blocked"
		}
		job.Stage = "delivery"
		job.Progress = 100
		job.UpdatedAt = time.Now().UTC()
		return 0, ""
	}
	if (job.Options.TimeBudgetSeconds > 0 && job.MeasuredSeconds >= job.Options.TimeBudgetSeconds) || (job.Options.ComputeBudget > 0 && job.EstimatedComputeCost >= job.Options.ComputeBudget) {
		job.Status = "budget_exceeded"
		job.Error = "已达到本地计算预算。已完成产物与耗时记录保留。"
		return 0, ""
	}
	stage := ProductionStages[index]
	fingerprint, fingerprintErr := q.stageFingerprint(ctx, job, stage)
	if fingerprintErr != nil {
		job.Status, job.Error = "failed", "无法核验当前程序或模型资源。"+fingerprintErr.Error()
		job.UpdatedAt = time.Now().UTC()
		return 0, ""
	}
	return index, fingerprint
}

// Called with q.mu held. Only the state transitions require that lock.
func (q *ProductionQueue) runPreparedStage(job *ProductionJob, index int, fingerprint string) bool {
	root := filepath.Join(q.dir, job.ID)
	stage := ProductionStages[index]
	snapshot := cloneProductionJob(job)
	previous := map[string]interface{}{}
	for name, result := range snapshot.Checkpoints {
		previous[name] = result.Data
	}
	output := fmt.Sprintf("attempts/%03d-%s", len(job.Attempts)+1, stage)
	started := time.Now()
	job.Status = "running"
	job.Stage = stage
	job.Progress = index * 100 / len(ProductionStages)
	job.Error = ""
	job.UpdatedAt = started.UTC()
	job.Attempts = append(job.Attempts, ProductionAttempt{Stage: stage, Output: output, StartedAt: started.UTC(), Status: "running"})
	attemptIndex := len(job.Attempts) - 1
	if err := q.save(job); err != nil {
		job.Status = "failed"
		job.Error = "无法持久化任务状态"
		q.mu.Unlock()
		return false
	}
	revision := job.Revision
	timeout := 20 * time.Minute
	if budget := job.Options.TimeBudgetSeconds; budget > 0 {
		remaining := time.Duration((budget - job.MeasuredSeconds) * float64(time.Second))
		if remaining < timeout {
			timeout = remaining
		}
	}
	if job.Options.ComputeBudget > 0 && job.Options.ComputeRatePerHour > 0 {
		remaining := time.Duration((job.Options.ComputeBudget - job.EstimatedComputeCost) * 3600 / job.Options.ComputeRatePerHour * float64(time.Second))
		if remaining < timeout {
			timeout = remaining
		}
	}
	ctx, cancel := context.WithTimeout(q.ctx, timeout)
	q.active[job.ID] = cancel
	params := map[string]interface{}{"stage": stage, "tier": job.Options.Tier, "job_root": root, "source": job.Source, "output": output, "previous": previous}
	if job.usesManualInput(stage) {
		params["manual_input"] = job.ManualInput
	}
	id := job.ID
	q.mu.Unlock()
	result, runErr := q.runner(ctx, params)
	finished := time.Now().UTC()
	elapsed := time.Since(started).Seconds()
	if runErr == nil {
		if result == nil || result.Stage != stage {
			runErr = errors.New("阶段返回值与请求不一致")
		} else {
			runErr = q.verifyCheckpointContext(ctx, snapshot, result)
		}
		if runErr == nil {
			current, err := q.stageFingerprint(ctx, snapshot, stage)
			if err != nil || current != fingerprint {
				runErr = errors.New("运行期间程序或模型资源发生变化，本次文件已保留，请重试该阶段")
			} else {
				result.InputFingerprint = fingerprint
			}
		}
	}
	cancel()
	q.mu.Lock()
	defer q.mu.Unlock()
	job = q.jobs[id]
	delete(q.active, id)
	attempt := &job.Attempts[attemptIndex]
	attempt.FinishedAt = &finished
	attempt.WallSeconds = &elapsed
	job.MeasuredSeconds += elapsed
	job.EstimatedComputeCost = job.MeasuredSeconds / 3600 * job.Options.ComputeRatePerHour
	job.UpdatedAt = finished
	if job.Revision != revision || q.closed {
		attempt.Status = "cancelled"
		if q.closed && job.Status == "running" {
			job.Status = "interrupted"
			attempt.Status = "interrupted"
		}
		if runErr != nil {
			attempt.Error = "阶段已停止"
		}
		_ = q.save(job)
		return !q.closed
	}
	if runErr != nil {
		attempt.Status = "failed"
		attempt.Error = runErr.Error()
		job.Status = "failed"
		job.Error = runErr.Error()
		if errors.Is(ctx.Err(), context.DeadlineExceeded) {
			job.Status = "budget_exceeded"
			job.Error = "阶段运行时间达到上限，未完成的产物保留。"
		}
		failures := 0
		for i := len(job.Attempts) - 1; i >= 0; i-- {
			a := job.Attempts[i]
			if a.Stage != stage {
				break
			}
			if a.Status == "failed" {
				failures++
			}
		}
		if failures <= job.Options.MaxRetries && job.Status != "budget_exceeded" {
			job.Status = "queued"
		}
	} else {
		attempt.Status = "succeeded"
		attempt.Metrics = result.Metrics
		job.Checkpoints[stage] = result
		job.Status = "queued"
		job.Progress = (index + 1) * 100 / len(ProductionStages)
	}
	if err := q.save(job); err != nil {
		job.Status = "failed"
		job.Error = "阶段已结束，但任务状态保存失败。请保留产物并检查磁盘。"
		return false
	}
	return true
}

func (q *ProductionQueue) Close() {
	q.mu.Lock()
	if q.closed {
		q.mu.Unlock()
		return
	}
	q.closed = true
	q.cancel()
	q.mu.Unlock()
	q.wg.Wait()
}

const productionStageScript = `
import json, sys
from core.production.pipeline import run_stage
params = json.load(open(sys.argv[1], encoding="utf-8"))
print(json.dumps(run_stage(params), ensure_ascii=False, allow_nan=False))
`

func (pb *PythonBridge) RunProductionStage(ctx context.Context, params map[string]interface{}) (*ProductionStageResult, error) {
	wrapped, err := pb.runBridgeTask(ctx, productionStageScript, params, 21*time.Minute)
	if err != nil {
		return nil, err
	}
	data, err := json.Marshal(wrapped["result"])
	if err != nil {
		return nil, err
	}
	var result ProductionStageResult
	if err = json.Unmarshal(data, &result); err != nil {
		return nil, err
	}
	return &result, nil
}

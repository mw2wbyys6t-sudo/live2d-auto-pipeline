package services

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"live2d-api/config"
	"live2d-api/models"
)

func newGenerationTaskTestStore(t *testing.T) (*GenerationTaskStore, *config.Config) {
	t.Helper()
	cfg := &config.Config{Output: config.OutputConfig{BaseDir: t.TempDir()}}
	store, err := NewGenerationTaskStore(cfg)
	if err != nil {
		t.Fatalf("创建任务存储失败: %v", err)
	}
	return store, cfg
}

func TestGenerationTaskRecent(t *testing.T) {
	store, _ := newGenerationTaskTestStore(t)
	if _, err := store.Start("recent", models.GenerateRequest{Prompt: "private"}); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(store.dir, "bad.json"), []byte("{"), 0600); err != nil {
		t.Fatal(err)
	}
	items, skipped, err := store.Recent()
	if err != nil || skipped != 1 || len(items) != 1 || items[0].ID != "recent" || items[0].Request != nil {
		t.Fatalf("recent: %v %d %v", items, skipped, err)
	}
	if task, err := store.Get("recent"); err != nil || task.Request.Prompt != "private" {
		t.Fatal("查询列表不能改写快照")
	}
}

func TestGenerationTaskStartDeduplicatesAndReplaysSuccess(t *testing.T) {
	store, _ := newGenerationTaskTestStore(t)
	req := models.GenerateRequest{Prompt: "测试角色", ClientTaskID: "client_1"}

	replayed, err := store.Start("task_1", req)
	if err != nil || replayed != nil {
		t.Fatalf("首次 Start 应创建 queued 任务，replayed=%v err=%v", replayed, err)
	}
	if _, err := store.Start("task_1", req); !errors.Is(err, ErrTaskActive) {
		t.Fatalf("执行中重复 Start 应返回 ErrTaskActive，实际 %v", err)
	}

	result := &models.GenerateImageResponse{Success: true, ImagePath: "character.png"}
	if err := store.Finish("task_1", GenerationTaskSucceeded, "done", 100, "生成完成", "", result); err != nil {
		t.Fatalf("Finish 成功任务失败: %v", err)
	}

	replayed, err = store.Start("task_1", req)
	if err != nil {
		t.Fatalf("成功任务应允许 replay，实际 %v", err)
	}
	if replayed == nil || replayed.Result == nil || replayed.Result.ImagePath != result.ImagePath {
		t.Fatalf("replay 应返回已保存结果，实际 %+v", replayed)
	}
	replayedAgain, err := store.Start("task_1", req)
	if err != nil || replayedAgain == nil {
		t.Fatalf("replay 不应占用 active，再次查询仍应返回结果；task=%+v err=%v", replayedAgain, err)
	}
	changed := req
	changed.Prompt = "不同的提示词"
	if _, err := store.Start("task_1", changed); !errors.Is(err, ErrTaskRequestMismatch) {
		t.Fatalf("同 ID 不同参数应返回 ErrTaskRequestMismatch，实际 %v", err)
	}
}

func TestGenerationTaskFinishReleasesActiveAndAllowsRetry(t *testing.T) {
	store, _ := newGenerationTaskTestStore(t)
	req := models.GenerateRequest{Prompt: "重试"}
	if _, err := store.Start("retry_1", req); err != nil {
		t.Fatal(err)
	}
	if err := store.Finish("retry_1", GenerationTaskFailed, "error", 0, "生成失败", "安全错误", nil); err != nil {
		t.Fatal(err)
	}
	replayed, err := store.Start("retry_1", req)
	if err != nil || replayed != nil {
		t.Fatalf("failed 任务应允许同 ID 重新启动，replayed=%+v err=%v", replayed, err)
	}
	task, err := store.Get("retry_1")
	if err != nil || task.Status != GenerationTaskQueued {
		t.Fatalf("重试后任务应为 queued，task=%+v err=%v", task, err)
	}
	if err := store.Finish("retry_1", GenerationTaskSucceeded, "done", 100, "完成", "", &models.GenerateImageResponse{Success: true}); err != nil {
		t.Fatal(err)
	}
}

func TestGenerationTaskAtomicPersistAndRead(t *testing.T) {
	store, cfg := newGenerationTaskTestStore(t)
	req := models.GenerateRequest{Prompt: "原子写入", ClientTaskID: "atomic"}
	if _, err := store.Start("atomic", req); err != nil {
		t.Fatal(err)
	}
	if err := store.Update("atomic", "generating", 40, "正在生成"); err != nil {
		t.Fatal(err)
	}
	result := &models.GenerateImageResponse{
		Success:          true,
		ImagePath:        filepath.Join(cfg.Output.BaseDir, "a.png"),
		FallbackReason:   "internal upstream http://10.0.0.8/private leaked",
		IncompleteReason: "D:\\secret\\workflow failed",
		Steps: map[string]interface{}{
			"generate": map[string]interface{}{"provider": "test"},
			"error":    "C:\\private\\upstream original",
		},
	}
	if err := store.Finish("atomic", GenerationTaskSucceeded, "done", 100, "完成", "", result); err != nil {
		t.Fatal(err)
	}

	path := filepath.Join(cfg.Output.BaseDir, "generation_tasks", "atomic.json")
	info, err := os.Stat(path)
	if err != nil {
		t.Fatalf("任务 JSON 不存在: %v", err)
	}
	if runtime.GOOS != "windows" && info.Mode().Perm() != 0o600 {
		t.Fatalf("任务文件权限应为 0600，实际 %o", info.Mode().Perm())
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	for _, leaked := range []string{"10.0.0.8", "D:\\secret", "C:\\private", "upstream original"} {
		if strings.Contains(string(raw), leaked) {
			t.Fatalf("持久化结果包含内部错误 %q: %s", leaked, raw)
		}
	}

	loaded, err := store.Get("atomic")
	if err != nil {
		t.Fatal(err)
	}
	if loaded.ID != "atomic" || loaded.Status != GenerationTaskSucceeded || loaded.Progress != 100 {
		t.Fatalf("读取任务状态不正确: %+v", loaded)
	}
	if loaded.Request == nil || loaded.Request.Prompt != req.Prompt || loaded.Request.ClientTaskID != "atomic" {
		t.Fatalf("原始请求未持久化: %+v", loaded.Request)
	}
	if loaded.Result == nil || loaded.Result.ImagePath != result.ImagePath {
		t.Fatalf("成功结果未持久化: %+v", loaded.Result)
	}
	if loaded.CreatedAt.IsZero() || loaded.UpdatedAt.IsZero() {
		t.Fatal("created_at/updated_at 不能为空")
	}
	encoded, err := json.Marshal(loaded)
	if err != nil {
		t.Fatalf("任务必须可 JSON 序列化: %v", err)
	}
	if !strings.Contains(string(encoded), `"created_at"`) || !strings.Contains(string(encoded), `"result"`) {
		t.Fatalf("任务 JSON 字段不完整: %s", encoded)
	}
}

func TestGenerationTaskRecoveryMarksOnlyActiveRecordsInterrupted(t *testing.T) {
	store, _ := newGenerationTaskTestStore(t)
	req := models.GenerateRequest{Prompt: "恢复"}
	for _, id := range []string{"running_1", "queued_1", "succeeded_1", "failed_1"} {
		if _, err := store.Start(id, req); err != nil {
			t.Fatal(err)
		}
	}
	if err := store.Update("running_1", "generating", 45, "正在生成"); err != nil {
		t.Fatal(err)
	}
	if err := store.Finish("succeeded_1", GenerationTaskSucceeded, "done", 100, "完成", "", &models.GenerateImageResponse{Success: true}); err != nil {
		t.Fatal(err)
	}
	if err := store.Finish("failed_1", GenerationTaskFailed, "error", 0, "失败", "安全错误", nil); err != nil {
		t.Fatal(err)
	}

	recovered, err := NewGenerationTaskStore(store.cfg)
	if err != nil {
		t.Fatalf("重启恢复失败: %v", err)
	}
	for _, id := range []string{"running_1", "queued_1"} {
		task, err := recovered.Get(id)
		if err != nil {
			t.Fatal(err)
		}
		if task.Status != GenerationTaskInterrupted || task.Stage != "interrupted" {
			t.Fatalf("%s 应为 interrupted/interrupted，实际 %+v", id, task)
		}
		if task.Message != GenerationTaskInterruptedMessage || task.ErrorSafe != GenerationTaskInterruptedMessage {
			t.Fatalf("%s 中断提示不正确: %+v", id, task)
		}
		if id == "running_1" && task.Progress != 45 {
			t.Fatalf("恢复应保留最后进度 45，实际 %d", task.Progress)
		}
		if replay, err := recovered.Start(id, req); err != nil || replay != nil {
			t.Fatalf("%s 中断后应允许重新执行，replay=%+v err=%v", id, replay, err)
		}
		if err := recovered.Finish(id, GenerationTaskFailed, "error", 0, "重试失败", "安全错误", nil); err != nil {
			t.Fatal(err)
		}
	}
	for _, id := range []string{"succeeded_1", "failed_1"} {
		task, err := recovered.Get(id)
		if err != nil {
			t.Fatal(err)
		}
		want := GenerationTaskSucceeded
		if id == "failed_1" {
			want = GenerationTaskFailed
		}
		if task.Status != want {
			t.Fatalf("%s 终态不得被恢复扫描改写，实际 %s", id, task.Status)
		}
	}
}

func TestGenerationTaskValidationAndNotFound(t *testing.T) {
	if !ValidGenerationTaskID("gen_123-ABC") {
		t.Fatal("合法任务 ID 被拒绝")
	}
	for _, id := range []string{"", "../escape", "a/b", `a\b`, "含中文", strings.Repeat("a", 81)} {
		if ValidGenerationTaskID(id) {
			t.Fatalf("非法任务 ID 未被拒绝: %q", id)
		}
	}
	store, _ := newGenerationTaskTestStore(t)
	if _, err := store.Get("../escape"); !errors.Is(err, ErrInvalidTaskID) {
		t.Fatalf("非法 ID 应返回 ErrInvalidTaskID，实际 %v", err)
	}
	if _, err := store.Get("missing"); !errors.Is(err, ErrGenerationTaskNotFound) {
		t.Fatalf("不存在任务应返回 ErrGenerationTaskNotFound，实际 %v", err)
	}
	if _, err := store.Start("../escape", models.GenerateRequest{}); !errors.Is(err, ErrInvalidTaskID) {
		t.Fatalf("Start 必须拒绝路径穿越，实际 %v", err)
	}
}

func TestGenerationTaskProgressWriteThrottle(t *testing.T) {
	store, cfg := newGenerationTaskTestStore(t)
	if _, err := store.Start("progress", models.GenerateRequest{}); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(cfg.Output.BaseDir, "generation_tasks", "progress.json")
	if err := store.Update("progress", "generating", 40, "正在生成"); err != nil {
		t.Fatal(err)
	}
	// 同一阶段、进度变化不足 5%：不频繁写盘，磁盘仍保留 40%。
	if err := store.Update("progress", "generating", 41, "微小变化"); err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(raw), `"progress": 41`) || !strings.Contains(string(raw), `"progress": 40`) {
		t.Fatalf("不足 5%% 的进度变化不应写盘: %s", raw)
	}
	if err := store.Update("progress", "generating", 46, "推进 5%"); err != nil {
		t.Fatal(err)
	}
	raw, err = os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(raw), `"progress": 46`) {
		t.Fatalf("进度变化达到 5%% 应持久化: %s", raw)
	}
}

func TestGenerationTaskTimestampsUseUTCAndPersistRequest(t *testing.T) {
	store, _ := newGenerationTaskTestStore(t)
	before := time.Now().UTC().Add(-time.Second)
	if _, err := store.Start("time_1", models.GenerateRequest{Prompt: "时间"}); err != nil {
		t.Fatal(err)
	}
	task, err := store.Get("time_1")
	if err != nil {
		t.Fatal(err)
	}
	if task.CreatedAt.Before(before) || task.UpdatedAt.Before(task.CreatedAt) {
		t.Fatalf("时间字段异常: created=%s updated=%s", task.CreatedAt, task.UpdatedAt)
	}
	if task.Request == nil || task.Request.Prompt != "时间" {
		t.Fatalf("request 字段应保存原始请求: %+v", task.Request)
	}
}

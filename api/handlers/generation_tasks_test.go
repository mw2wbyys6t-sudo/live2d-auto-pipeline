package handlers

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/gin-gonic/gin"

	"live2d-api/models"
	"live2d-api/services"
)

func generationTaskTestRouter(h *Handler) *gin.Engine {
	gin.SetMode(gin.TestMode)
	r := gin.New()
	r.POST("/api/generate/character", h.GenerateCharacter)
	r.GET("/api/generate/tasks/:id", h.GetGenerationTask)
	return r
}

func postGenerationTask(t *testing.T, r http.Handler, body string) *httptest.ResponseRecorder {
	t.Helper()
	req := httptest.NewRequest(http.MethodPost, "/api/generate/character", strings.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("User-Agent", "generation-task-test")
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	return w
}

func getGenerationTask(t *testing.T, r http.Handler, id string) *httptest.ResponseRecorder {
	t.Helper()
	req := httptest.NewRequest(http.MethodGet, "/api/generate/tasks/"+id, nil)
	req.Header.Set("User-Agent", "generation-task-test")
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	return w
}

func decodeGenerationTaskResponse(t *testing.T, w *httptest.ResponseRecorder) (models.Response, services.GenerationTask) {
	t.Helper()
	var resp models.Response
	if err := json.Unmarshal(w.Body.Bytes(), &resp); err != nil {
		t.Fatalf("响应不是合法 JSON: %v; body=%s", err, w.Body.String())
	}
	raw, err := json.Marshal(resp.Data)
	if err != nil {
		t.Fatal(err)
	}
	var task services.GenerationTask
	if err := json.Unmarshal(raw, &task); err != nil {
		t.Fatalf("data 不是任务结构: %v; data=%s", err, raw)
	}
	return resp, task
}

func TestGenerationTaskHandlerDuplicateConflictAndSuccessReplay(t *testing.T) {
	h := newTestHandler(t)
	r := generationTaskTestRouter(h)
	started := make(chan struct{})
	release := make(chan struct{})
	var calls atomic.Int32
	h.generateCharacter = func(req models.GenerateRequest) (*models.GenerateImageResponse, error) {
		calls.Add(1)
		close(started)
		<-release
		return &models.GenerateImageResponse{Success: true, ImagePath: "replay.png"}, nil
	}

	body := `{"prompt":"幂等测试","client_task_id":"same_task"}`
	firstDone := make(chan *httptest.ResponseRecorder, 1)
	go func() {
		firstDone <- postGenerationTask(t, r, body)
	}()
	select {
	case <-started:
	case <-time.After(5 * time.Second):
		t.Fatal("首次生成未开始")
	}

	second := postGenerationTask(t, r, body)
	if second.Code != http.StatusConflict {
		t.Fatalf("同 ID 执行中重复提交应 409，实际 %d: %s", second.Code, second.Body.String())
	}
	if !strings.Contains(second.Body.String(), "该任务正在执行，请勿重复提交") {
		t.Fatalf("409 文案不正确: %s", second.Body.String())
	}
	close(release)
	first := <-firstDone
	if first.Code != http.StatusOK {
		t.Fatalf("首次生成应 200，实际 %d: %s", first.Code, first.Body.String())
	}
	if got := first.Header().Get("X-Task-ID"); got != "same_task" {
		t.Fatalf("响应 X-Task-ID 应为 same_task，实际 %q", got)
	}

	replay := postGenerationTask(t, r, body)
	if replay.Code != http.StatusOK {
		t.Fatalf("succeeded 重放应 200，实际 %d: %s", replay.Code, replay.Body.String())
	}
	if calls.Load() != 1 {
		t.Fatalf("重放不得再次调用生成器，实际调用 %d 次", calls.Load())
	}
	if !strings.Contains(replay.Body.String(), "replay.png") {
		t.Fatalf("重放必须返回已保存结果: %s", replay.Body.String())
	}

	query := getGenerationTask(t, r, "same_task")
	if query.Code != http.StatusOK {
		t.Fatalf("查询成功任务应 200，实际 %d: %s", query.Code, query.Body.String())
	}
	resp, task := decodeGenerationTaskResponse(t, query)
	if !resp.Success || task.Status != services.GenerationTaskSucceeded || task.Result == nil {
		t.Fatalf("任务状态或结果不正确: %+v", task)
	}
	if task.Request == nil || task.Request.Prompt != "幂等测试" {
		t.Fatalf("任务应保存请求: %+v", task.Request)
	}
}

func TestGenerationTaskHandlerValidationAndNotFound(t *testing.T) {
	h := newTestHandler(t)
	r := generationTaskTestRouter(h)
	h.generateCharacter = func(req models.GenerateRequest) (*models.GenerateImageResponse, error) {
		t.Fatal("非法 ID 不得进入生成器")
		return nil, nil
	}

	for _, id := range []string{"../escape", " ", "a/b", strings.Repeat("a", 81)} {
		body, _ := json.Marshal(map[string]string{"prompt": "x", "client_task_id": id})
		post := postGenerationTask(t, r, string(body))
		if post.Code != http.StatusBadRequest {
			t.Fatalf("非法 client_task_id %q 应 400，实际 %d: %s", id, post.Code, post.Body.String())
		}
	}

	get := getGenerationTask(t, r, "missing_task")
	if get.Code != http.StatusNotFound {
		t.Fatalf("未知任务应 404，实际 %d: %s", get.Code, get.Body.String())
	}

	w := httptest.NewRecorder()
	c, _ := gin.CreateTestContext(w)
	c.Request = httptest.NewRequest(http.MethodGet, "/api/generate/tasks/..", nil)
	c.Params = gin.Params{{Key: "id", Value: "../escape"}}
	h.GetGenerationTask(c)
	if w.Code != http.StatusBadRequest {
		t.Fatalf("路径穿越 ID 应 400，实际 %d: %s", w.Code, w.Body.String())
	}
}

func TestGenerationTaskHandlerFailureIsSafeAndQueryable(t *testing.T) {
	h := newTestHandler(t)
	r := generationTaskTestRouter(h)
	internal := "dial http://internal-upstream:7860 refused at C:\\private\\workflow.py"
	h.generateCharacter = func(req models.GenerateRequest) (*models.GenerateImageResponse, error) {
		return nil, errors.New(internal)
	}

	w := postGenerationTask(t, r, `{"prompt":"失败安全","client_task_id":"safe_fail"}`)
	if w.Code != http.StatusInternalServerError {
		t.Fatalf("未预期错误应 500，实际 %d: %s", w.Code, w.Body.String())
	}
	if strings.Contains(w.Body.String(), "internal-upstream") || strings.Contains(w.Body.String(), "C:\\private") {
		t.Fatalf("HTTP 错误泄露内部信息: %s", w.Body.String())
	}

	query := getGenerationTask(t, r, "safe_fail")
	if query.Code != http.StatusOK {
		t.Fatalf("失败任务应可查询，实际 %d: %s", query.Code, query.Body.String())
	}
	_, task := decodeGenerationTaskResponse(t, query)
	if task.Status != services.GenerationTaskFailed || task.ErrorSafe != "生成服务暂不可用，请稍后重试" {
		t.Fatalf("失败状态/安全文案不正确: %+v", task)
	}
	if strings.Contains(query.Body.String(), "internal-upstream") || strings.Contains(query.Body.String(), "C:\\private") {
		t.Fatalf("任务查询泄露内部错误: %s", query.Body.String())
	}
}

func TestGenerationTaskHandlerEngineErrorsRemainBadRequest(t *testing.T) {
	tests := []struct {
		name string
		err  error
		want string
	}{
		{name: "invalid engine", err: fmt.Errorf("%w：未知的图像引擎", services.ErrInvalidEngineSelection), want: "未知的图像引擎"},
		{name: "no engine", err: fmt.Errorf("workflow: %w", services.ErrNoImageEngine), want: "图像引擎"},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			h := newTestHandler(t)
			r := generationTaskTestRouter(h)
			h.generateCharacter = func(req models.GenerateRequest) (*models.GenerateImageResponse, error) {
				return nil, tc.err
			}
			id := "engine_error"
			w := postGenerationTask(t, r, fmt.Sprintf(`{"prompt":"x","client_task_id":%q}`, id))
			if w.Code != http.StatusBadRequest {
				t.Fatalf("引擎选择错误应 400，实际 %d: %s", w.Code, w.Body.String())
			}
			if !strings.Contains(w.Body.String(), tc.want) {
				t.Fatalf("400 应包含安全提示 %q: %s", tc.want, w.Body.String())
			}
			query := getGenerationTask(t, r, id)
			_, task := decodeGenerationTaskResponse(t, query)
			if task.Status != services.GenerationTaskFailed || !strings.Contains(task.ErrorSafe, tc.want) {
				t.Fatalf("任务未保存安全 400 文案: %+v", task)
			}
		})
	}
}

func TestGenerationTaskHandlerGeneratesIDWhenEmpty(t *testing.T) {
	h := newTestHandler(t)
	r := generationTaskTestRouter(h)
	h.generateCharacter = func(req models.GenerateRequest) (*models.GenerateImageResponse, error) {
		return &models.GenerateImageResponse{Success: true}, nil
	}
	w := postGenerationTask(t, r, `{"prompt":"自动 ID"}`)
	if w.Code != http.StatusOK {
		t.Fatalf("自动 ID 生成失败: %d %s", w.Code, w.Body.String())
	}
	id := w.Header().Get("X-Task-ID")
	if !services.ValidGenerationTaskID(id) || !strings.HasPrefix(id, "gen_") {
		t.Fatalf("X-Task-ID 不是合法自动 ID: %q", id)
	}
	query := getGenerationTask(t, r, id)
	if query.Code != http.StatusOK {
		t.Fatalf("自动 ID 应可查询: %d %s", query.Code, query.Body.String())
	}
}

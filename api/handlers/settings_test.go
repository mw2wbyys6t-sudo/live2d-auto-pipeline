package handlers

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"

	"live2d-api/config"
)

// 设置接口的安全底线：响应里只能有 Key 的布尔状态，绝不能出现 Key 原文。
func TestSettingsNeverEchoesSecrets(t *testing.T) {
	gin.SetMode(gin.TestMode)
	dir := t.TempDir()
	t.Setenv("LIVE2D_SETTINGS_FILE", filepath.Join(dir, "settings.json"))

	cfg := config.DefaultConfig()
	cfg.Output.BaseDir = dir
	cfg.DataDir = dir
	// 用一个不存在的解释器：Key 写入会失败并进 warnings，但不影响本次断言
	// （我们要证明的是"失败路径也不回显 Key"）。
	cfg.Python.PythonPath = "definitely-not-a-python-binary"

	h := NewHandler(cfg, nil, nil)
	router := gin.New()
	router.GET("/api/settings", h.GetSettings)
	router.PUT("/api/settings", h.UpdateSettings)

	canary := "sk-canary-do-not-echo-123456"
	body, _ := json.Marshal(map[string]interface{}{
		"secrets": map[string]string{"openai": canary},
	})
	req := httptest.NewRequest(http.MethodPut, "/api/settings", bytes.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	router.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("PUT 状态码 = %d，body=%s", w.Code, w.Body.String())
	}
	if strings.Contains(w.Body.String(), canary) {
		t.Fatal("PUT 响应回显了 Key")
	}

	req = httptest.NewRequest(http.MethodGet, "/api/settings", nil)
	w = httptest.NewRecorder()
	router.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("GET 状态码 = %d，body=%s", w.Code, w.Body.String())
	}
	if strings.Contains(w.Body.String(), canary) {
		t.Fatal("GET 响应回显了 Key")
	}
	var payload struct {
		Data struct {
			Keys           map[string]bool `json:"keys"`
			VaultAvailable bool            `json:"vault_available"`
		} `json:"data"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &payload); err != nil {
		t.Fatalf("响应不是合法 JSON: %v", err)
	}
	if payload.Data.Keys["openai"] {
		t.Fatal("Key 写入失败时不应报告 openai 已配置")
	}
}

func TestGetSettingsWithoutRuntimeSkipsProviderDetail(t *testing.T) {
	gin.SetMode(gin.TestMode)
	dir := t.TempDir()
	t.Setenv("LIVE2D_SETTINGS_FILE", filepath.Join(dir, "settings.json"))

	cfg := config.DefaultConfig()
	cfg.Output.BaseDir = dir
	cfg.DataDir = dir
	cfg.Python.PythonPath = "definitely-not-a-python-binary"
	h := NewHandler(cfg, nil, nil)
	router := gin.New()
	router.GET("/api/settings", h.GetSettings)

	req := httptest.NewRequest(http.MethodGet, "/api/settings?include_runtime=false", nil)
	w := httptest.NewRecorder()
	router.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("快路径 GET 状态码 = %d", w.Code)
	}
	var payload struct {
		Data map[string]json.RawMessage `json:"data"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &payload); err != nil {
		t.Fatalf("响应不是合法 JSON: %v", err)
	}
	if string(payload.Data["runtime_status_loaded"]) != "false" {
		t.Fatalf("runtime_status_loaded = %s，期望 false", payload.Data["runtime_status_loaded"])
	}
	if string(payload.Data["provider_status"]) != "[]" {
		t.Fatalf("provider_status = %s，期望 []", payload.Data["provider_status"])
	}
	for _, field := range []string{"engines", "providers", "generation", "custom_providers"} {
		if _, ok := payload.Data[field]; !ok {
			t.Errorf("快路径响应缺少基础设置字段 %q", field)
		}
	}
	for _, field := range []string{"keys", "vault_available"} {
		if _, ok := payload.Data[field]; ok {
			t.Errorf("快路径不应伪造运行时字段 %q", field)
		}
	}
}

func TestGetSettingsDefaultStillIncludesRuntimeFields(t *testing.T) {
	gin.SetMode(gin.TestMode)
	dir := t.TempDir()
	t.Setenv("LIVE2D_SETTINGS_FILE", filepath.Join(dir, "settings.json"))

	cfg := config.DefaultConfig()
	cfg.Output.BaseDir = dir
	cfg.DataDir = dir
	cfg.Python.PythonPath = "definitely-not-a-python-binary"
	h := NewHandler(cfg, nil, nil)
	router := gin.New()
	router.GET("/api/settings", h.GetSettings)

	req := httptest.NewRequest(http.MethodGet, "/api/settings", nil)
	w := httptest.NewRecorder()
	router.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("默认 GET 状态码 = %d", w.Code)
	}
	var payload struct {
		Data map[string]json.RawMessage `json:"data"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &payload); err != nil {
		t.Fatalf("响应不是合法 JSON: %v", err)
	}
	for _, field := range []string{"keys", "vault_available", "provider_status"} {
		if _, ok := payload.Data[field]; !ok {
			t.Errorf("默认 GET 响应缺少兼容字段 %q", field)
		}
	}
	if _, ok := payload.Data["runtime_status_loaded"]; ok {
		t.Error("默认 GET 不应改变原有响应契约")
	}
}

// TestMossSettingsHandlerContract 覆盖：
// 1. PUT secrets.moss 走保险库写入路径且响应/落盘不回显 Key；
// 2. GET keys 包含 moss 布尔位（不回显明文）；
// 3. POST /api/settings/test 缺省 confirm_paid=false（免费检查），显式 true 才透传付费确认。
func TestMossSettingsHandlerContract(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("测试使用 POSIX shell 脚本作为假解释器")
	}
	gin.SetMode(gin.TestMode)
	dir := t.TempDir()
	logFile := filepath.Join(dir, "bridge_calls.log")
	t.Setenv("MOSS_HANDLER_LOG", logFile)
	t.Setenv("LIVE2D_SETTINGS_FILE", filepath.Join(dir, "settings.json"))

	script := filepath.Join(dir, "fake-python")
	scriptBody := `#!/bin/sh
cat "$2" >> "$MOSS_HANDLER_LOG"
printf '\n' >> "$MOSS_HANDLER_LOG"
case "$(cat "$2")" in
  *out_dir*)
    printf '%s\n' '{"ok": true, "paid": false, "charged_credits": 0, "message": "MOSS 免费检查通过"}'
    ;;
  *'"value"'*)
    printf '%s\n' '{"ok": true}'
    ;;
  *)
    printf '%s\n' '{"available": [], "registered": ["moss"], "detail": [{"name": "moss", "available": true, "requires_key": true, "probe_size": [512, 512]}], "vault_available": true}'
    ;;
esac
`
	if err := os.WriteFile(script, []byte(scriptBody), 0o755); err != nil {
		t.Fatal(err)
	}

	newHandler := func() *gin.Engine {
		cfg := config.DefaultConfig()
		cfg.Output.BaseDir = dir
		cfg.DataDir = dir
		cfg.Python.PythonPath = script
		cfg.Python.ScriptsDir = dir
		h := NewHandler(cfg, nil, nil)
		r := gin.New()
		r.GET("/api/settings", h.GetSettings)
		r.PUT("/api/settings", h.UpdateSettings)
		r.POST("/api/settings/test", h.TestProvider)
		return r
	}

	router := newHandler()
	getResp := httptest.NewRecorder()
	router.ServeHTTP(getResp, httptest.NewRequest(http.MethodGet, "/api/settings", nil))
	if getResp.Code != http.StatusOK {
		t.Fatalf("GET 失败: %d %s", getResp.Code, getResp.Body.String())
	}
	var getPayload struct {
		Data struct {
			Keys      map[string]bool        `json:"keys"`
			Providers map[string]interface{} `json:"providers"`
		} `json:"data"`
	}
	if err := json.Unmarshal(getResp.Body.Bytes(), &getPayload); err != nil {
		t.Fatal(err)
	}
	if _, ok := getPayload.Data.Keys["moss"]; !ok {
		t.Fatalf("GET keys 缺少 moss 字段: %+v", getPayload.Data.Keys)
	}
	if !getPayload.Data.Keys["moss"] {
		t.Fatalf("假运行时报告 moss 可用时 keys.moss 应为 true: %+v", getPayload.Data.Keys)
	}
	mossProvider, ok := getPayload.Data.Providers["moss"].(map[string]interface{})
	if !ok {
		t.Fatalf("GET providers 缺少 moss 配置对象: %+v", getPayload.Data.Providers)
	}
	if _, ok := mossProvider["base_url"]; !ok {
		t.Fatalf("providers.moss 缺少 base_url: %+v", mossProvider)
	}
	mossProvider["base_url"] = "https://api.moss.cn"
	mossProvider["model"] = "custom-model"
	getPayload.Data.Providers["moss"] = mossProvider

	canary := "unit-test-canary-moss-987"
	putBody, _ := json.Marshal(map[string]interface{}{
		"secrets":   map[string]string{"moss": canary},
		"providers": getPayload.Data.Providers,
	})
	putResp := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPut, "/api/settings", bytes.NewReader(putBody))
	req.Header.Set("Content-Type", "application/json")
	router.ServeHTTP(putResp, req)
	if putResp.Code != http.StatusOK {
		t.Fatalf("PUT moss 失败: %d %s", putResp.Code, putResp.Body.String())
	}
	if strings.Contains(putResp.Body.String(), canary) {
		t.Fatal("PUT 响应回显了 MOSS Key")
	}
	saved, _ := os.ReadFile(filepath.Join(dir, "settings.json"))
	if strings.Contains(string(saved), canary) {
		t.Fatal("settings.json 包含 MOSS Key 明文")
	}

	lastParams := func() map[string]interface{} {
		t.Helper()
		raw, err := os.ReadFile(logFile)
		if err != nil || len(strings.TrimSpace(string(raw))) == 0 {
			t.Fatalf("未记录桥接参数: %v", err)
		}
		lines := strings.Split(strings.TrimSpace(string(raw)), "\n")
		var m map[string]interface{}
		if err := json.Unmarshal([]byte(lines[len(lines)-1]), &m); err != nil {
			t.Fatalf("解析最后一次桥接参数失败: %v (%s)", err, lines[len(lines)-1])
		}
		return m
	}

	// confirm_paid 省略 -> 默认 false
	testResp := httptest.NewRecorder()
	testReq := httptest.NewRequest(http.MethodPost, "/api/settings/test", bytes.NewBufferString(`{"provider":"moss"}`))
	testReq.Header.Set("Content-Type", "application/json")
	router.ServeHTTP(testResp, testReq)
	if testResp.Code != http.StatusOK {
		t.Fatalf("免费 test 请求失败: %d %s", testResp.Code, testResp.Body.String())
	}
	if strings.Contains(testResp.Body.String(), canary) {
		t.Fatal("test 响应包含 Key")
	}
	if lastParams()["confirm_paid"] != false {
		t.Fatalf("省略 confirm_paid 应传 false: %v", lastParams())
	}
	var testPayload struct {
		Data map[string]interface{} `json:"data"`
	}
	if err := json.Unmarshal(testResp.Body.Bytes(), &testPayload); err != nil {
		t.Fatal(err)
	}
	if testPayload.Data["paid"] != false || testPayload.Data["ok"] != true {
		t.Fatalf("免费 test 返回结构不符合预期: %+v", testPayload.Data)
	}

	// 新 handler 实例避免 5 秒冷却；显式 confirm_paid=true 应透传
	router2 := newHandler()
	paidResp := httptest.NewRecorder()
	paidReq := httptest.NewRequest(http.MethodPost, "/api/settings/test", bytes.NewBufferString(`{"provider":"moss","confirm_paid":true}`))
	paidReq.Header.Set("Content-Type", "application/json")
	router2.ServeHTTP(paidResp, paidReq)
	if paidResp.Code != http.StatusOK {
		t.Fatalf("显式付费 test 请求失败: %d %s", paidResp.Code, paidResp.Body.String())
	}
	if lastParams()["confirm_paid"] != true {
		t.Fatalf("confirm_paid=true 未透传: %v", lastParams())
	}
}

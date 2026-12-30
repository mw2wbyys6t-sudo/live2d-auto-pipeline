package handlers

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"github.com/gin-gonic/gin"
	"live2d-api/config"
	"live2d-api/services"
)

// 当原生面捕二进制不可用时，/tracking/start 应返回 501 并附带提示；
// /tracking/status 始终返回 200；/tracking/stop 在未运行时返回 200。
func TestTrackingEndpointsWithoutBinary(t *testing.T) {
	gin.SetMode(gin.TestMode)

	// 使用一个不存在的二进制路径，确保 IsAvailable() 返回 false。
	// Enabled 显式开启，以测试"二进制不存在"路径（而非"配置禁用"路径）。
	cfg := &config.Config{}
	cfg.NativeTracker.Enabled = true
	cfg.NativeTracker.BinaryPath = "/nonexistent/face_tracker"

	hub := services.NewWSHub()
	go hub.Run()

	h := &Handler{
		cfg:          cfg,
		nativeBridge: services.NewNativeBridge(cfg, hub),
	}

	r := gin.New()
	r.POST("/api/tracking/start", h.StartTracking)
	r.POST("/api/tracking/stop", h.StopTracking)
	r.GET("/api/tracking/status", h.TrackingStatus)
	r.GET("/api/tracking/frame", h.TrackingFrame)

	// /tracking/frame — 无帧时 200 + data=null
	{
		w := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodGet, "/api/tracking/frame", nil)
		r.ServeHTTP(w, req)
		if w.Code != http.StatusOK {
			t.Errorf("frame 应返回 200，实为 %d", w.Code)
		}
		var body map[string]interface{}
		json.Unmarshal(w.Body.Bytes(), &body)
		if ok, _ := body["success"].(bool); !ok {
			t.Error("frame 无帧时应返回 success=true 与 data=null")
		}
		if frame, exists := body["data"]; !exists || frame != nil {
			t.Errorf("frame 无帧时 data 应为 null，实为 %v", body["data"])
		}
	}

	// /tracking/status — 始终 200
	{
		w := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodGet, "/api/tracking/status", nil)
		r.ServeHTTP(w, req)
		if w.Code != http.StatusOK {
			t.Errorf("status 应返回 200，实为 %d", w.Code)
		}
		var body map[string]interface{}
		json.Unmarshal(w.Body.Bytes(), &body)
		data, _ := body["data"].(map[string]interface{})
		if data["input_source"] != "" || data["last_error"] != "" || data["video_available"] != false {
			t.Errorf("未启动时面捕状态不正确: %v", data)
		}
		if data["available"] != false {
			t.Errorf("无二进制时 available 应为 false，实为 %v", data["available"])
		}
	}

	// /tracking/start — 二进制不存在 → 501
	{
		w := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, "/api/tracking/start", nil)
		r.ServeHTTP(w, req)
		if w.Code != http.StatusNotImplemented {
			t.Errorf("start 在无二进制时应返回 501，实为 %d", w.Code)
		}
		var body map[string]interface{}
		json.Unmarshal(w.Body.Bytes(), &body)
		if ok, _ := body["success"].(bool); ok {
			t.Error("start 在无二进制时不得报告 success=true")
		}
	}

	// /tracking/stop — 未运行 → 200
	{
		w := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, "/api/tracking/stop", nil)
		r.ServeHTTP(w, req)
		if w.Code != http.StatusOK {
			t.Errorf("stop 在未运行时应返回 200，实为 %d", w.Code)
		}
	}
}

func TestTrackingStartRejectsInvalidSourceAndVideoInputs(t *testing.T) {
	gin.SetMode(gin.TestMode)
	tmp := t.TempDir()
	validVideo := filepath.Join(tmp, "demo.mp4")
	if err := os.WriteFile(validVideo, []byte("not-real-video"), 0o600); err != nil {
		t.Fatal(err)
	}
	txtVideo := filepath.Join(tmp, "demo.txt")
	if err := os.WriteFile(txtVideo, []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	cfg := &config.Config{}
	cfg.NativeTracker.Enabled = true
	cfg.NativeTracker.BinaryPath = "/nonexistent/face_tracker"
	cfg.Python.ScriptsDir = tmp // 无 scripts/face_video_tracker.py
	h := &Handler{
		cfg:          cfg,
		nativeBridge: services.NewNativeBridge(cfg, nil),
	}
	r := gin.New()
	r.POST("/api/tracking/start", h.StartTracking)

	videoRequest := func(path string) string {
		payload, err := json.Marshal(map[string]string{"source": "video", "video_path": path})
		if err != nil {
			t.Fatal(err)
		}
		return string(payload)
	}
	cases := []struct {
		name string
		body string
		want int
	}{
		{"invalid json", "{", http.StatusBadRequest},
		{"explicit null", "null", http.StatusBadRequest},
		{"trailing payload", `{"source":"camera"} {}`, http.StatusBadRequest},
		{"unknown source", `{"source":"mic"}`, http.StatusBadRequest},
		{"camera out of range", `{"source":"camera","camera_id":33}`, http.StatusBadRequest},
		{"video missing path", `{"source":"video"}`, http.StatusBadRequest},
		{"video wrong extension", videoRequest(txtVideo), http.StatusBadRequest},
		{"video missing file", videoRequest(filepath.Join(tmp, "nope.mp4")), http.StatusBadRequest},
		{"video script missing", videoRequest(validVideo), http.StatusNotImplemented},
	}
	for _, tc := range cases {
		w := httptest.NewRecorder()
		req := httptest.NewRequest(http.MethodPost, "/api/tracking/start", bytes.NewBufferString(tc.body))
		req.Header.Set("Content-Type", "application/json")
		r.ServeHTTP(w, req)
		if w.Code != tc.want {
			t.Errorf("%s: 状态码 = %d, 期望 %d, body=%s", tc.name, w.Code, tc.want, w.Body.String())
		}
	}
}

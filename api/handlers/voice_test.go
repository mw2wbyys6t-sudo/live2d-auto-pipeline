package handlers

import (
	"bytes"
	"context"
	"encoding/json"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"github.com/gin-gonic/gin"

	"live2d-api/config"
	"live2d-api/services"
)

func setupVoiceTestRouter(t *testing.T) (*gin.Engine, *Handler) {
	t.Helper()
	gin.SetMode(gin.TestMode)
	tmp := t.TempDir()
	cfg := config.DefaultConfig()
	cfg.DataDir = tmp
	cfg.Output.BaseDir = filepath.Join(tmp, "output")

	h := NewHandler(cfg, nil, nil)
	h.voiceSvc = services.NewVoiceService(cfg)
	h.voiceSvc.SetRunnerForTest(func(_ context.Context, args []string) (map[string]interface{}, error) {
		if len(args) == 0 {
			return map[string]interface{}{"ok": true}, nil
		}
		switch args[0] {
		case "status":
			return map[string]interface{}{
				"ok":            true,
				"builtin_count": 50,
				"cloned_count":  1,
			}, nil
		case "list-voices":
			return map[string]interface{}{
				"ok": true,
				"categories": []map[string]interface{}{
					{"id": "loli", "label": "萝莉萌系", "count": 8},
				},
				"builtin": []map[string]interface{}{
					{"voice_id": "loli_soft", "display_name": "软萌萝莉", "category": "loli"},
				},
				"cloned": []map[string]interface{}{},
			}, nil
		case "clone":
			return map[string]interface{}{
				"ok": true,
				"profile": map[string]interface{}{
					"voice_id":     "my_loli",
					"display_name": "我的萝莉",
				},
			}, nil
		case "blend":
			return map[string]interface{}{
				"ok": true,
				"profile": map[string]interface{}{
					"voice_id": "mix_01",
				},
			}, nil
		case "delete":
			return map[string]interface{}{"ok": true, "deleted": true}, nil
		case "synthesize":
			// Write dummy WAV and lip-sync JSON at requested paths
			for i := 0; i < len(args)-1; i++ {
				if args[i] == "--output" {
					_ = os.WriteFile(args[i+1], append([]byte("RIFF\x24\x00\x00\x00WAVEfmt "), make([]byte, 48)...), 0o644)
				}
				if args[i] == "--lip-sync-out" {
					_ = os.WriteFile(args[i+1], []byte(`{"fps":30,"duration_sec":1.2,"frame_count":1,"frames":[{"t":0,"mouth_open":0.8,"viseme":0,"a":0.7,"i":0.1,"u":0,"e":0,"o":0}]}`), 0o644)
				}
			}
			return map[string]interface{}{
				"ok":   true,
				"mode": "local_neural_tts",
				"metrics": map[string]interface{}{
					"duration_sec": 1.2,
					"median_f0_hz": 336.0,
				},
			}, nil
		default:
			return map[string]interface{}{"ok": true}, nil
		}
	})

	r := gin.New()
	api := r.Group("/api")
	h.RegisterVoiceRoutes(api)
	return r, h
}

func makeMinimalWavBytes() []byte {
	buf := make([]byte, 64)
	copy(buf[0:4], "RIFF")
	copy(buf[8:12], "WAVE")
	copy(buf[12:16], "fmt ")
	return buf
}

func TestVoiceRoutesStatusListSynthesizeAndAudioServing(t *testing.T) {
	r, _ := setupVoiceTestRouter(t)

	// 1. GET /api/voice/status
	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/voice/status", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("status expected 200, got %d: %s", rec.Code, rec.Body.String())
	}

	// 2. GET /api/voice/list?category=loli
	rec = httptest.NewRecorder()
	r.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/voice/list?category=loli", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("list expected 200, got %d: %s", rec.Code, rec.Body.String())
	}

	// 3. POST /api/voice/synthesize -> returns audio_url + lip_sync and serves WAV
	body := bytes.NewBufferString(`{"text":"你好呀","voice":"loli_soft","speed":1.0}`)
	req := httptest.NewRequest(http.MethodPost, "/api/voice/synthesize", body)
	req.Header.Set("Content-Type", "application/json")
	rec = httptest.NewRecorder()
	r.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("synthesize expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	var payload struct {
		Success bool                   `json:"success"`
		Data    map[string]interface{} `json:"data"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &payload); err != nil || !payload.Success {
		t.Fatalf("bad synthesize payload: %v %s", err, rec.Body.String())
	}
	audioURL, _ := payload.Data["audio_url"].(string)
	if audioURL == "" {
		t.Fatalf("missing audio_url in response: %v", payload.Data)
	}
	if _, ok := payload.Data["lip_sync"]; !ok {
		t.Fatalf("expected lip_sync timeline attached to synthesize response")
	}

	// 4. GET /api/voice/audio/<file>
	rec = httptest.NewRecorder()
	r.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, audioURL, nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("audio fetch expected 200, got %d", rec.Code)
	}
	if !bytes.HasPrefix(rec.Body.Bytes(), []byte("RIFF")) {
		t.Fatalf("expected WAV bytes from audio endpoint")
	}

	// 5. Reject path traversal on audio route
	rec = httptest.NewRecorder()
	r.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/voice/audio/..%2Fsecret.wav", nil))
	if rec.Code != http.StatusNotFound {
		t.Fatalf("expected 404 for traversal audio name, got %d", rec.Code)
	}
}

func TestVoiceCloneAndBlendEnforceConsentAndValidWav(t *testing.T) {
	r, _ := setupVoiceTestRouter(t)

	// 1. Fail-closed without consent_confirmed=true
	var buf bytes.Buffer
	mw := multipart.NewWriter(&buf)
	_ = mw.WriteField("voice_id", "my_loli")
	_ = mw.WriteField("consent_confirmed", "false")
	part, _ := mw.CreateFormFile("file", "sample.wav")
	_, _ = part.Write(makeMinimalWavBytes())
	_ = mw.Close()

	req := httptest.NewRequest(http.MethodPost, "/api/voice/clone", &buf)
	req.Header.Set("Content-Type", mw.FormDataContentType())
	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, req)
	if rec.Code != http.StatusForbidden {
		t.Fatalf("clone without consent expected 403, got %d: %s", rec.Code, rec.Body.String())
	}

	// 2. Reject non-WAV magic header even with consent
	var badBuf bytes.Buffer
	mw2 := multipart.NewWriter(&badBuf)
	_ = mw2.WriteField("voice_id", "my_loli")
	_ = mw2.WriteField("consent_confirmed", "true")
	part2, _ := mw2.CreateFormFile("file", "fake.wav")
	_, _ = part2.Write(bytes.Repeat([]byte("NOTAWAV"), 10))
	_ = mw2.Close()

	req2 := httptest.NewRequest(http.MethodPost, "/api/voice/clone", &badBuf)
	req2.Header.Set("Content-Type", mw2.FormDataContentType())
	rec2 := httptest.NewRecorder()
	r.ServeHTTP(rec2, req2)
	if rec2.Code != http.StatusBadRequest {
		t.Fatalf("fake wav expected 400, got %d: %s", rec2.Code, rec2.Body.String())
	}

	// 3. Valid WAV + consent_confirmed=true succeeds
	var okBuf bytes.Buffer
	mw3 := multipart.NewWriter(&okBuf)
	_ = mw3.WriteField("voice_id", "my_loli")
	_ = mw3.WriteField("name", "我的萝莉")
	_ = mw3.WriteField("consent_confirmed", "true")
	part3, _ := mw3.CreateFormFile("file", "sample.wav")
	_, _ = part3.Write(makeMinimalWavBytes())
	_ = mw3.Close()

	req3 := httptest.NewRequest(http.MethodPost, "/api/voice/clone", &okBuf)
	req3.Header.Set("Content-Type", mw3.FormDataContentType())
	rec3 := httptest.NewRecorder()
	r.ServeHTTP(rec3, req3)
	if rec3.Code != http.StatusOK {
		t.Fatalf("valid clone expected 200, got %d: %s", rec3.Code, rec3.Body.String())
	}

	// 4. Blend without consent fails closed (403)
	blendDenied := httptest.NewRequest(
		http.MethodPost,
		"/api/voice/blend",
		bytes.NewBufferString(`{"voice_id":"mix_01","source_a":"a","source_b":"b","alpha":0.5,"consent_confirmed":false}`),
	)
	blendDenied.Header.Set("Content-Type", "application/json")
	rec4 := httptest.NewRecorder()
	r.ServeHTTP(rec4, blendDenied)
	if rec4.Code != http.StatusForbidden {
		t.Fatalf("blend without consent expected 403, got %d: %s", rec4.Code, rec4.Body.String())
	}

	// 5. Blend with consent succeeds (200)
	blendOK := httptest.NewRequest(
		http.MethodPost,
		"/api/voice/blend",
		bytes.NewBufferString(`{"voice_id":"mix_01","source_a":"a","source_b":"b","alpha":0.5,"consent_confirmed":true}`),
	)
	blendOK.Header.Set("Content-Type", "application/json")
	rec5 := httptest.NewRecorder()
	r.ServeHTTP(rec5, blendOK)
	if rec5.Code != http.StatusOK {
		t.Fatalf("blend with consent expected 200, got %d: %s", rec5.Code, rec5.Body.String())
	}
}

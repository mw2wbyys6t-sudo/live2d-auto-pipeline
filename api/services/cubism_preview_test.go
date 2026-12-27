package services

import (
	"bytes"
	"compress/zlib"
	"context"
	"encoding/base64"
	"errors"
	"math"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"live2d-api/config"
)

func TestCubismPreviewResolveLocalOnly(t *testing.T) {
	root := t.TempDir()
	model := filepath.Join(root, "import", "model.model3.json")
	if err := os.MkdirAll(filepath.Dir(model), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(model, []byte(`{"Version":3}`), 0600); err != nil {
		t.Fatal(err)
	}
	cfg := &config.Config{Output: config.OutputConfig{BaseDir: root}}
	for _, value := range []string{"/output/import/model.model3.json", "http://127.0.0.1:8137/output/import/model.model3.json?t=1", "http://localhost/output/import/model.model3.json", "http://[::1]/output/import/model.model3.json"} {
		got, err := ResolveCubismPreviewModel(cfg, nil, value)
		if err != nil || !strings.EqualFold(got, model) {
			t.Fatalf("%s => %s, %v", value, got, err)
		}
	}
	for _, value := range []string{
		"https://127.0.0.1/output/import/model.model3.json", "http://example.org/output/import/model.model3.json",
		"//example.org/output/import/model.model3.json", "http://user@localhost/output/import/model.model3.json",
		"/output/import/model.model3.json#part", "/output/../import/model.model3.json",
		"/output/import//model.model3.json", "/output/import/%2e%2e/model.model3.json",
		"/output/import/%252e%252e/model.model3.json", "/output/C:/model.model3.json",
		"/output/import\\model.model3.json", "/output/import/model.png", "/output/import/missing.model3.json",
		"file:///output/import/model.model3.json", "/api/production/jobs/x/artifacts/model.model3.json",
	} {
		if got, err := ResolveCubismPreviewModel(cfg, nil, value); err == nil {
			t.Errorf("accepted %q => %s", value, got)
		}
	}
	if _, err := ResolveCubismPreviewModel(nil, nil, "/output/model.model3.json"); err == nil {
		t.Fatal("nil config accepted")
	}
}

type cubismPreviewWriter struct{ write func([]byte) (int, error) }

func (w cubismPreviewWriter) Write(p []byte) (int, error) { return w.write(p) }
func (w cubismPreviewWriter) Close() error                { return nil }

func TestCubismPreviewFrameValidationAndCleanup(t *testing.T) {
	m := NewCubismPreviewManager(&config.Config{})
	defer m.Close()
	if _, _, _, err := m.Frame(context.Background(), "missing", nil); !errors.Is(err, ErrCubismPreviewMissing) {
		t.Fatal(err)
	}
	for _, values := range []map[string]float64{{"": 0}, {strings.Repeat("x", 129): 0}, {"x": math.NaN()}, {"x": math.Inf(1)}} {
		if _, _, _, err := m.Frame(context.Background(), "missing", values); err == nil {
			t.Fatal("invalid values accepted")
		}
	}
	values := map[string]float64{}
	for i := 0; i < 513; i++ {
		values[string(rune(0x1000+i))] = 1
	}
	if _, _, _, err := m.Frame(context.Background(), "missing", values); err == nil {
		t.Fatal("oversized values accepted")
	}
	done := make(chan struct{})
	closed := false
	s := &cubismPreviewSession{replies: make(chan cubismPreviewReply, 1), done: done, cancel: func() { closed = true; close(done) }}
	s.input = cubismPreviewWriter{write: func(data []byte) (int, error) {
		if !strings.Contains(string(data), `"ParamAngleX":12`) {
			t.Errorf("unexpected request %s", data)
		}
		s.replies <- cubismPreviewReply{OK: true, Type: "frame", PNG: base64.StdEncoding.EncodeToString([]byte("\x89PNG\r\n\x1a\ntest")), Index: 3, RenderMS: 4.5}
		return len(data), nil
	}}
	m.sessions["test"] = s
	s.mu.Lock()
	if _, _, _, err := m.Frame(context.Background(), "test", nil); !errors.Is(err, ErrCubismPreviewBusy) {
		t.Fatal(err)
	}
	s.mu.Unlock()
	data, index, ms, err := m.Frame(context.Background(), "test", map[string]float64{"ParamAngleX": 12})
	if err != nil || len(data) != 12 || index != 3 || ms != 4.5 {
		t.Fatalf("%q %d %f %v", data, index, ms, err)
	}
	m.Remove("test")
	m.Remove("test")
	if !closed || len(m.sessions) != 0 {
		t.Fatal("session leaked")
	}
}

func TestCubismPreviewRejectInvalidWorkerReply(t *testing.T) {
	for _, reply := range []cubismPreviewReply{
		{OK: true, Type: "ready"}, {OK: true, Type: "frame", PNG: "not base64"},
		{OK: true, Type: "frame", PNG: base64.StdEncoding.EncodeToString([]byte("not png"))},
		{OK: false, Error: "bad model"},
	} {
		m := NewCubismPreviewManager(&config.Config{})
		done := make(chan struct{})
		s := &cubismPreviewSession{replies: make(chan cubismPreviewReply, 1), done: done, cancel: func() { close(done) }}
		s.input = cubismPreviewWriter{write: func(p []byte) (int, error) { s.replies <- reply; return len(p), nil }}
		m.sessions["test"] = s
		if _, _, _, err := m.Frame(context.Background(), "test", nil); err == nil {
			t.Fatal("invalid worker reply accepted")
		}
		if len(m.sessions) != 0 {
			t.Fatal("failed session retained")
		}
		m.Close()
	}
}

func TestCubismPreviewCreateRejectBeforeSpawn(t *testing.T) {
	m := NewCubismPreviewManager(&config.Config{Python: config.PythonConfig{PythonPath: "missing-python", ScriptsDir: t.TempDir()}})
	defer m.Close()
	for _, wh := range [][2]int{{0, 0}, {127, 768}, {512, 1025}, {2048, 2048}} {
		if _, err := m.Create(context.Background(), "missing", wh[0], wh[1]); err == nil {
			t.Fatal("invalid dimensions accepted")
		}
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := m.Create(ctx, "missing", 512, 768); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	m.mu.Lock()
	m.starting = 2
	m.mu.Unlock()
	if _, err := m.Create(context.Background(), "missing", 512, 768); !errors.Is(err, ErrCubismPreviewBusy) {
		t.Fatal(err)
	}
	m.mu.Lock()
	m.starting = 0
	m.mu.Unlock()
	m.Close()
	if _, err := m.Create(context.Background(), "missing", 512, 768); !errors.Is(err, ErrCubismPreviewMissing) {
		t.Fatal(err)
	}
}

func TestCubismPreviewPremultipliedFrameProtocol(t *testing.T) {
	var compressed bytes.Buffer
	writer := zlib.NewWriter(&compressed)
	_, _ = writer.Write([]byte{1, 2, 3, 4})
	_ = writer.Close()
	for _, valid := range []bool{true, false} {
		m := NewCubismPreviewManager(&config.Config{})
		done := make(chan struct{})
		s := &cubismPreviewSession{replies: make(chan cubismPreviewReply, 1), done: done, cancel: func() { close(done) }}
		s.input = cubismPreviewWriter{write: func(data []byte) (int, error) {
			if !strings.Contains(string(data), `"pixel_format":"rgba_premultiplied_deflate"`) {
				t.Errorf("pixel format not forwarded %s", data)
			}
			format := "rgba_premultiplied_deflate"
			if !valid {
				format = "png"
			}
			s.replies <- cubismPreviewReply{OK: true, Type: "frame", Data: base64.StdEncoding.EncodeToString(compressed.Bytes()), PixelFormat: format, Index: 5}
			return len(data), nil
		}}
		m.sessions["raw"] = s
		data, index, _, err := m.FrameFormat(context.Background(), "raw", nil, "rgba_premultiplied_deflate")
		if valid && (err != nil || index != 5 || !bytes.Equal(data, compressed.Bytes())) {
			t.Fatalf("valid frame rejected %v", err)
		}
		if !valid && (err == nil || len(m.sessions) != 0) {
			t.Fatal("mismatched format accepted or session leaked")
		}
		m.Close()
	}
	m := NewCubismPreviewManager(&config.Config{})
	defer m.Close()
	if _, _, _, err := m.FrameFormat(context.Background(), "missing", nil, "jpeg"); err == nil {
		t.Fatal("unknown pixel format accepted")
	}
}

package services

import (
	"os/exec"
	"strings"
	"sync"
	"testing"
	"time"
)

// 桌宠跟随依赖「readLoop 解析 tracking_frame → 分发给 frameSink」这一条链路。
// 这里用合成 JSON Lines 直接驱动 readLoop，验证：
//  1. 带 blendshapes 的帧（真实检测到人脸）会分发参数；
//  2. 不带 blendshapes 的帧（画面中无人脸）不分发，让桌宠回落到待机动画；
//  3. 取消订阅（SetFrameSink(nil)）后不再分发。
func TestReadLoopForwardsFramesOnlyWhenFaceDetected(t *testing.T) {
	const stream = `{"type":"ready","version":"1.0.0","has_camera":true,"has_model":true}
{"type":"frame","blendshapes":{"eyeBlinkLeft":0.1},"live2d_params":{"ParamAngleX":12.5,"ParamMouthOpenY":0.3},"fps":30}
{"type":"frame","live2d_params":{"ParamAngleX":99.0},"fps":30}
{"type":"stopped"}
`

	var mu sync.Mutex
	var got []map[string]float64

	nb := NewNativeBridge(nil, nil)
	nb.SetFrameSink(func(params map[string]float64) {
		mu.Lock()
		got = append(got, params)
		mu.Unlock()
	})

	nb.readLoop(strings.NewReader(stream))

	mu.Lock()
	defer mu.Unlock()
	if len(got) != 1 {
		t.Fatalf("应只分发 1 帧（仅检测到人脸的那帧），实为 %d 帧: %v", len(got), got)
	}
	if got[0]["ParamAngleX"] != 12.5 || got[0]["ParamMouthOpenY"] != 0.3 {
		t.Fatalf("分发参数不匹配: %v", got[0])
	}
	if nb.IsRunning() {
		t.Fatalf("stopped 消息后 running 应为 false")
	}
}

func TestLatestFrameStoresNewestAndClearsOnStop(t *testing.T) {
	const stream = `{"type":"frame","blendshapes":{"jawOpen":0.2},"live2d_params":{"ParamAngleX":12.5},"fps":30}
{"type":"frame","blendshapes":{"jawOpen":0.4},"live2d_params":{"ParamAngleX":22.5},"fps":31}
`
	nb := NewNativeBridge(nil, nil)
	nb.readLoop(strings.NewReader(stream))
	frame, ok := nb.LatestFrame()
	if !ok {
		t.Fatal("应保留最新面捕帧")
	}
	params, _ := frame["live2d_params"].(map[string]float64)
	if params["ParamAngleX"] != 22.5 {
		t.Fatalf("应保留最新帧参数，实为 %v", params)
	}
	nb.readLoop(strings.NewReader(`{"type":"stopped"}` + "\n"))
	if _, ok := nb.LatestFrame(); ok {
		t.Fatal("stopped 后应清空最新帧")
	}
}

// 取消订阅后不应再收到任何帧。
func TestFrameSinkUnsubscribe(t *testing.T) {
	calls := 0
	nb := NewNativeBridge(nil, nil)
	nb.SetFrameSink(func(map[string]float64) { calls++ })
	nb.SetFrameSink(nil)

	nb.readLoop(strings.NewReader(
		`{"type":"frame","blendshapes":{"jawOpen":0.5},"live2d_params":{"ParamAngleX":1.0}}` + "\n",
	))

	if calls != 0 {
		t.Fatalf("取消订阅后仍收到 %d 次回调", calls)
	}
}

// 非法帧不应打断读取循环，也不应触发回调。
func TestReadLoopSkipsMalformedLines(t *testing.T) {
	calls := 0
	nb := NewNativeBridge(nil, nil)
	nb.SetFrameSink(func(map[string]float64) { calls++ })

	nb.readLoop(strings.NewReader("not-json\n" + `{"type":"frame"}` + "\n" + "\n"))

	if calls != 0 {
		t.Fatalf("非法帧触发了 %d 次回调", calls)
	}
}

func TestTrackingStartCommandPassesCameraSelection(t *testing.T) {
	opts := normalizeTrackingOptions(TrackingOptions{
		Source:   TrackingSourceCamera,
		CameraID: 3,
		Width:    1280,
		Height:   720,
		FPS:      24,
	})
	cmd := trackingStartCommand(opts)
	if cmd["camera_id"] != 3 {
		t.Fatalf("camera_id 未透传: %v", cmd["camera_id"])
	}
	if cmd["width"] != 1280 || cmd["height"] != 720 || cmd["fps"] != 24 {
		t.Fatalf("帧参数未透传: %v", cmd)
	}
}

func TestVideoWorkerArgsIncludeVideoPathAndLoop(t *testing.T) {
	script := "/tmp/app/scripts/face_video_tracker.py"
	args := videoWorkerArgs(script, TrackingOptions{
		VideoPath: "/clips/demo.mp4",
		Width:     640,
		Height:    480,
		FPS:       30,
		VideoLoop: true,
	})
	joined := strings.Join(args, " ")
	for _, want := range []string{script, "--video /clips/demo.mp4", "--width 640", "--height 480", "--fps 30", "--loop"} {
		if !strings.Contains(joined, want) {
			t.Fatalf("视频面捕参数缺少 %q: %s", want, joined)
		}
	}
	noLoop := strings.Join(videoWorkerArgs(script, TrackingOptions{VideoPath: "a.mp4", VideoLoop: false}), " ")
	if strings.Contains(noLoop, "--loop") {
		t.Fatalf("单次播放不应带 --loop: %s", noLoop)
	}
}

func TestLatestFrameExpiresAfterTTL(t *testing.T) {
	nb := NewNativeBridge(nil, nil)
	nb.setLatestFrame(map[string]interface{}{
		"live2d_params": map[string]float64{"ParamAngleX": 1.0},
	})
	if _, ok := nb.LatestFrame(); !ok {
		t.Fatal("新帧应可读取")
	}
	nb.frameMu.Lock()
	nb.latestFrameAt = time.Now().Add(-latestFrameMaxAge - time.Millisecond)
	nb.frameMu.Unlock()
	if _, ok := nb.LatestFrame(); ok {
		t.Fatal("超过 TTL 的旧帧必须失效，避免死帧被当作实时帧")
	}
}

func TestLatestFrameZeroTimestampAndDuplicateDoesNotRenewTTL(t *testing.T) {
	const frame = `{"type":"frame","timestamp_ms":0,"has_face":true,"live2d_params":{"ParamEyeLOpen":0.8}}` + "\n"
	nb := NewNativeBridge(nil, nil)
	calls := 0
	nb.SetFrameSink(func(p map[string]float64) {
		calls++
		p["ParamEyeLOpen"] = 0
	})
	nb.readLoop(strings.NewReader(frame))
	first, ok := nb.LatestFrame()
	if !ok || first["timestamp"] != uint64(0) || first["has_face"] != true ||
		first["live2d_params"].(map[string]float64)["ParamEyeLOpen"] != 0.8 {
		t.Fatal("video's first sample must survive a zero timestamp and a mutable subscriber", first)
	}
	first["live2d_params"].(map[string]float64)["ParamEyeLOpen"] = 0
	again, _ := nb.LatestFrame()
	if again["live2d_params"].(map[string]float64)["ParamEyeLOpen"] != 0.8 {
		t.Fatal("caller mutated the cached frame")
	}
	nb.frameMu.Lock()
	nb.latestFrameAt = time.Now().Add(-2 * latestFrameMaxAge)
	nb.frameMu.Unlock()
	nb.readLoop(strings.NewReader(frame))
	if _, ok := nb.LatestFrame(); ok || calls != 1 {
		t.Fatal("repeated timestamps must not revive an expired frame")
	}
}

func TestReadLoopFaceLossSuppressesNeutralControls(t *testing.T) {
	for _, signal := range []string{
		`"blendshapes":{}`,
		`"has_face":false,"blendshapes":{"jawOpen":0.4}`,
		`"landmark_count":0`,
	} {
		nb := NewNativeBridge(nil, nil)
		calls := 0
		nb.SetFrameSink(func(map[string]float64) { calls++ })
		stream := `{"type":"frame","blendshapes":{"jawOpen":0.2},"timestamp_ms":1700000000123,"live2d_params":{"ParamAngleX":12.5}}` + "\n" +
			`{"type":"frame","timestamp_ms":1700000000156,"live2d_params":{"ParamAngleX":0},` + signal + "}\n"
		nb.readLoop(strings.NewReader(stream))
		f, ok := nb.LatestFrame()
		if !ok || f["timestamp"] != uint64(1700000000156) || f["has_face"] != false ||
			f["live2d_params"] != nil || f["blendshapes"] != nil || calls != 1 {
			t.Fatalf("lost tracking must not drive the pet or keep the prior expression: %v, calls %d", f, calls)
		}
	}
}

func TestSessionLateExitCannotClobberReplacement(t *testing.T) {
	old, current := &exec.Cmd{}, &exec.Cmd{}
	nb := NewNativeBridge(nil, nil)
	nb.cmd = current
	nb.running.Store(true)
	nb.source.Store(TrackingSourceVideo)
	nb.setLatestFrame(map[string]interface{}{"timestamp": uint64(7)})
	nb.SetFrameSink(func(map[string]float64) { t.Error("stale process drove pet") })
	for _, stream := range []string{
		`{"type":"frame","timestamp_ms":2,"blendshapes":{"jawOpen":0.6},"live2d_params":{"ParamMouthOpenY":0.6}}`,
		`{"type":"error","message":"previous camera"}`,
		`{"type":"stopped"}`, "",
	} {
		nb.readSession(old, strings.NewReader(stream))
		f, ok := nb.LatestFrame()
		if !ok || f["timestamp"] != uint64(7) || nb.cmd != current ||
			!nb.IsRunning() || nb.ActiveSource() != TrackingSourceVideo || nb.LastError() != "" {
			t.Fatalf("replacement affected by old stdout: %v", f)
		}
	}
}

func TestSessionEndResetsPollerAndPreservesWorkerError(t *testing.T) {
	for _, tc := range []struct{ end, message string }{
		{"", ""},
		{`{"type":"stopped"}`, ""},
		{`{"type":"error","message":"camera unavailable"}`, "camera unavailable"},
	} {
		nb := NewNativeBridge(nil, nil)
		nb.cmd = &exec.Cmd{}
		nb.running.Store(true)
		nb.source.Store(TrackingSourceCamera)
		nb.setLatestFrame(map[string]interface{}{"timestamp": uint64(123)})
		nb.readSession(nb.cmd, strings.NewReader(tc.end))
		if _, ok := nb.LatestFrame(); ok || nb.IsRunning() || nb.cmd != nil ||
			nb.ActiveSource() != "" || nb.LastError() != tc.message {
			t.Fatalf("stale state after %q: running=%v, error=%q", tc.end, nb.IsRunning(), nb.LastError())
		}
	}
}

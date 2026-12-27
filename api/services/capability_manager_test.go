package services

import (
	"testing"
	"time"

	"live2d-api/config"
)

// TestCapabilityManager_RejectsUnknownGroup 验证下载白名单：非白名单组名（含命令注入
// 尝试）必须被拒绝，不能把任意 pip spec 透传给后台安装进程。
func TestCapabilityManager_RejectsUnknownGroup(t *testing.T) {
	cm := NewCapabilityManager(config.DefaultConfig())

	cases := []string{
		"torch; rm -rf /",
		"",
		"shell_injection",
		"rembg --upgrade-all",
		"../evil",
	}
	for _, g := range cases {
		if _, err := cm.Download(g); err == nil {
			t.Errorf("白名单应拒绝组 %q，但没有返回错误", g)
		}
	}
}

// TestCapabilityManager_AcceptsWhitelistedGroup 验证白名单组能进入 running 状态
// （不等待后台 pip 真正完成，只断言任务被接受且状态为 running）。
func TestCapabilityManager_AcceptsWhitelistedGroup(t *testing.T) {
	cm := NewCapabilityManager(config.DefaultConfig())
	release := make(chan struct{})
	cm.pipRunner = func(_ []string, _ *string) error { <-release; return nil }
	defer close(release)
	job, err := cm.Download("tts")
	if err != nil {
		t.Fatalf("白名单组 tts 应被接受: %v", err)
	}
	if job.Status != "running" {
		t.Errorf("新任务状态应为 running，got %s", job.Status)
	}
	job.Status = "failed"
	if actual := cm.Status("tts"); actual.Status != "running" {
		t.Fatal("mutable job state escaped")
	}
	if _, err := cm.Download("asr"); err == nil {
		t.Fatal("concurrent installation accepted")
	}
}

func TestCapabilityManagerWritableIsolation(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.DataDir = t.TempDir()
	cm := NewCapabilityManager(cfg)
	steps := cm.targetInstallSteps("diffusion", "windows")
	if len(steps) != 1 || !contains(steps[0], "--target") || !contains(steps[0], "diffusion") || !contains(steps[0], "torch==2.14.1") {
		t.Fatalf("%v", steps)
	}
	cm.pipRunner = func(_ []string, tail *string) error { *tail = "fixture completed"; return nil }
	if _, err := cm.Download("diffusion"); err != nil {
		t.Fatal(err)
	}
	for deadline := time.Now().Add(time.Second); time.Now().Before(deadline); {
		if job := cm.Status("diffusion"); job.Status == "done" {
			return
		}
		time.Sleep(time.Millisecond)
	}
	t.Fatal("fixture install did not finish")
}

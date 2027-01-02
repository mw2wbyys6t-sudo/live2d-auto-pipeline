package services

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"live2d-api/config"
)

func resetMossProbeCooldown(s *SettingsService) {
	s.mu.Lock()
	delete(s.lastProbe, "moss")
	s.mu.Unlock()
}

func TestMossValidateBaseURLAndModel(t *testing.T) {
	for _, bad := range []string{
		"http://evil.example.com",
		"https://user:pass@api.moss.cn",
		"https://user@api.moss.cn",
		"file:///etc/passwd",
		"ftp://api.moss.cn",
		"https://api.moss.cn/a b",
		"https://api.moss.cn/a\\b",
		"https://api.moss.cn/?token=1",
		"   ",
		strings.Repeat("https://a.example/", 40),
	} {
		svc, _ := newTestSettingsService(t)
		p := svc.Get().Providers
		p.Moss.BaseURL = bad
		if _, _, err := svc.Update(SettingsUpdate{Providers: &p}); !errors.Is(err, ErrInvalidSettings) {
			t.Errorf("MOSS BaseURL %q 应被拒绝，got %v", bad, err)
		}
	}
	for _, good := range []string{"", "https://api.moss.cn", "https://gateway.example.com/custom", "http://127.0.0.1:18080", "http://localhost:18080"} {
		svc, _ := newTestSettingsService(t)
		p := svc.Get().Providers
		p.Moss.BaseURL = good
		if _, _, err := svc.Update(SettingsUpdate{Providers: &p}); err != nil {
			t.Errorf("MOSS BaseURL %q 应被接受，got %v", good, err)
		}
	}

	for _, badModel := range []string{" custom", "custom ", strings.Repeat("m", 121), "bad\nmodel", "bad\x00model"} {
		svc, _ := newTestSettingsService(t)
		p := svc.Get().Providers
		p.Moss.Model = badModel
		if _, _, err := svc.Update(SettingsUpdate{Providers: &p}); !errors.Is(err, ErrInvalidSettings) {
			t.Errorf("MOSS Model %q 应被拒绝，got %v", badModel, err)
		}
	}
	for _, goodModel := range []string{"", "moss-image-sft-1.0", "custom-model-2"} {
		svc, _ := newTestSettingsService(t)
		p := svc.Get().Providers
		p.Moss.Model = goodModel
		if _, _, err := svc.Update(SettingsUpdate{Providers: &p}); err != nil {
			t.Errorf("MOSS Model %q 应被接受，got %v", goodModel, err)
		}
	}
}

// TestMossVaultSaveAndFreeProbeEndToEnd 用真实 Python（testPythonPath）在隔离临时目录里
// 完成：Go Update 保存 MOSS Key -> 加密保险库 -> 全新 Python 进程读取保险库并做免费检查。
// 全程零网络生图、零真实密钥，HOME/数据目录/主密钥路径全部指向 t.TempDir()。
func TestMossVaultSaveAndFreeProbeEndToEnd(t *testing.T) {
	python := testPythonPath(t)
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	t.Setenv("LIVE2D_SETTINGS_FILE", filepath.Join(dir, "settings.json"))
	t.Setenv("LIVE2D_DATA_DIR", filepath.Join(dir, "data"))
	t.Setenv("LIVE2D_VAULT_KEY_FILE", filepath.Join(dir, "keys", "vault.key"))
	t.Setenv("HOME", filepath.Join(dir, "home"))
	t.Setenv("XDG_CONFIG_HOME", filepath.Join(dir, "xdg"))
	t.Setenv("MOSS_API_KEY", "")
	t.Setenv("MOSS_BASE_URL", "")
	t.Setenv("MOSS_MODEL", "")

	cfg := config.DefaultConfig()
	cfg.DataDir = dir
	cfg.Output.BaseDir = filepath.Join(dir, "output")
	cfg.Python.PythonPath = python
	cfg.Python.ScriptsDir = root
	cfg.Python.TimeoutSec = 60
	if err := os.MkdirAll(cfg.Output.BaseDir, 0o755); err != nil {
		t.Fatal(err)
	}
	svc := NewSettingsService(cfg, NewPythonBridge(cfg))
	ctx := context.Background()
	const fakeKey = "unit-test-moss-key-123"

	// 1. 未配置 Key 时默认免费检查返回 ok=false、paid=false、charged_credits=0
	before, err := svc.TestProvider(ctx, "moss", false)
	if err != nil {
		t.Fatalf("免费检查不应报错: %v", err)
	}
	if before["ok"] != false || before["paid"] != false {
		t.Fatalf("缺 Key 时免费检查应 ok=false, paid=false: %+v", before)
	}
	if c, ok := before["charged_credits"].(float64); !ok || c != 0 {
		t.Fatalf("缺 Key 时 charged_credits 应为 0: %+v", before["charged_credits"])
	}
	resetMossProbeCooldown(svc)

	// 2. 保存自定义 base_url/model 与 MOSS Key
	p := svc.Get().Providers
	p.Moss.BaseURL = "http://127.0.0.1:18080"
	p.Moss.Model = "custom-moss-model"
	updated, warnings, err := svc.Update(SettingsUpdate{
		Secrets:   map[string]string{"moss": fakeKey},
		Providers: &p,
	})
	if err != nil || len(warnings) != 0 {
		t.Fatalf("保存 MOSS Key 失败: err=%v warnings=%v", err, warnings)
	}
	if updated.Providers.Moss.BaseURL != p.Moss.BaseURL || updated.Providers.Moss.Model != p.Moss.Model {
		t.Fatalf("Moss 非敏感设置未持久化: %+v", updated.Providers.Moss)
	}
	data, err := os.ReadFile(filepath.Join(dir, "settings.json"))
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(data), fakeKey) {
		t.Fatal("settings.json 不得写入 MOSS Key 明文")
	}
	// python_bridge 会用 cfg.DataDir 覆盖子进程的 LIVE2D_DATA_DIR（dir 本身在 t.TempDir() 内），
	// 主密钥路径则由 LIVE2D_VAULT_KEY_FILE 固定在 dir/keys 下，二者均完全隔离在临时目录。
	vaultCipher := filepath.Join(dir, ".env.encrypted")
	cipherBytes, err := os.ReadFile(vaultCipher)
	if err != nil || len(cipherBytes) == 0 {
		t.Fatalf("加密保险库文件未生成: %v", err)
	}
	if strings.Contains(string(cipherBytes), fakeKey) {
		t.Fatal("保险库文件包含明文 Key")
	}

	// 3. 保存后全新 Python 子进程从保险库读到 Key，免费检查通过且未扣费
	after, err := svc.TestProvider(ctx, "moss", false)
	if err != nil {
		t.Fatalf("保存 Key 后免费检查出错: %v", err)
	}
	if after["ok"] != true || after["paid"] != false {
		t.Fatalf("已配 Key 免费检查应 ok=true, paid=false: %+v", after)
	}
	if c, ok := after["charged_credits"].(float64); !ok || c != 0 {
		t.Fatalf("免费检查 charged_credits 应为 0: %+v", after)
	}
	if _, hasImg := after["image_url"]; hasImg {
		t.Fatalf("免费检查不应返回 image_url: %+v", after)
	}
	serialized := fmt.Sprint(after)
	if strings.Contains(serialized, fakeKey) {
		t.Fatal("探针返回值不得包含 Key")
	}
	if _, ok := after["image_path"]; ok {
		t.Fatalf("免费检查不应返回 image_path: %+v", after)
	}
	resetMossProbeCooldown(svc)

	// 4. 空字符串删除 Key（幂等）后免费检查重新提示未配置
	if _, _, err := svc.Update(SettingsUpdate{Secrets: map[string]string{"moss": ""}}); err != nil {
		t.Fatalf("删除 MOSS Key 失败: %v", err)
	}
	afterDelete, err := svc.TestProvider(ctx, "moss", false)
	if err != nil || afterDelete["ok"] != false || afterDelete["paid"] != false {
		t.Fatalf("删除 Key 后免费检查应 ok=false: %+v err=%v", afterDelete, err)
	}
}

// TestProbeProviderBridgeConfirmPaidPassthrough 用假解释器脚本验证 Go 桥确实把
// confirm_paid 与 moss base_url/model 写入 params.json，并保留 image_path -> image_url 转换。
func TestProbeProviderBridgeConfirmPaidPassthrough(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("测试使用 POSIX shell 脚本作为假解释器")
	}
	dir := t.TempDir()
	capture := filepath.Join(dir, "captured_params.json")
	t.Setenv("MOSS_FAKE_CAPTURE", capture)
	script := filepath.Join(dir, "fake-python")
	content := "#!/bin/sh\ncp \"$2\" \"$MOSS_FAKE_CAPTURE\"\n" +
		"if grep -q '\"confirm_paid\":true' \"$2\"; then\n" +
		"  printf '%s\\n' '{\"ok\": true, \"paid\": true, \"charged_credits\": 4, \"image_path\": \"" + filepath.Join(dir, "probes", "probe.png") + "\"}'\n" +
		"else\n" +
		"  printf '%s\\n' '{\"ok\": true, \"paid\": false, \"charged_credits\": 0, \"message\": \"本地检查通过\"}'\n" +
		"fi\n"
	if err := os.WriteFile(script, []byte(content), 0o755); err != nil {
		t.Fatal(err)
	}

	cfg := config.DefaultConfig()
	cfg.Output.BaseDir = dir
	cfg.DataDir = dir
	cfg.Python.PythonPath = script
	cfg.Python.ScriptsDir = dir
	t.Setenv("LIVE2D_SETTINGS_FILE", filepath.Join(dir, "settings.json"))
	p := config.DefaultImageSettings().Providers
	p.Moss.BaseURL = "http://127.0.0.1:18080"
	p.Moss.Model = "bridge-model"
	svc := NewSettingsService(cfg, NewPythonBridge(cfg))
	if _, _, err := svc.Update(SettingsUpdate{Providers: &p}); err != nil {
		t.Fatalf("预存 Moss 非敏感配置失败: %v", err)
	}

	resPaid, err := svc.TestProvider(context.Background(), "moss", true)
	if err != nil {
		t.Fatalf("付费探针桥接失败: %v", err)
	}
	if resPaid["paid"] != true || resPaid["image_url"] == nil {
		t.Fatalf("付费探针结果转换不符合预期: %+v", resPaid)
	}
	if _, ok := resPaid["image_path"]; ok {
		t.Fatal("image_path 绝对路径应被移除")
	}
	raw, _ := os.ReadFile(capture)
	var params map[string]interface{}
	if err := json.Unmarshal(raw, &params); err != nil {
		t.Fatalf("捕获 params.json 失败: %v", err)
	}
	if params["confirm_paid"] != true || params["base_url"] != "http://127.0.0.1:18080" || params["model"] != "bridge-model" {
		t.Fatalf("桥接参数未透传: %v", params)
	}

	resetMossProbeCooldown(svc)
	resFree, err := svc.TestProvider(context.Background(), "moss", false)
	if err != nil {
		t.Fatalf("免费探针桥接失败: %v", err)
	}
	if resFree["paid"] != false || resFree["message"] != "本地检查通过" {
		t.Fatalf("免费探针结果不符合预期: %+v", resFree)
	}
	raw, _ = os.ReadFile(capture)
	if err := json.Unmarshal(raw, &params); err != nil {
		t.Fatal(err)
	}
	if params["confirm_paid"] != false {
		t.Fatalf("默认免费检查应传 confirm_paid=false: %v", params)
	}
}

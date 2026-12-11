package services

// P4-C(补)/D：登记上传作品的 image_path 必须限定在输出根内。
//
// 此前只 os.Stat 存在性、无 base 约束，本机任意进程可借 POST /api/generations
// 探测文件系统并把任意绝对路径写进 generations.json。归属校验必须先于 os.Stat，
// 否则错误差异本身就成了存在性 oracle。

import (
	"errors"
	"os"
	"path/filepath"
	"testing"

	"live2d-api/config"
)

func newRecordWorkCfg(t *testing.T) (*config.Config, string) {
	t.Helper()
	base := t.TempDir()
	cfg := config.DefaultConfig()
	cfg.Output.BaseDir = base
	return cfg, base
}

func TestRecordUploadedWorkRejectsPathOutsideBase(t *testing.T) {
	cfg, _ := newRecordWorkCfg(t)

	// 输出根之外、真实存在的文件：必须被归属校验拦下（而非走到 os.Stat 的存在性差异）。
	outside := filepath.Join(t.TempDir(), "secret.png")
	if err := os.WriteFile(outside, []byte("fake-png"), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := RecordUploadedWork(cfg, outside, "", "n", "c"); !errors.Is(err, ErrPathOutsideBase) {
		t.Fatalf("根外存在文件应被归属校验拒绝，实得 %v", err)
	}

	// 根外不存在的路径同样必须先被归属校验拒绝（避免存在性 oracle 泄露）。
	missing := filepath.Join(t.TempDir(), "nope.png")
	if _, err := RecordUploadedWork(cfg, missing, "", "n", "c"); !errors.Is(err, ErrPathOutsideBase) {
		t.Fatalf("根外不存在路径也应被归属校验拒绝，实得 %v", err)
	}

	// 词法穿越（.. 逃出 base）也必须拦下。
	traversal := filepath.Join(cfg.Output.BaseDir, "..", "..", "etc", "passwd")
	if _, err := RecordUploadedWork(cfg, traversal, "", "n", "c"); !errors.Is(err, ErrPathOutsideBase) {
		t.Fatalf(".. 穿越应被拒绝，实得 %v", err)
	}
}

func TestRecordUploadedWorkAcceptsPathInsideBase(t *testing.T) {
	cfg, base := newRecordWorkCfg(t)
	inside := filepath.Join(base, "uploads", "photo.png")
	if err := os.MkdirAll(filepath.Dir(inside), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(inside, []byte("fake-png"), 0o644); err != nil {
		t.Fatal(err)
	}
	rec, err := RecordUploadedWork(cfg, inside, "", "我的作品", "portrait")
	if err != nil {
		t.Fatalf("输出根内的合法上传图不应被误伤: %v", err)
	}
	if rec["source"] != "upload" {
		t.Fatalf("记录 source 应为 upload，实得 %v", rec["source"])
	}
}

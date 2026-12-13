package services

// 自研统一分层模型硬阻断回归测试。
//
// 依据：用户 2026-12-13 定夺 —— 自动分层（method != "kmeans"）缺权重 / 未登记 /
// 推理失败时必须直接报错，不再静默回退内置 SemanticSegmenter；kmeans 属于
// 另一用户可选功能，行为保持不变。本文件钉死：
//  1. bridgeSegmentScript 常量脚本里硬阻断分支存在且内置语义回退已删除；
//  2. extractCustomModelBlocked 能从 CombinedOutput 合并的错误文本中提取标记文案；
//  3. （本机 Python 可用时）SegmentImage 走真实桥接，未登记模型必须报错且不留图层。

import (
	"bytes"
	"context"
	"errors"
	"image"
	"image/color"
	"image/png"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"live2d-api/config"
)

// TestBridgeSegmentScript_HardBlockBranches 用字符串断言锁定脚本策略。
// 这是不依赖本机 Python 环境的最小可归因回归：任何恢复回退分支
// （重新 import SemanticSegmenter）或删除阻断文案的改动都会在这里失败。
func TestBridgeSegmentScript_HardBlockBranches(t *testing.T) {
	s := bridgeSegmentScript
	required := []string{
		customModelBlockPrefix, // 标记必须与 Go 提取常量一致
		"自研统一分层模型未登记",
		"自研统一分层模型推理失败",
		"未产出任何部件掩码",
		"LIVE2D_CUSTOM_MODELS",              // 修复指引：环境变量
		"model.json",                        // 修复指引：登记文件
		"KMeansLayerer",                     // kmeans 显式路径保持旧行为
		"[warn] custom depth model failed:", // depth 仍是可选增强，失败仅告警
	}
	for _, frag := range required {
		if !strings.Contains(s, frag) {
			t.Errorf("bridgeSegmentScript 缺少关键片段 %q（硬阻断策略被改动？）", frag)
		}
	}
	// 内置语义分层回退必须彻底消失：脚本里不允许再出现 SemanticSegmenter。
	if strings.Contains(s, "SemanticSegmenter") {
		t.Errorf("bridgeSegmentScript 仍包含内置 SemanticSegmenter 回退分支，违反硬阻断策略")
	}
	// 旧的「custom segmentation model failed 后继续走内置」告警必须消失。
	if strings.Contains(s, "[warn] custom segmentation model failed:") {
		t.Errorf("bridgeSegmentScript 仍保留 custom segmentation 静默告警回退")
	}
	// 成功路径的 custom_models 标记语义保持不变。
	if !strings.Contains(s, `custom_used.append(custom_seg.name + ":segmentation")`) {
		t.Errorf("bridgeSegmentScript 丢失 custom_models 的 name:segmentation 标记")
	}
}

// TestExtractCustomModelBlocked 验证桥接层从 executePythonScript 合并输出
// （"脚本执行失败: ... \n输出: <python stdout+stderr>"）里提取标记行文案。
func TestExtractCustomModelBlocked(t *testing.T) {
	raw := errors.New("脚本执行失败: exit status 3\n输出: LIVE2D_CUSTOM_BLOCK:: 自研统一分层模型未登记：已查找目录: C:\\models\\custom。\n" +
		"Traceback (most recent call last): ...（后续日志行不应进入文案）")
	err := extractCustomModelBlocked(raw)
	if err == nil {
		t.Fatal("标记行应被识别为硬阻断错误")
	}
	if !errors.Is(err, ErrCustomModelBlocked) {
		t.Errorf("错误必须可被 errors.Is(ErrCustomModelBlocked) 判别，实得 %v", err)
	}
	msg := err.Error()
	if !strings.Contains(msg, "未登记") || !strings.Contains(msg, "C:\\models\\custom") {
		t.Errorf("文案应保留标记到行尾的可读内容，实得 %q", msg)
	}
	if strings.Contains(msg, customModelBlockPrefix) || strings.Contains(msg, "Traceback") {
		t.Errorf("文案不应混入标记本身或后续日志行，实得 %q", msg)
	}

	// 非阻断错误（普通 Python 崩溃 / 超时）不得被误判为硬阻断。
	if got := extractCustomModelBlocked(errors.New("脚本执行失败: exit status 1\n输出: ZeroDivisionError")); got != nil {
		t.Errorf("无标记错误不应转为阻断类型，实得 %v", got)
	}
	if got := extractCustomModelBlocked(nil); got != nil {
		t.Errorf("nil 错误应返回 nil，实得 %v", got)
	}
	// 标记后无文案时给出兜底句。
	fallback := extractCustomModelBlocked(errors.New("输出: " + customModelBlockPrefix + "\n"))
	if fallback == nil || !strings.Contains(fallback.Error(), "自研统一分层模型不可用") {
		t.Errorf("空文案应有兜底提示，实得 %v", fallback)
	}
}

// TestSegmentImage_BlocksWhenCustomModelMissing 端到端跑真实桥接：
// 用只含 core/custom_model 桩（find_task 恒返回 None）的 ScriptsDir 构造
// 「自研模型未登记」环境，断言 SegmentImage 返回硬阻断错误、不产出图层目录。
// 本机 Python 或 PIL 不可行时 Skip —— 上面的字符串断言仍锁定策略不回退。
func TestSegmentImage_BlocksWhenCustomModelMissing(t *testing.T) {
	cfg := config.DefaultConfig()
	py := cfg.Python.PythonPath
	if _, err := exec.LookPath(py); err != nil {
		t.Skipf("本机 Python (%s) 不可用，跳过桥接 e2e: %v", py, err)
	}
	probeCtx, probeCancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer probeCancel()
	probe := exec.CommandContext(probeCtx, py, "-c", "import PIL")
	if out, err := probe.CombinedOutput(); err != nil {
		t.Skipf("本机 Python 缺少 PIL，无法运行桥接 e2e: %v / %s", err, out)
	}

	base := t.TempDir()
	stubDir := t.TempDir()
	coreDir := filepath.Join(stubDir, "core")
	if err := os.MkdirAll(coreDir, 0o755); err != nil {
		t.Fatalf("建桩目录失败: %v", err)
	}
	if err := os.WriteFile(filepath.Join(coreDir, "__init__.py"), []byte(""), 0o644); err != nil {
		t.Fatalf("写桩文件失败: %v", err)
	}
	stub := `def resolve_roots():
    return []

def find_task(roots, task):
    return None

def run(model, img):
    raise RuntimeError("stub custom_model should not be called")
`
	if err := os.WriteFile(filepath.Join(coreDir, "custom_model.py"), []byte(stub), 0o644); err != nil {
		t.Fatalf("写 custom_model 桩失败: %v", err)
	}

	cfg.Output.BaseDir = base
	cfg.Python.ScriptsDir = stubDir
	pb := NewPythonBridge(cfg)

	// 源图必须落在输出根内（validateWithinBase），并用 image/png 编码真实 PNG。
	srcPath := filepath.Join(base, "uploads", "src.png")
	if err := os.MkdirAll(filepath.Dir(srcPath), 0o755); err != nil {
		t.Fatalf("建 uploads 目录失败: %v", err)
	}
	im := image.NewRGBA(image.Rect(0, 0, 2, 2))
	for y := 0; y < 2; y++ {
		for x := 0; x < 2; x++ {
			im.Set(x, y, color.RGBA{R: uint8(x * 120), G: uint8(y * 120), B: 200, A: 255})
		}
	}
	var buf bytes.Buffer
	if err := png.Encode(&buf, im); err != nil {
		t.Fatalf("PNG 编码失败: %v", err)
	}
	if err := os.WriteFile(srcPath, buf.Bytes(), 0o644); err != nil {
		t.Fatalf("写 PNG 失败: %v", err)
	}

	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	res, err := pb.SegmentImage(ctx, srcPath, "semantic")
	if err == nil {
		t.Fatalf("自研模型未登记时必须硬阻断，实得成功结果: %v", res)
	}
	if res != nil {
		t.Errorf("硬阻断时不得返回图层结果，实得 %v", res)
	}
	if !errors.Is(err, ErrCustomModelBlocked) {
		t.Fatalf("错误必须是硬阻断类型（证明不是泛泛的脚本崩溃），实得: %v", err)
	}
	if !strings.Contains(err.Error(), "未登记") {
		t.Errorf("错误文案应含「未登记」，实得: %v", err)
	}
	if !strings.Contains(err.Error(), "LIVE2D_CUSTOM_MODELS") {
		t.Errorf("错误文案应含修复指引，实得: %v", err)
	}

	// 硬阻断不得留下 layers_ 产物目录（回退成功才会留下图层壳）。
	entries, derr := os.ReadDir(base)
	if derr != nil {
		t.Fatalf("读输出根失败: %v", derr)
	}
	for _, e := range entries {
		if e.IsDir() && strings.HasPrefix(e.Name(), "layers_") {
			t.Errorf("硬阻断后不应残留分层输出目录，实得 %s", e.Name())
		}
	}
}

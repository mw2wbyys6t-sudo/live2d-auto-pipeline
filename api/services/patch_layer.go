package services

import (
	"bytes"
	"context"
	"encoding/base64"
	"errors"
	"fmt"
	"image/png"
	"strings"
	"time"
)

// Only accept user-provided pixels and a selection. No filesystem paths are
// supplied by this endpoint.
type PatchRequest struct {
	Layer          string `json:"layer"`
	Mask           string `json:"mask"`
	Part           string `json:"part"`
	Method         string `json:"method"`
	Context        string `json:"context,omitempty"`
	Prompt         string `json:"prompt,omitempty"`
	Seed           *int   `json:"seed,omitempty"`
	CandidateCount *int   `json:"candidate_count,omitempty"`
	Compact        bool   `json:"compact,omitempty"`
}

func patchSize(s string) (int, int, error) {
	const prefix = "data:image/png;base64,"
	if !strings.HasPrefix(s, prefix) {
		return 0, 0, errors.New("需要 PNG 图层和选区")
	}
	data, err := base64.StdEncoding.DecodeString(strings.TrimPrefix(s, prefix))
	if err != nil {
		return 0, 0, errors.New("PNG 编码无效")
	}
	cfg, err := png.DecodeConfig(bytes.NewReader(data))
	if err != nil || cfg.Width > 8192 || cfg.Height > 8192 || int64(cfg.Width)*int64(cfg.Height) > 16777216 {
		return 0, 0, errors.New("PNG 尺寸无效或超过 1600 万像素")
	}
	return cfg.Width, cfg.Height, nil
}

func (pb *PythonBridge) PatchLayer(ctx context.Context, req PatchRequest) (interface{}, error) {
	w, h, err := patchSize(req.Layer)
	if err != nil {
		return nil, err
	}
	x, y, err := patchSize(req.Mask)
	if err != nil {
		return nil, err
	}
	if x != w || y != h {
		return nil, errors.New("图层与选区尺寸不一致")
	}
	if req.Method != "auto" && req.Method != "lama" && req.Method != "classical" && req.Method != "sd15" {
		return nil, errors.New("请选择自动、LaMa、SD 1.5 或传统补画")
	}
	if req.Context != "" {
		x, y, err := patchSize(req.Context)
		if err != nil || x != w || y != h {
			return nil, errors.New("原始立绘上下文必须是相同画布尺寸的 PNG")
		}
	}
	seed := 19
	if req.Seed != nil {
		seed = *req.Seed
	}
	if seed < 0 || int64(seed) > 2147483647 || len([]rune(req.Prompt)) > 600 {
		return nil, errors.New("随机种子须为 0..2147483647，描述最多 600 字符")
	}
	count := 1
	if req.CandidateCount != nil {
		count = *req.CandidateCount
	}
	if count < 1 || count > 3 || (count > 1 && req.Method != "sd15") {
		return nil, errors.New("SD 1.5 支持 1 到 3 张候选，其余模式仅支持 1 张")
	}
	if !pb.promptMu.TryLock() {
		return nil, errors.New("本机图像任务正在运行，请完成或取消后重试")
	}
	defer pb.promptMu.Unlock()
	budget := 5 * time.Minute
	if req.Method == "sd15" {
		// Offline CPU rendering includes cold model loading and safety inference.
		budget = 14 * time.Minute
	}
	res, err := pb.runBridgeTask(ctx, patchScript, map[string]interface{}{
		"image": req.Layer, "selection": req.Mask, "part": req.Part, "strategy": req.Method,
		"context": req.Context, "prompt": req.Prompt, "seed": seed,
		"candidate_count": count, "compact": req.Compact,
	}, budget)
	if err != nil {
		return nil, fmt.Errorf("局部补画未完成: %w", err)
	}
	result, ok := res["result"].(map[string]interface{})
	if !ok {
		return nil, errors.New("局部补画结果不完整")
	}
	if problem, ok := result["error"].(string); ok {
		return nil, errors.New(problem)
	}
	return result, nil
}

const patchScript = `
import json,sys
with open(sys.argv[1],encoding="utf8") as f:
    params=json.load(f)
try:
    if params.get("strategy")=="sd15":
        from core.optional_runtime import activate
        activate("diffusion")
    from core.segment_engine.local_patch import repair
    print(json.dumps(repair(**params),ensure_ascii=True))
except Exception as exc:
    print(json.dumps({"error":str(exc)},ensure_ascii=True))
`

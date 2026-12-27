package services

import (
	"context"
	"errors"
	"math"
	"time"
)

type SegmentPoint struct {
	X     float64 `json:"x"`
	Y     float64 `json:"y"`
	Label int     `json:"label"`
}

type PromptedSegmentRequest struct {
	Image  string         `json:"image"`
	Points []SegmentPoint `json:"points"`
	Box    []float64      `json:"box"`
	Crop   []float64      `json:"crop"`
}

func (req PromptedSegmentRequest) validate() error {
	w, h, err := patchSize(req.Image)
	if err != nil {
		return err
	}
	if len(req.Points) > 64 {
		return errors.New("一次最多使用 64 个提示点")
	}
	positive := false
	for _, p := range req.Points {
		if math.IsNaN(p.X) || math.IsNaN(p.Y) || math.IsInf(p.X, 0) || math.IsInf(p.Y, 0) ||
			p.X < 0 || p.Y < 0 || p.X >= float64(w) || p.Y >= float64(h) || (p.Label != 0 && p.Label != 1) {
			return errors.New("提示点坐标或标签无效")
		}
		positive = positive || p.Label == 1
	}
	for _, box := range [][]float64{req.Box, req.Crop} {
		if len(box) == 0 {
			continue
		}
		if len(box) != 4 {
			return errors.New("选框需要四个坐标")
		}
		for _, v := range box {
			if math.IsNaN(v) || math.IsInf(v, 0) {
				return errors.New("选框坐标无效")
			}
		}
		if box[0] < 0 || box[1] < 0 || box[0] >= box[2] || box[1] >= box[3] || box[2] > float64(w) || box[3] > float64(h) {
			return errors.New("选框超出原图或为空")
		}
	}
	if !positive && len(req.Box) == 0 {
		return errors.New("至少添加一个正选点或选框")
	}
	return nil
}

func (pb *PythonBridge) PromptedSegment(ctx context.Context, req PromptedSegmentRequest) (interface{}, error) {
	if err := req.validate(); err != nil {
		return nil, err
	}
	if !pb.promptMu.TryLock() {
		return nil, errors.New("精细选区正在处理另一张图，请稍后重试")
	}
	defer pb.promptMu.Unlock()
	params := map[string]interface{}{"image": req.Image, "points": req.Points}
	if len(req.Box) > 0 {
		params["box"] = req.Box
	}
	if len(req.Crop) > 0 {
		params["crop"] = req.Crop
	}
	result, err := pb.runBridgeTask(ctx, promptedSegmentScript, params, 3*time.Minute)
	if err != nil {
		return nil, err
	}
	data, ok := result["result"].(map[string]interface{})
	if !ok {
		return nil, errors.New("精细选区结果不完整")
	}
	if problem, ok := data["error"].(string); ok {
		return nil, errors.New(problem)
	}
	return data, nil
}

const promptedSegmentScript = `
import json,sys
from core.segment_engine.prompted import segment
with open(sys.argv[1],encoding="utf8") as f:
    params=json.load(f)
try:
    print(json.dumps(segment(**params),ensure_ascii=True,allow_nan=False))
except Exception as exc:
    print(json.dumps({"error":str(exc)},ensure_ascii=True))
`

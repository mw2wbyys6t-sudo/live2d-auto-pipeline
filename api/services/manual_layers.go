package services

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"image/png"
	"math"
	"os"
	"path/filepath"
	"strings"
	"unicode"

	"live2d-api/config"
	"live2d-api/models"
)

type ManualLayer struct {
	Name    string  `json:"name"`
	PNG     string  `json:"png"`
	Visible bool    `json:"visible"`
	Opacity float64 `json:"opacity"`
}
type ManualLayersRequest struct {
	LayersDir    string        `json:"layers_dir"`
	CanvasWidth  int           `json:"canvas_width"`
	CanvasHeight int           `json:"canvas_height"`
	Note         string        `json:"note"`
	Layers       []ManualLayer `json:"layers"`
}
type ManualLayersResult struct {
	LayersDir string       `json:"layers_dir"`
	Index     *LayersIndex `json:"index"`
}

func SaveManualLayers(cfg *config.Config, req ManualLayersRequest) (*ManualLayersResult, error) {
	source, err := ListLayers(cfg, req.LayersDir)
	if err != nil {
		return nil, err
	}
	if req.CanvasWidth != source.CanvasWidth || req.CanvasHeight != source.CanvasHeight || req.CanvasWidth <= 0 || req.CanvasHeight <= 0 || int64(req.CanvasWidth)*int64(req.CanvasHeight) > 16777216 {
		return nil, fmt.Errorf("画布尺寸必须匹配源图层且不超过 16777216 像素")
	}
	if len(req.Layers) == 0 || len(req.Layers) > 128 {
		return nil, fmt.Errorf("图层数量必须为 1..128")
	}
	names := map[string]bool{}
	for _, layer := range req.Layers {
		name := strings.TrimSpace(layer.Name)
		if name == "" || name != layer.Name || len(name) > 120 || name == "." || name == ".." || strings.ContainsAny(name, "<>:\"/\\|?*") || strings.HasSuffix(name, ".") || strings.EqualFold(name, "composite_preview") || names[strings.ToLower(name)] || strings.IndexFunc(name, unicode.IsControl) >= 0 {
			return nil, fmt.Errorf("图层名称无效或重复")
		}
		names[strings.ToLower(name)] = true
		if math.IsNaN(layer.Opacity) || math.IsInf(layer.Opacity, 0) || layer.Opacity < 0 || layer.Opacity > 1 {
			return nil, fmt.Errorf("透明度必须为 0..1")
		}
	}
	dir, err := os.MkdirTemp(cfg.Output.BaseDir, "manual_layers_")
	if err != nil {
		return nil, err
	}
	complete := false
	defer func() {
		if !complete {
			os.RemoveAll(dir)
		}
	}()
	guideLayers := make([]map[string]interface{}, 0, len(req.Layers))
	edits := models.PSDLayerRequest{LayersDir: dir, CanvasWidth: req.CanvasWidth, CanvasHeight: req.CanvasHeight}
	for i, layer := range req.Layers {
		data, decodeErr := base64.StdEncoding.DecodeString(strings.TrimPrefix(layer.PNG, "data:image/png;base64,"))
		if decodeErr != nil {
			return nil, fmt.Errorf("无效 PNG 编码")
		}
		dimensions, decodeErr := png.DecodeConfig(bytes.NewReader(data))
		if decodeErr != nil || dimensions.Width != req.CanvasWidth || dimensions.Height != req.CanvasHeight {
			return nil, fmt.Errorf("图层 PNG 尺寸不匹配")
		}
		img, decodeErr := png.Decode(bytes.NewReader(data))
		if decodeErr != nil {
			return nil, fmt.Errorf("图层 PNG 解码失败")
		}
		path := filepath.Join(dir, layer.Name+".png")
		f, writeErr := os.Create(path)
		if writeErr != nil {
			return nil, writeErr
		}
		writeErr = png.Encode(f, img)
		closeErr := f.Close()
		if writeErr != nil {
			return nil, writeErr
		}
		if closeErr != nil {
			return nil, closeErr
		}
		guideLayers = append(guideLayers, map[string]interface{}{"name": layer.Name, "draw_index": i, "path": path, "size": []int{req.CanvasWidth, req.CanvasHeight}})
		edits.Layers = append(edits.Layers, models.LayerEdit{Name: layer.Name, Visible: layer.Visible, Opacity: layer.Opacity})
	}
	guide, err := json.Marshal(map[string]interface{}{"layers": guideLayers, "source_dir": req.LayersDir, "note": req.Note, "manual": true})
	if err != nil {
		return nil, err
	}
	if err := os.WriteFile(filepath.Join(dir, "layer_guide.json"), guide, 0600); err != nil {
		return nil, err
	}
	index, err := SaveLayerEdits(cfg, edits)
	if err != nil {
		return nil, err
	}
	complete = true
	return &ManualLayersResult{LayersDir: dir, Index: index}, nil
}

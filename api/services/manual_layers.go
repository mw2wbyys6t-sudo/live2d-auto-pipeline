package services

import (
	"bytes"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"image/png"
	"io"
	"math"
	"os"
	"path/filepath"
	"strings"
	"time"
	"unicode"

	"live2d-api/config"
	"live2d-api/models"
)

type ManualLayer struct {
	Name         string  `json:"name"`
	PNG          string  `json:"png"`
	SourceName   string  `json:"source_name,omitempty"`
	SourceSHA256 string  `json:"source_sha256,omitempty"`
	Visible      bool    `json:"visible"`
	Opacity      float64 `json:"opacity"`
}
type ManualLayersRequest struct {
	WorkID       string        `json:"work_id,omitempty"`
	LayersDir    string        `json:"layers_dir"`
	CanvasWidth  int           `json:"canvas_width"`
	CanvasHeight int           `json:"canvas_height"`
	Note         string        `json:"note"`
	Layers       []ManualLayer `json:"layers"`
}
type ManualLayersResult struct {
	LayersDir string       `json:"layers_dir"`
	Index     *LayersIndex `json:"index"`
	WorkID    string       `json:"work_id,omitempty"`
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
	sourceNames := map[string]bool{}
	for _, layer := range source.Layers {
		sourceNames[layer.Name] = true
	}
	edits := models.PSDLayerRequest{LayersDir: dir, CanvasWidth: req.CanvasWidth, CanvasHeight: req.CanvasHeight}
	for i, layer := range req.Layers {
		var data []byte
		var decodeErr error
		if layer.SourceName != "" {
			if layer.PNG != "" || !sourceNames[layer.SourceName] || filepath.Base(layer.SourceName) != layer.SourceName || strings.ContainsAny(layer.SourceName, "/\\") || len(layer.SourceSHA256) != 64 {
				return nil, fmt.Errorf("原图层引用无效，请重新打开编辑器")
			}
			path, pathErr := ownedProductionPath(req.LayersDir, layer.SourceName+".png")
			if pathErr != nil {
				return nil, pathErr
			}
			file, readErr := os.Open(path)
			if readErr != nil {
				return nil, readErr
			}
			data, readErr = io.ReadAll(io.LimitReader(file, (64<<20)+1))
			file.Close()
			if readErr != nil || len(data) > 64<<20 {
				return nil, fmt.Errorf("原图层读取失败或超过 64 MiB")
			}
			hash := sha256.Sum256(data)
			if hex.EncodeToString(hash[:]) != layer.SourceSHA256 {
				return nil, fmt.Errorf("原图层在编辑期间发生变化，已有版本保持不变，请刷新后重试")
			}
		} else {
			if layer.SourceSHA256 != "" {
				return nil, fmt.Errorf("原图层引用缺少名称")
			}
			data, decodeErr = base64.StdEncoding.DecodeString(strings.TrimPrefix(layer.PNG, "data:image/png;base64,"))
		}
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
		if layer.SourceName != "" {
			_, writeErr = f.Write(data)
		} else {
			writeErr = png.Encode(f, img)
		}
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
	// Keep the original semantic contract as provenance. The next production
	// attempt will explicitly mark the saved pixels as manually edited.
	for _, pair := range [][2]string{{"layer_manifest.json", "previous-layer-manifest.json"}, {"previous-layer-manifest.json", "previous-layer-manifest.json"}, {"joints.json", "previous-joints.json"}, {"previous-joints.json", "previous-joints.json"}} {
		target := filepath.Join(dir, pair[1])
		if _, err := os.Stat(target); err == nil {
			continue
		}
		data, readErr := os.ReadFile(filepath.Join(req.LayersDir, pair[0]))
		if os.IsNotExist(readErr) {
			continue
		}
		if readErr != nil {
			return nil, readErr
		}
		if !json.Valid(data) {
			return nil, fmt.Errorf("源图层元数据损坏，原版本已保留")
		}
		if err := os.WriteFile(target, data, 0600); err != nil {
			return nil, err
		}
	}
	index, err := SaveLayerEdits(cfg, edits)
	if err != nil {
		return nil, err
	}
	if req.WorkID != "" {
		if err := commitManualWorkVersion(cfg, req, dir); err != nil {
			return nil, err
		}
	}
	complete = true
	return &ManualLayersResult{LayersDir: dir, Index: index, WorkID: req.WorkID}, nil
}

func commitManualWorkVersion(cfg *config.Config, req ManualLayersRequest, dir string) error {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	history, err := readWorkRecords(generationsHistoryPath(cfg))
	if err != nil {
		return err
	}
	for _, record := range history {
		if record == nil || workIDFor(record) != req.WorkID {
			continue
		}
		if filepath.Clean(stringField(record, "layers_dir")) != filepath.Clean(req.LayersDir) {
			return fmt.Errorf("作品图层版本已变化，请重新打开最新版本后编辑。原文件保持不变")
		}
		version := map[string]interface{}{"layers_dir": req.LayersDir, "saved_at": time.Now().UTC().Format(time.RFC3339Nano)}
		for _, key := range []string{"models", "model3_json", "model3_url", "model_dir", "psd_path", "psd_url", "runtime_ready", "output_dir"} {
			if value, ok := record[key]; ok {
				version[key] = value
			}
		}
		versions, _ := record["layer_versions"].([]interface{})
		record["layer_versions"] = append(versions, version)
		fields := map[string]interface{}{"layers_dir": dir, "models": []interface{}{}, "model3_json": "", "model3_url": "", "model_dir": "", "psd_path": "", "psd_url": "", "output_dir": "", "runtime_ready": false, "qualified": false, "incomplete": true, "incomplete_reason": "手工分层已保存，需重新绑定与验证", "updated_at": time.Now().UTC().Format(time.RFC3339Nano)}
		for key, value := range fields {
			record[key] = value
		}
		if err := writeWorkRecords(generationsHistoryPath(cfg), history); err != nil {
			return err
		}
		syncLatestFields(cfg, req.WorkID, fields)
		return nil
	}
	return fmt.Errorf("作品不存在或已移入回收站，保存未覆盖任何已有版本")
}

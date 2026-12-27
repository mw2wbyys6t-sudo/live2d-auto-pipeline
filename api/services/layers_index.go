package services

import (
	"encoding/json"
	"fmt"
	"image"
	"math"

	"live2d-api/models"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"live2d-api/config"
)

// LayerItem 是前端分层面板直接可渲染的一层：URL 由产物路径推导，
// 顺序以 draw_index 为准（即 PSD 的绘制顺序）。
type LayerItem struct {
	Name       string   `json:"name"`
	SHA256     string   `json:"sha256,omitempty"`
	DrawIndex  int      `json:"draw_index"`
	URL        string   `json:"url"`
	BBox       []int    `json:"bbox,omitempty"`
	Size       []int    `json:"size,omitempty"`
	PixelCount int      `json:"pixel_count,omitempty"`
	Visible    *bool    `json:"visible,omitempty"`
	Opacity    *float64 `json:"opacity,omitempty"`
}

// LayersIndex 是分层目录的可视化索引（layer_guide.json 的 Web 版本）。
type LayersIndex struct {
	LayersDir    string      `json:"layers_dir"`
	PreviewURL   string      `json:"preview_url,omitempty"`
	LayerCount   int         `json:"layer_count"`
	Layers       []LayerItem `json:"layers"`
	CanvasWidth  int         `json:"canvas_width,omitempty"`
	CanvasHeight int         `json:"canvas_height,omitempty"`
}

type layerGuide struct {
	Layers []struct {
		Name       string `json:"name"`
		DrawIndex  int    `json:"draw_index"`
		Path       string `json:"path"`
		BBox       []int  `json:"bbox"`
		Size       []int  `json:"size"`
		PixelCount int    `json:"pixel_count"`
	} `json:"layers"`
}

const layerPreviewName = "composite_preview.png"

// ListLayers 读取分层目录的 layer_guide.json，输出可直接加载的图层列表。
// dir 来自请求参数，必须位于 output 根目录内；越界返回 ErrPathOutsideBase。
func ListLayers(cfg *config.Config, dir string) (*LayersIndex, error) {
	index, err := listRawLayers(cfg, dir)
	if err != nil {
		return nil, err
	}
	data, err := os.ReadFile(filepath.Join(dir, "layer_edits.json"))
	if os.IsNotExist(err) {
		return index, nil
	}
	if err != nil {
		return nil, err
	}
	var req models.PSDLayerRequest
	if err := json.Unmarshal(data, &req); err != nil {
		return nil, err
	}
	if err := validateLayerEdits(index, req); err != nil {
		return nil, err
	}
	applyLayerEdits(index, req)
	return index, nil
}

func listRawLayers(cfg *config.Config, dir string) (*LayersIndex, error) {
	if cfg == nil {
		return nil, fmt.Errorf("服务配置缺失")
	}
	if strings.TrimSpace(dir) == "" {
		return nil, fmt.Errorf("缺少分层目录参数 dir")
	}
	if err := validateWithinBase(dir, cfg.Output.BaseDir, "分层目录"); err != nil {
		return nil, err
	}
	realDir, err := filepath.EvalSymlinks(dir)
	if err != nil {
		// Windows 受控测试目录可能允许 Stat 但拒绝 EvalSymlinks。
		// 先前这会把存在的分层目录误报为 404。保留前面的词法归属检查，
		// 在无法解析重解析点时使用规范绝对路径继续读取普通目录。
		if _, statErr := os.Stat(dir); statErr != nil {
			return nil, fmt.Errorf("分层目录不存在")
		}
		realDir, err = filepath.Abs(filepath.Clean(dir))
		if err != nil {
			return nil, fmt.Errorf("分层目录不存在")
		}
	}
	realBase, err := filepath.EvalSymlinks(cfg.Output.BaseDir)
	if err != nil {
		realBase, err = filepath.Abs(filepath.Clean(cfg.Output.BaseDir))
		if err != nil {
			return nil, err
		}
	}
	if err := validateWithinBase(realDir, realBase, "分层目录"); err != nil {
		return nil, err
	}
	info, err := os.Stat(dir)
	if err != nil || !info.IsDir() {
		return nil, fmt.Errorf("分层目录不存在: %s", filepath.Base(dir))
	}

	index := &LayersIndex{LayersDir: dir, Layers: []LayerItem{}}
	if preview := filepath.Join(dir, layerPreviewName); fileExists(preview) {
		index.PreviewURL = OutputURLFor(cfg, preview)
	}

	if guide, ok := readLayerGuide(dir); ok {
		for _, layer := range guide.Layers {
			layerPath := layer.Path
			if layerPath == "" {
				layerPath = filepath.Join(dir, layer.Name+".png")
			}
			url := OutputURLFor(cfg, layerPath)
			if url == "" && fileExists(filepath.Join(dir, filepath.Base(layerPath))) {
				url = OutputURLFor(cfg, filepath.Join(dir, filepath.Base(layerPath)))
			}
			index.Layers = append(index.Layers, LayerItem{
				Name:       layer.Name,
				DrawIndex:  layer.DrawIndex,
				URL:        url,
				BBox:       layer.BBox,
				Size:       layer.Size,
				PixelCount: layer.PixelCount,
			})
		}
		sort.SliceStable(index.Layers, func(i, j int) bool {
			return index.Layers[i].DrawIndex < index.Layers[j].DrawIndex
		})
	}

	if len(index.Layers) == 0 {
		index.Layers = scanLayerPNGs(cfg, dir)
	}
	index.LayerCount = len(index.Layers)
	if len(index.Layers) > 0 {
		first := filepath.Join(dir, index.Layers[0].Name+".png")
		if path, err := filepath.EvalSymlinks(first); err == nil && validateWithinBase(path, realDir, "图层文件") == nil {
			if file, err := os.Open(path); err == nil {
				cfg, _, decodeErr := image.DecodeConfig(file)
				file.Close()
				if decodeErr == nil {
					index.CanvasWidth, index.CanvasHeight = cfg.Width, cfg.Height
				}
			}
		}
	}
	for i := range index.Layers {
		name := index.Layers[i].Name
		if name != "" && filepath.Base(name) == name && !strings.ContainsAny(name, "/\\") {
			if path, pathErr := ownedProductionPath(realDir, name+".png"); pathErr == nil {
				if hash, hashErr := productionHash(path); hashErr == nil {
					index.Layers[i].SHA256 = hash
				}
			}
		}
		visible, opacity := true, 1.0
		index.Layers[i].Visible, index.Layers[i].Opacity = &visible, &opacity
	}
	return index, nil
}

func validateLayerEdits(index *LayersIndex, req models.PSDLayerRequest) error {
	if req.CanvasWidth <= 0 || req.CanvasHeight <= 0 {
		return fmt.Errorf("画布尺寸必须为正整数")
	}
	if index.CanvasWidth > 0 && index.CanvasHeight > 0 && (req.CanvasWidth != index.CanvasWidth || req.CanvasHeight != index.CanvasHeight) {
		return fmt.Errorf("画布尺寸必须匹配真实 PNG 尺寸 %dx%d", index.CanvasWidth, index.CanvasHeight)
	}
	if len(req.Layers) == 0 || len(req.Layers) != len(index.Layers) {
		return fmt.Errorf("图层名称必须完整匹配")
	}
	names := make(map[string]bool, len(index.Layers))
	for _, layer := range index.Layers {
		names[layer.Name] = true
	}
	if len(names) != len(index.Layers) {
		return fmt.Errorf("原始图层名称不唯一")
	}
	for _, layer := range req.Layers {
		if !names[layer.Name] {
			return fmt.Errorf("图层名称无效或重复")
		}
		delete(names, layer.Name)
		if math.IsNaN(layer.Opacity) || math.IsInf(layer.Opacity, 0) || layer.Opacity < 0 || layer.Opacity > 1 {
			return fmt.Errorf("透明度必须为 0..1 有限数")
		}
	}
	return nil
}

func applyLayerEdits(index *LayersIndex, req models.PSDLayerRequest) {
	byName := make(map[string]LayerItem, len(index.Layers))
	for _, layer := range index.Layers {
		byName[layer.Name] = layer
	}
	index.Layers = make([]LayerItem, 0, len(req.Layers))
	for i, edit := range req.Layers {
		layer := byName[edit.Name]
		visible, opacity := edit.Visible, edit.Opacity
		layer.Visible, layer.Opacity, layer.DrawIndex = &visible, &opacity, i
		index.Layers = append(index.Layers, layer)
	}
	index.CanvasWidth, index.CanvasHeight = req.CanvasWidth, req.CanvasHeight
}

func SaveLayerEdits(cfg *config.Config, req models.PSDLayerRequest) (*LayersIndex, error) {
	index, err := listRawLayers(cfg, req.LayersDir)
	if err != nil {
		return nil, err
	}
	if err := validateLayerEdits(index, req); err != nil {
		return nil, err
	}
	data, err := json.Marshal(struct {
		Layers       []models.LayerEdit `json:"layers"`
		CanvasWidth  int                `json:"canvas_width"`
		CanvasHeight int                `json:"canvas_height"`
	}{req.Layers, req.CanvasWidth, req.CanvasHeight})
	if err != nil {
		return nil, err
	}
	file, err := os.CreateTemp(req.LayersDir, ".layer_edits-*")
	if err != nil {
		return nil, err
	}
	defer os.Remove(file.Name())
	if _, err = file.Write(data); err != nil {
		file.Close()
		return nil, err
	}
	if err = file.Sync(); err != nil {
		file.Close()
		return nil, err
	}
	if err = file.Close(); err != nil {
		return nil, err
	}
	if err = os.Rename(file.Name(), filepath.Join(req.LayersDir, "layer_edits.json")); err != nil {
		return nil, err
	}
	applyLayerEdits(index, req)
	return index, nil
}

func readLayerGuide(dir string) (layerGuide, bool) {
	var guide layerGuide
	data, err := os.ReadFile(filepath.Join(dir, "layer_guide.json"))
	if err != nil {
		return guide, false
	}
	if json.Unmarshal(data, &guide) != nil || len(guide.Layers) == 0 {
		return guide, false
	}
	return guide, true
}

// scanLayerPNGs 是旧产物的回退：没有 layer_guide.json 时按文件名列出 PNG，
// 排除合成预览图。此时没有 draw_index 语义，只能保证「看得到」。
func scanLayerPNGs(cfg *config.Config, dir string) []LayerItem {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil
	}
	items := make([]LayerItem, 0, len(entries))
	for _, entry := range entries {
		if entry.IsDir() {
			continue
		}
		name := entry.Name()
		if !strings.HasSuffix(strings.ToLower(name), ".png") || name == layerPreviewName {
			continue
		}
		items = append(items, LayerItem{
			Name:      strings.TrimSuffix(name, filepath.Ext(name)),
			DrawIndex: len(items),
			URL:       OutputURLFor(cfg, filepath.Join(dir, name)),
		})
	}
	sort.SliceStable(items, func(i, j int) bool { return items[i].Name < items[j].Name })
	for i := range items {
		items[i].DrawIndex = i
	}
	return items
}

func fileExists(path string) bool {
	info, err := os.Stat(path)
	return err == nil && !info.IsDir()
}

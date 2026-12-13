package services

import (
	"context"
	"image"
	"image/color"
	"image/png"
	"live2d-api/models"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestExportEditedPSDRealRoundtrip(t *testing.T) {
	python, err := exec.LookPath("python")
	if err != nil {
		t.Skip("python unavailable")
	}
	if err := exec.Command(python, "-c", "import psd_tools").Run(); err != nil {
		t.Skip("psd_tools unavailable")
	}
	cfg := historyTestConfig(t)
	cfg.Python.PythonPath = python
	cfg.Python.ScriptsDir, err = filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	dir := filepath.Join(cfg.Output.BaseDir, "edited")
	if err := os.MkdirAll(dir, 0755); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"back", "front"} {
		f, err := os.Create(filepath.Join(dir, name+".png"))
		if err != nil {
			t.Fatal(err)
		}
		img := image.NewNRGBA(image.Rect(0, 0, 2, 2))
		img.SetNRGBA(1, 1, color.NRGBA{R: 33, G: 44, B: 55, A: 128})
		if err := png.Encode(f, img); err != nil {
			f.Close()
			t.Fatal(err)
		}
		f.Close()
	}
	req := models.PSDLayerRequest{LayersDir: dir, CanvasWidth: 2, CanvasHeight: 2, Layers: []models.LayerEdit{{Name: "front", Visible: false, Opacity: 0.25}, {Name: "back", Visible: true, Opacity: 1}}}
	pb := NewPythonBridge(cfg)
	result, err := pb.ExportEditedPSD(context.Background(), req)
	if err != nil {
		t.Fatal(err)
	}
	if result.LayerCount != 2 || len(result.Layers) != 2 || result.PlanDir == dir {
		t.Fatalf("invalid result %+v", result)
	}
	code := `import sys
from psd_tools import PSDImage
p=PSDImage.open(sys.argv[1])
assert [l.name for l in p]==['front','back']
assert [l.visible for l in p]==[False,True]
assert [l.opacity for l in p]==[64,255]
assert p[0].topil().getpixel((1,1))==(33,44,55,128)
assert p.composite().getpixel((0,0))[3]==0
`
	if out, err := exec.Command(python, "-c", code, result.PSDPath).CombinedOutput(); err != nil {
		t.Fatalf("%v %s", err, out)
	}
	t.Logf("real PSD artifact %s", result.PSDPath)
}

func TestLayerIndexRealCanvasAndSaveMismatch(t *testing.T) {
	cfg := historyTestConfig(t)
	dir := cfg.Output.BaseDir
	f, err := os.Create(filepath.Join(dir, "layer.png"))
	if err != nil {
		t.Fatal(err)
	}
	if err := png.Encode(f, image.NewNRGBA(image.Rect(0, 0, 17, 23))); err != nil {
		t.Fatal(err)
	}
	f.Close()
	index, err := ListLayers(cfg, dir)
	if err != nil {
		t.Fatal(err)
	}
	if index.CanvasWidth != 17 || index.CanvasHeight != 23 {
		t.Fatalf("wrong real canvas %dx%d", index.CanvasWidth, index.CanvasHeight)
	}
	req := models.PSDLayerRequest{LayersDir: dir, CanvasWidth: 1024, CanvasHeight: 1024, Layers: []models.LayerEdit{{Name: "layer", Visible: true, Opacity: 1}}}
	if _, err := SaveLayerEdits(cfg, req); err == nil {
		t.Fatal("accepted incorrect canvas")
	}
	req.CanvasWidth, req.CanvasHeight = 17, 23
	if _, err := SaveLayerEdits(cfg, req); err != nil {
		t.Fatal(err)
	}
}

func TestLayerEditsSidecarRoundtrip(t *testing.T) {
	cfg := historyTestConfig(t)
	dir := filepath.Join(cfg.Output.BaseDir, "editable")
	if err := os.MkdirAll(dir, 0755); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"back", "front"} {
		if err := os.WriteFile(filepath.Join(dir, name+".png"), []byte("unchanged"), 0644); err != nil {
			t.Fatal(err)
		}
	}
	req := models.PSDLayerRequest{LayersDir: dir, CanvasWidth: 2, CanvasHeight: 2, Layers: []models.LayerEdit{{Name: "front", Visible: false, Opacity: 0.25}, {Name: "back", Visible: true, Opacity: 1}}}
	if _, err := SaveLayerEdits(cfg, req); err != nil {
		t.Fatal(err)
	}
	req.Layers[0].Opacity = 0.4
	if _, err := SaveLayerEdits(cfg, req); err != nil {
		t.Fatal(err)
	}
	index, err := ListLayers(cfg, dir)
	if err != nil {
		t.Fatal(err)
	}
	if index.Layers[0].Name != "front" || index.Layers[0].DrawIndex != 0 || index.Layers[1].DrawIndex != 1 || *index.Layers[0].Visible || *index.Layers[0].Opacity != 0.4 || index.CanvasWidth != 2 {
		t.Fatalf("unexpected index %+v", index)
	}
	for _, name := range []string{"back", "front"} {
		b, _ := os.ReadFile(filepath.Join(dir, name+".png"))
		if string(b) != "unchanged" {
			t.Fatal("source changed")
		}
	}
	for _, bad := range []float64{-1, 2, math.NaN(), math.Inf(1)} {
		req.Layers[0].Opacity = bad
		if _, err := SaveLayerEdits(cfg, req); err == nil {
			t.Fatal("accepted invalid opacity")
		}
	}
	req.Layers[0].Opacity = 1
	req.Layers[0].Name = "back"
	if _, err := SaveLayerEdits(cfg, req); err == nil {
		t.Fatal("accepted duplicate name")
	}
	req.Layers = req.Layers[:1]
	if _, err := SaveLayerEdits(cfg, req); err == nil {
		t.Fatal("accepted incomplete layers")
	}
}

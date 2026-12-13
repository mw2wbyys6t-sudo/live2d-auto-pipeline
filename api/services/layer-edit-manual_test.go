package services

import (
	"bytes"
	"encoding/base64"
	"image"
	"image/color"
	"image/png"
	"live2d-api/config"
	"os"
	"path/filepath"
	"testing"
)

func TestManualLayerVersionRoundTrip(t *testing.T) {
	base := t.TempDir()
	source := filepath.Join(base, "source")
	if err := os.Mkdir(source, 0700); err != nil {
		t.Fatal(err)
	}
	img := image.NewNRGBA(image.Rect(0, 0, 2, 2))
	img.SetNRGBA(0, 0, color.NRGBA{R: 255, A: 255})
	var data bytes.Buffer
	if err := png.Encode(&data, img); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(source, "face.png"), data.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	cfg := &config.Config{}
	cfg.Output.BaseDir = base
	req := ManualLayersRequest{LayersDir: source, CanvasWidth: 2, CanvasHeight: 2, Note: "split and patch", Layers: []ManualLayer{{Name: "renamed", PNG: base64.StdEncoding.EncodeToString(data.Bytes()), Visible: true, Opacity: 0.5}, {Name: "new_part", PNG: base64.StdEncoding.EncodeToString(data.Bytes()), Visible: false, Opacity: 1}}}
	result, err := SaveManualLayers(cfg, req)
	if err != nil {
		t.Fatal(err)
	}
	if result.LayersDir == source || result.Index.LayerCount != 2 {
		t.Fatalf("invalid version %+v", result)
	}
	index, err := ListLayers(cfg, result.LayersDir)
	if err != nil {
		t.Fatal(err)
	}
	if index.Layers[0].Name != "renamed" || *index.Layers[0].Opacity != 0.5 || *index.Layers[1].Visible {
		t.Fatalf("edits lost %+v", index)
	}
	f, err := os.Open(filepath.Join(result.LayersDir, "new_part.png"))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	decoded, err := png.Decode(f)
	if err != nil {
		t.Fatal(err)
	}
	r, _, _, a := decoded.At(0, 0).RGBA()
	if r != 65535 || a != 65535 {
		t.Fatal("pixel changed")
	}
	if _, err := os.Stat(filepath.Join(source, "face.png")); err != nil {
		t.Fatal("source overwritten")
	}
	req.Layers[0].Name = "../escape"
	if _, err := SaveManualLayers(cfg, req); err == nil {
		t.Fatal("unsafe name accepted")
	}
}

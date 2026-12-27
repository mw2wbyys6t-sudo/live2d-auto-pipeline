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

func TestManualLayerUnchangedReferencePreservesBytesAndRejectsStaleSource(t *testing.T) {
	base := t.TempDir()
	source := filepath.Join(base, "source")
	if err := os.Mkdir(source, 0700); err != nil {
		t.Fatal(err)
	}
	var encoded bytes.Buffer
	img := image.NewNRGBA(image.Rect(0, 0, 3, 4))
	img.SetNRGBA(1, 2, color.NRGBA{R: 122, G: 44, B: 71, A: 187})
	if err := png.Encode(&encoded, img); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(source, "face.png")
	if err := os.WriteFile(path, encoded.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	cfg := &config.Config{}
	cfg.Output.BaseDir = base
	index, err := ListLayers(cfg, source)
	if err != nil || len(index.Layers) != 1 || len(index.Layers[0].SHA256) != 64 {
		t.Fatalf("missing source hash %v %+v", err, index)
	}
	req := ManualLayersRequest{LayersDir: source, CanvasWidth: 3, CanvasHeight: 4, Layers: []ManualLayer{{Name: "renamed", SourceName: "face", SourceSHA256: index.Layers[0].SHA256, Visible: true, Opacity: .7}}}
	result, err := SaveManualLayers(cfg, req)
	if err != nil {
		t.Fatal(err)
	}
	saved, err := os.ReadFile(filepath.Join(result.LayersDir, "renamed.png"))
	if err != nil || !bytes.Equal(saved, encoded.Bytes()) {
		t.Fatal("unchanged PNG bytes were reencoded")
	}
	if err = os.WriteFile(path, append(encoded.Bytes(), []byte("changed")...), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = SaveManualLayers(cfg, req); err == nil {
		t.Fatal("changed source accepted")
	}
	if err = os.WriteFile(path, encoded.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	for _, invalid := range []ManualLayer{
		{Name: "safe", SourceName: "../face", SourceSHA256: index.Layers[0].SHA256, Opacity: 1},
		{Name: "safe", SourceName: "unknown", SourceSHA256: index.Layers[0].SHA256, Opacity: 1},
		{Name: "safe", SourceName: "face", SourceSHA256: "wrong", Opacity: 1},
		{Name: "safe", SourceName: "face", SourceSHA256: index.Layers[0].SHA256, PNG: base64.StdEncoding.EncodeToString(encoded.Bytes()), Opacity: 1},
	} {
		req.Layers = []ManualLayer{invalid}
		if _, err = SaveManualLayers(cfg, req); err == nil {
			t.Fatalf("invalid reference accepted %+v", invalid)
		}
	}
}

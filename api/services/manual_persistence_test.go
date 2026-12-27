package services

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"image"
	"image/color"
	"image/png"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"testing"

	"live2d-api/config"
)

func manualPersistenceFixture(t *testing.T) (*config.Config, ManualLayersRequest) {
	t.Helper()
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	dir := filepath.Join(cfg.Output.BaseDir, "source-layers")
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	img := image.NewNRGBA(image.Rect(0, 0, 8, 8))
	img.SetNRGBA(3, 4, color.NRGBA{R: 255, A: 255})
	var buffer bytes.Buffer
	if err := png.Encode(&buffer, img); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "face.png"), buffer.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	request := ManualLayersRequest{WorkID: "w_manual", LayersDir: dir, CanvasWidth: 8, CanvasHeight: 8,
		Layers: []ManualLayer{{Name: "face", PNG: base64.StdEncoding.EncodeToString(buffer.Bytes()), Visible: true, Opacity: .6}}}
	record := map[string]interface{}{"id": request.WorkID, "layers_dir": dir, "model3_json": filepath.Join(cfg.Output.BaseDir, "old.model3.json"), "models": []interface{}{map[string]interface{}{"id": "old-model"}}, "runtime_ready": true, "production_job": "prod_manual"}
	if err := writeWorkRecords(generationsHistoryPath(cfg), []map[string]interface{}{record}); err != nil {
		t.Fatal(err)
	}
	return cfg, request
}

func TestManualSavePersistsAndRetainsPreviousModels(t *testing.T) {
	cfg, request := manualPersistenceFixture(t)
	result, err := SaveManualLayers(cfg, request)
	if err != nil {
		t.Fatal(err)
	}
	history, err := readWorkRecords(generationsHistoryPath(cfg))
	if err != nil {
		t.Fatal(err)
	}
	record := history[0]
	if record["layers_dir"] != result.LayersDir || record["runtime_ready"] != false || record["model3_json"] != "" {
		t.Fatalf("active version was not replaced safely: %+v", record)
	}
	versions := record["layer_versions"].([]interface{})
	version := versions[0].(map[string]interface{})
	if len(versions) != 1 || version["layers_dir"] != request.LayersDir || version["model3_json"] == "" || len(version["models"].([]interface{})) != 1 {
		t.Fatalf("lost historical model references: %+v", versions)
	}
	if _, err := SaveManualLayers(cfg, request); err == nil {
		t.Fatal("stale editor overwrote a newer version")
	}
	if _, err := os.Stat(filepath.Join(request.LayersDir, "face.png")); err != nil {
		t.Fatal("original pixels were removed")
	}
}

func TestConcurrentManualSaveCommitsOneVersion(t *testing.T) {
	cfg, request := manualPersistenceFixture(t)
	var successes atomic.Int32
	var group sync.WaitGroup
	for range 8 {
		group.Add(1)
		go func() {
			defer group.Done()
			if _, err := SaveManualLayers(cfg, request); err == nil {
				successes.Add(1)
			}
		}()
	}
	group.Wait()
	if successes.Load() != 1 {
		t.Fatalf("committed %d stale concurrent versions", successes.Load())
	}
	dirs, err := filepath.Glob(filepath.Join(cfg.Output.BaseDir, "manual_layers_*"))
	if err != nil || len(dirs) != 1 {
		t.Fatalf("failed saves left orphaned directories: %v %v", dirs, err)
	}
}

func TestHistoryRetentionAndCorruptionProtection(t *testing.T) {
	cfg, _ := manualPersistenceFixture(t)
	items := make([]map[string]interface{}, 310)
	for i := range items {
		items[i] = map[string]interface{}{"id": i, "image_path": filepath.Join(cfg.Output.BaseDir, string(rune(0x4e00+i))+".png")}
	}
	if err := writeWorkRecords(generationsHistoryPath(cfg), items); err != nil {
		t.Fatal(err)
	}
	appendGenerationHistory(cfg, map[string]interface{}{"id": "new", "layers_dir": "unique"})
	stored, err := readWorkRecords(generationsHistoryPath(cfg))
	if err != nil || len(stored) != 311 {
		t.Fatalf("older projects were truncated: %d %v", len(stored), err)
	}
	path := generationsHistoryPath(cfg)
	if err := os.WriteFile(path, []byte("damaged original records"), 0600); err != nil {
		t.Fatal(err)
	}
	appendGenerationHistory(cfg, map[string]interface{}{"id": "must-not-overwrite"})
	data, _ := os.ReadFile(path)
	if string(data) != "damaged original records" {
		t.Fatal("corrupt original records were overwritten")
	}
}

func TestProductionManualSnapshotIsImmutableAndScoped(t *testing.T) {
	cfg, request := manualPersistenceFixture(t)
	result, err := SaveManualLayers(cfg, request)
	if err != nil {
		t.Fatal(err)
	}
	root := filepath.Join(cfg.Output.BaseDir, "production", "prod_manual")
	if err := os.MkdirAll(root, 0700); err != nil {
		t.Fatal(err)
	}
	job := &ProductionJob{ID: "prod_manual", SchemaVersion: 1, Status: "review_required", Checkpoints: map[string]*ProductionStageResult{"analysis": {Data: map[string]interface{}{"width": 8, "height": 8}}, "rig": {Data: map[string]interface{}{"old": true}}}}
	q := &ProductionQueue{cfg: cfg, dir: filepath.Dir(root), jobs: map[string]*ProductionJob{job.ID: job}, active: map[string]context.CancelFunc{}, wake: make(chan struct{}, 1)}
	if _, err := q.AdoptManualLayers(job.ID, request.WorkID, request.LayersDir); err == nil {
		t.Fatal("stale snapshot source accepted")
	}
	adopted, err := q.AdoptManualLayers(job.ID, request.WorkID, result.LayersDir)
	if err != nil {
		t.Fatal(err)
	}
	if adopted.Status != "queued" || adopted.ManualInput == "" || adopted.Checkpoints["analysis"] == nil || adopted.Checkpoints["rig"] != nil || adopted.ManualWorkID != request.WorkID {
		t.Fatalf("bad adoption: %+v", adopted)
	}
	if err := q.verifyCheckpoint(job, &ProductionStageResult{Artifacts: job.ManualArtifacts}); err != nil {
		t.Fatal(err)
	}
	snapshot := filepath.Join(root, adopted.ManualInput, "face.png")
	before, err := productionHash(snapshot)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(result.LayersDir, "face.png"), []byte("later edit"), 0600); err != nil {
		t.Fatal(err)
	}
	after, _ := productionHash(snapshot)
	if before != after {
		t.Fatal("user edits mutated the submitted snapshot")
	}
	data, _ := os.ReadFile(filepath.Join(root, "job.json"))
	var persisted ProductionJob
	if json.Unmarshal(data, &persisted) != nil || persisted.ManualInput != adopted.ManualInput {
		t.Fatal("manual source not durable")
	}
	job.Status = "paused"
	if _, err := q.AdoptManualLayers(job.ID, "other-work", result.LayersDir); err == nil {
		t.Fatal("unrelated work accepted")
	}
	if _, err := q.Control(job.ID, "rebuild", 2); err != nil {
		t.Fatal(err)
	}
	if job.ManualInput == "" {
		t.Fatal("rig rebuild discarded adopted edits")
	}
	if _, err := q.Control(job.ID, "rebuild", 1); err != nil {
		t.Fatal(err)
	}
	if job.ManualInput != "" || job.ManualWorkID != "" || len(job.ManualArtifacts) != 0 {
		t.Fatal("automatic segmentation rebuild retained manual input")
	}
	if _, err := os.Stat(snapshot); err != nil {
		t.Fatal("automatic rebuild removed the recoverable manual snapshot")
	}
}

package services

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestProductionCodeChangeRebuildsAffectedStagesAndPreservesOutputs(t *testing.T) {
	cfg, source := productionFixture(t)
	cfg.Python.ScriptsDir = t.TempDir()
	rig := filepath.Join(cfg.Python.ScriptsDir, "live2d_builder", "compiler.py")
	if err := os.MkdirAll(filepath.Dir(rig), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(rig, []byte("VERSION = 1\n"), 0600); err != nil {
		t.Fatal(err)
	}
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, err := q.Enqueue(source, ProductionOptions{})
	if err != nil {
		t.Fatal(err)
	}
	job = waitProduction(t, q, job.ID, "review_required")
	for _, checkpoint := range job.Checkpoints {
		if len(checkpoint.InputFingerprint) != 64 {
			t.Fatal("missing provenance")
		}
	}
	old := job.Checkpoints["rig"].Artifacts[0]
	oldPath, err := q.Artifact(job.ID, old.Path)
	if err != nil {
		t.Fatal(err)
	}
	// Equal byte length and restored timestamps still invalidate source code.
	info, _ := os.Stat(rig)
	if err = os.WriteFile(rig, []byte("VERSION = 2\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err = os.Chtimes(rig, info.ModTime(), info.ModTime()); err != nil {
		t.Fatal(err)
	}
	if _, err = q.Control(job.ID, "rebuild", 4); err != nil {
		t.Fatal(err)
	}
	done := waitProduction(t, q, job.ID, "review_required")
	if len(done.Attempts) != 8 {
		t.Fatalf("expected rig and downstream only, got %d attempts", len(done.Attempts))
	}
	if done.Checkpoints["layers"].InputFingerprint != job.Checkpoints["layers"].InputFingerprint {
		t.Fatal("unchanged layers invalidated")
	}
	if done.Checkpoints["rig"].InputFingerprint == job.Checkpoints["rig"].InputFingerprint {
		t.Fatal("stale rig reused")
	}
	if _, err = os.Stat(oldPath); err != nil {
		t.Fatal("previous output removed")
	}
}

func TestProductionModelChangeInvalidatesLayersAndDownstream(t *testing.T) {
	cfg, source := productionFixture(t)
	cfg.Python.ModelsDir = t.TempDir()
	model := filepath.Join(cfg.Python.ModelsDir, "schp.onnx")
	if err := os.WriteFile(model, []byte("model-v1"), 0600); err != nil {
		t.Fatal(err)
	}
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, _ := q.Enqueue(source, ProductionOptions{})
	job = waitProduction(t, q, job.ID, "review_required")
	if err = os.WriteFile(model, []byte("model-v2-new"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = q.Control(job.ID, "rebuild", 4); err != nil {
		t.Fatal(err)
	}
	done := waitProduction(t, q, job.ID, "review_required")
	if len(done.Attempts) != 9 {
		t.Fatalf("expected layers and downstream, got %d attempts", len(done.Attempts))
	}
	if done.Checkpoints["analysis"].InputFingerprint != job.Checkpoints["analysis"].InputFingerprint {
		t.Fatal("input analysis was invalidated")
	}
}

func TestProductionLegacyCheckpointIsNotSilentlyReused(t *testing.T) {
	cfg, source := productionFixture(t)
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, _ := q.Enqueue(source, ProductionOptions{})
	job = waitProduction(t, q, job.ID, "review_required")
	q.mu.Lock()
	q.jobs[job.ID].Checkpoints["analysis"].InputFingerprint = ""
	q.mu.Unlock()
	if _, err = q.Control(job.ID, "rebuild", 4); err != nil {
		t.Fatal(err)
	}
	done := waitProduction(t, q, job.ID, "review_required")
	if len(done.Attempts) != 10 {
		t.Fatalf("unversioned checkpoint reused: %d", len(done.Attempts))
	}
}

func TestProductionFingerprintPreservesPriorityAndBudgetIndependence(t *testing.T) {
	cfg, _ := productionFixture(t)
	q := &ProductionQueue{cfg: cfg}
	job := &ProductionJob{SourceSHA256: "source", Options: ProductionOptions{Tier: "standard"}, Checkpoints: map[string]*ProductionStageResult{}}
	before, err := q.stageFingerprint(job, "analysis")
	if err != nil {
		t.Fatal(err)
	}
	job.Options.Priority = 99
	job.Options.ComputeBudget = 100
	job.UpdatedAt = time.Now()
	after, err := q.stageFingerprint(job, "analysis")
	if err != nil || before != after {
		t.Fatal("scheduling options invalidated content")
	}
	job.Options.Tier = "professional"
	after, err = q.stageFingerprint(job, "analysis")
	if err != nil || before == after {
		t.Fatal("quality tier omitted")
	}
}

func TestProductionFingerprintIncludesDefaultAndEnvironmentModelRoots(t *testing.T) {
	cfg, _ := productionFixture(t)
	cfg.Python.ScriptsDir = t.TempDir()
	models := filepath.Join(cfg.Python.ScriptsDir, "models")
	if err := os.MkdirAll(models, 0700); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(models, "schp.onnx")
	if err := os.WriteFile(path, []byte("default-v1"), 0600); err != nil {
		t.Fatal(err)
	}
	q := &ProductionQueue{cfg: cfg}
	job := &ProductionJob{Options: ProductionOptions{Tier: "standard"}, Checkpoints: map[string]*ProductionStageResult{}}
	before, err := q.stageFingerprint(job, "layers")
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(path, []byte("default-v2-longer"), 0600); err != nil {
		t.Fatal(err)
	}
	after, err := q.stageFingerprint(job, "layers")
	if err != nil || before == after {
		t.Fatal("development model was omitted")
	}
	extra := t.TempDir()
	t.Setenv("LIVE2D_CUSTOM_MODELS", extra)
	before, err = q.stageFingerprint(job, "layers")
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(extra, "custom.onnx"), []byte("registered"), 0600); err != nil {
		t.Fatal(err)
	}
	after, err = q.stageFingerprint(job, "layers")
	if err != nil || before == after {
		t.Fatal("registered custom model was omitted")
	}
}

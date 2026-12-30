package services

import (
	"context"
	"os"
	"path/filepath"
	"sync"
	"testing"
	"time"
)

func TestProductionManualCanvasIsPartOfProfessionalAnalysis(t *testing.T) {
	cfg, _ := productionFixture(t)
	cfg.Python.ScriptsDir = t.TempDir()
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	for _, tier := range []string{"standard", "fast", "professional"} {
		job := &ProductionJob{Options: ProductionOptions{Tier: tier}}
		fingerprint := func() string {
			t.Helper()
			value, err := q.stageFingerprint(context.Background(), job, "analysis")
			if err != nil {
				t.Fatal(err)
			}
			return value
		}
		before := fingerprint()
		job.ManualInput = "saved"
		job.ManualArtifacts = []ProductionArtifact{{Path: "saved/face.png", SHA256: "one"}}
		manual := fingerprint()
		job.ManualArtifacts[0].SHA256 = "two"
		if (before != manual) != (tier == "professional") ||
			(manual != fingerprint()) != (tier == "professional") ||
			!job.usesManualInput("layers") || job.usesManualInput("rig") {
			t.Fatalf("unexpected manual snapshot dependency for %s", tier)
		}
	}
}

func TestProfessionalFingerprintTracksSingleImageDependencies(t *testing.T) {
	cfg, _ := productionFixture(t)
	cfg.Python.ScriptsDir = t.TempDir()
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	fingerprint := func(tier, manual string) string {
		t.Helper()
		job := &ProductionJob{Options: ProductionOptions{Tier: tier}, ManualInput: manual}
		value, err := q.stageFingerprint(context.Background(), job, "layers")
		if err != nil {
			t.Fatal(err)
		}
		return value
	}
	standard, manual := fingerprint("standard", ""), fingerprint("professional", "saved")
	for _, name := range []string{"scripts/studio_segment_52.py", "scripts/studio_cloth_lining.py", "core/character/semantic_graph.py", "live2d_builder/layer_naming.py"} {
		path := filepath.Join(cfg.Python.ScriptsDir, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			t.Fatal(err)
		}
		before := fingerprint("professional", "")
		if err := os.WriteFile(path, []byte("VERSION = 1\n"), 0600); err != nil {
			t.Fatal(err)
		}
		if before == fingerprint("professional", "") {
			t.Fatalf("missing professional dependency: %s", name)
		}
		if standard != fingerprint("standard", "") || manual != fingerprint("professional", "saved") {
			t.Fatalf("unrelated layering invalidated for %s", name)
		}
	}
}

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
	before, err := q.stageFingerprint(t.Context(), job, "analysis")
	if err != nil {
		t.Fatal(err)
	}
	job.Options.Priority = 99
	job.Options.ComputeBudget = 100
	job.UpdatedAt = time.Now()
	after, err := q.stageFingerprint(t.Context(), job, "analysis")
	if err != nil || before != after {
		t.Fatal("scheduling options invalidated content")
	}
	job.Options.Tier = "professional"
	after, err = q.stageFingerprint(t.Context(), job, "analysis")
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
	before, err := q.stageFingerprint(t.Context(), job, "layers")
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(path, []byte("default-v2-longer"), 0600); err != nil {
		t.Fatal(err)
	}
	after, err := q.stageFingerprint(t.Context(), job, "layers")
	if err != nil || before == after {
		t.Fatal("development model was omitted")
	}
	extra := t.TempDir()
	t.Setenv("LIVE2D_CUSTOM_MODELS", extra)
	before, err = q.stageFingerprint(t.Context(), job, "layers")
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(extra, "custom.onnx"), []byte("registered"), 0600); err != nil {
		t.Fatal(err)
	}
	after, err = q.stageFingerprint(t.Context(), job, "layers")
	if err != nil || before == after {
		t.Fatal("registered custom model was omitted")
	}
}

func TestProductionFingerprintIncludesEnvironmentAndModelFormatsWithoutScriptsDir(t *testing.T) {
	cfg, _ := productionFixture(t)
	models, custom := t.TempDir(), t.TempDir()
	t.Setenv("LIVE2D_MODELS_DIR", models)
	t.Setenv("LIVE2D_CUSTOM_MODELS", custom)
	q := &ProductionQueue{cfg: cfg}
	job := &ProductionJob{Options: ProductionOptions{Tier: "standard"}}
	for i, name := range []string{"checkpoint-18000.pt", "pose_landmarker.task", "weights.pth", "model.bin", "face.tflite", "model.ckpt", "merges.txt", "LAYER.PT"} {
		dir := []string{models, custom}[i%2]
		path := filepath.Join(dir, name)
		if err := os.WriteFile(path, []byte("model-v1"), 0600); err != nil {
			t.Fatal(err)
		}
		before, err := q.stageFingerprint(t.Context(), job, "layers")
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte("model-v2-longer"), 0600); err != nil {
			t.Fatal(err)
		}
		after, err := q.stageFingerprint(t.Context(), job, "layers")
		if err != nil || before == after {
			t.Fatalf("change in %s was missed: %v", name, err)
		}
	}
}

func TestProductionControlDuringModelScanDiscardsStaleSnapshot(t *testing.T) {
	cfg, source := productionFixture(t)
	cfg.Python.ModelsDir = t.TempDir()
	if err := os.WriteFile(filepath.Join(cfg.Python.ModelsDir, "model.pt"), []byte("weights"), 0600); err != nil {
		t.Fatal(err)
	}
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	// Simulate slow model I/O independently of disk speed. A queue state lock
	// held while waiting for the digest cache would deadlock this sequence.
	q.fingerprintMu.Lock()
	releaseScan := sync.OnceFunc(q.fingerprintMu.Unlock)
	defer releaseScan()
	job, err := q.Enqueue(source, ProductionOptions{})
	if err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(5 * time.Second)
	for {
		checking := false
		if q.mu.TryLock() {
			live := q.jobs[job.ID]
			checking = live.Status == "queued" && live.Checkpoints["analysis"] != nil && q.active[job.ID] != nil
			q.mu.Unlock()
		}
		if checking {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("queue state unavailable while scanning model weights")
		}
		time.Sleep(5 * time.Millisecond)
	}
	if _, err := q.Get(job.ID); err != nil {
		t.Fatal(err)
	}
	if _, err := q.Control(job.ID, "pause", 0); err != nil {
		t.Fatal(err)
	}
	releaseScan()
	for {
		q.mu.Lock()
		active := q.active[job.ID] != nil
		q.mu.Unlock()
		if !active {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("pause did not stop validation")
		}
		time.Sleep(5 * time.Millisecond)
	}
	paused, err := q.Get(job.ID)
	if err != nil || paused.Status != "paused" || len(paused.Attempts) != 1 || len(paused.Checkpoints) != 1 {
		t.Fatalf("stale model scan overwrote pause: %+v, %v", paused, err)
	}
	if _, err := q.Control(job.ID, "resume", 0); err != nil {
		t.Fatal(err)
	}
	done := waitProduction(t, q, job.ID, "review_required")
	if len(done.Attempts) != len(ProductionStages) {
		t.Fatal("valid work was repeated")
	}
}

func TestProductionRejectsModelChangeWhileRunningAndPreservesPriority(t *testing.T) {
	cfg, source := productionFixture(t)
	cfg.Python.ModelsDir = t.TempDir()
	model := filepath.Join(cfg.Python.ModelsDir, "body.pt")
	if err := os.WriteFile(model, []byte("old"), 0600); err != nil {
		t.Fatal(err)
	}
	started, proceed := make(chan struct{}), make(chan struct{})
	runner := func(ctx context.Context, params map[string]interface{}) (*ProductionStageResult, error) {
		if params["stage"] == "layers" {
			close(started)
			select {
			case <-proceed:
			case <-ctx.Done():
				return nil, ctx.Err()
			}
		}
		return fakeProductionRunner(ctx, params)
	}
	q, err := NewProductionQueue(cfg, runner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, err := q.Enqueue(source, ProductionOptions{})
	if err != nil {
		t.Fatal(err)
	}
	select {
	case <-started:
	case <-time.After(5 * time.Second):
		t.Fatal("layer runner did not start")
	}
	if _, err := q.Control(job.ID, "priority", 42); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(model, []byte("replaced weights"), 0600); err != nil {
		t.Fatal(err)
	}
	close(proceed)
	done := waitProduction(t, q, job.ID, "failed")
	if done.Options.Priority != 42 || len(done.Checkpoints) != 1 || done.Attempts[1].Status != "failed" {
		t.Fatalf("stale weights accepted or priority lost: %+v", done)
	}
}

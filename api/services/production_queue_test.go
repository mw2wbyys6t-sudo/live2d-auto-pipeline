package services

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sync"
	"testing"
	"time"

	"live2d-api/config"
)

func productionFixture(t *testing.T) (*config.Config, string) {
	t.Helper()
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	// Fake-stage tests own their model roots. An installed multi-GB cache
	// must not affect their timing, output, or access to user files.
	t.Setenv("LIVE2D_MODELS_DIR", "")
	t.Setenv("LIVE2D_CUSTOM_MODELS", "")
	t.Setenv("HOME", cfg.Output.BaseDir)
	t.Setenv("USERPROFILE", cfg.Output.BaseDir)
	dir := filepath.Join(cfg.Output.BaseDir, "uploads")
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, "立绘.png")
	if err := os.WriteFile(path, []byte("test-original-image"), 0600); err != nil {
		t.Fatal(err)
	}
	return cfg, path
}

func fakeProductionRunner(ctx context.Context, params map[string]interface{}) (*ProductionStageResult, error) {
	root, output, stage := params["job_root"].(string), params["output"].(string), params["stage"].(string)
	select {
	case <-ctx.Done():
		return nil, ctx.Err()
	default:
	}
	path := filepath.Join(root, filepath.FromSlash(output), "result.txt")
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		return nil, err
	}
	if err := os.WriteFile(path, []byte(stage), 0600); err != nil {
		return nil, err
	}
	hash, err := productionHash(path)
	if err != nil {
		return nil, err
	}
	return &ProductionStageResult{Stage: stage, Data: map[string]interface{}{"state": "review_required"}, Artifacts: []ProductionArtifact{{Path: output + "/result.txt", Size: int64(len(stage)), SHA256: hash}}, Metrics: map[string]interface{}{"api_cost": 0}}, nil
}

func waitProduction(t *testing.T, q *ProductionQueue, id string, statuses ...string) *ProductionJob {
	t.Helper()
	deadline := time.Now().Add(8 * time.Second)
	for time.Now().Before(deadline) {
		job, err := q.Get(id)
		if err != nil {
			t.Fatal(err)
		}
		for _, status := range statuses {
			if job.Status == status {
				return job
			}
		}
		time.Sleep(10 * time.Millisecond)
	}
	job, _ := q.Get(id)
	t.Fatalf("timed out waiting for %v, got %+v", statuses, job)
	return nil
}

func TestProductionRealArtifactsAndRestart(t *testing.T) {
	cfg, source := productionFixture(t)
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
	if len(job.Checkpoints) != 5 || len(job.Attempts) != 5 || job.Progress != 100 || job.Qualified {
		t.Fatalf("invalid completed job: %+v", job)
	}
	if job.MeasuredSeconds <= 0 {
		t.Fatal("all attempts need measured wall time")
	}
	artifact := job.Checkpoints["delivery"].Artifacts[0]
	path, err := q.Artifact(job.ID, artifact.Path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = os.Stat(path); err != nil {
		t.Fatal(err)
	}
	if _, err = q.Artifact(job.ID, "job.json"); err == nil {
		t.Fatal("private job state exposed as artifact")
	}
	if _, err = q.Artifact(job.ID, "../input/source"); err == nil {
		t.Fatal("path traversal accepted")
	}
	q.Close()
	q, err = NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	restored, err := q.Get(job.ID)
	if err != nil || len(restored.Checkpoints) != 5 || restored.SourceSHA256 != job.SourceSHA256 {
		t.Fatalf("restart lost work: %v %+v", err, restored)
	}
	content, _ := os.ReadFile(source)
	if string(content) != "test-original-image" {
		t.Fatal("original image changed")
	}
}

func TestProductionPauseCancelsOnlyCurrentStageAndPreservesCosts(t *testing.T) {
	cfg, source := productionFixture(t)
	started := make(chan struct{}, 1)
	var mu sync.Mutex
	calls := 0
	runner := func(ctx context.Context, params map[string]interface{}) (*ProductionStageResult, error) {
		mu.Lock()
		calls++
		n := calls
		mu.Unlock()
		if n == 1 {
			started <- struct{}{}
			<-ctx.Done()
			return nil, ctx.Err()
		}
		return fakeProductionRunner(ctx, params)
	}
	q, err := NewProductionQueue(cfg, runner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, err := q.Enqueue(source, ProductionOptions{ComputeRatePerHour: 10})
	if err != nil {
		t.Fatal(err)
	}
	<-started
	time.Sleep(15 * time.Millisecond)
	if _, err = q.Control(job.ID, "pause", 0); err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		q.mu.Lock()
		_, active := q.active[job.ID]
		q.mu.Unlock()
		if !active {
			break
		}
		time.Sleep(5 * time.Millisecond)
	}
	paused, err := q.Get(job.ID)
	if err != nil {
		t.Fatal(err)
	}
	if paused.Status != "paused" || len(paused.Checkpoints) != 0 || paused.MeasuredSeconds <= 0 || paused.Attempts[0].Status != "cancelled" {
		t.Fatalf("pause state: %+v", paused)
	}
	if _, err = q.Control(job.ID, "resume", 0); err != nil {
		t.Fatal(err)
	}
	done := waitProduction(t, q, job.ID, "review_required")
	if len(done.Attempts) != 6 || done.EstimatedComputeCost <= 0 || done.MeasuredSeconds <= paused.MeasuredSeconds {
		t.Fatal("cancelled attempt costs were lost")
	}
}

func TestProductionCorruptCheckpointInvalidatesDownstreamWithoutDeletingFiles(t *testing.T) {
	cfg, source := productionFixture(t)
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, _ := q.Enqueue(source, ProductionOptions{})
	job = waitProduction(t, q, job.ID, "review_required")
	old := job.Checkpoints["layers"].Artifacts[0]
	path, _ := q.Artifact(job.ID, old.Path)
	if err = os.WriteFile(path, []byte("tampered"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = q.Control(job.ID, "rebuild", 4); err != nil {
		t.Fatal(err)
	}
	done := waitProduction(t, q, job.ID, "review_required")
	if len(done.Attempts) != 9 {
		t.Fatalf("expected only layers and downstream to rerun, got %d attempts", len(done.Attempts))
	}
	if done.Checkpoints["analysis"].Artifacts[0].Path != job.Checkpoints["analysis"].Artifacts[0].Path {
		t.Fatal("valid analysis was recomputed")
	}
	if _, err = os.Stat(path); err != nil {
		t.Fatal("old output deleted")
	}
}

func TestProductionFailedWorkCostsAndBoundedRetry(t *testing.T) {
	cfg, source := productionFixture(t)
	runner := func(context.Context, map[string]interface{}) (*ProductionStageResult, error) {
		time.Sleep(time.Millisecond)
		return nil, errors.New("controlled stage failure")
	}
	q, err := NewProductionQueue(cfg, runner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, _ := q.Enqueue(source, ProductionOptions{MaxRetries: 1, ComputeRatePerHour: 1})
	done := waitProduction(t, q, job.ID, "failed")
	if len(done.Attempts) != 2 || done.MeasuredSeconds <= 0 || done.EstimatedComputeCost <= 0 {
		t.Fatalf("failed costs/retry incorrect: %+v", done)
	}
}

func TestProductionRecoverInterruptedDoesNotInventMeasuredCost(t *testing.T) {
	cfg, _ := productionFixture(t)
	id := "prod_interrupted"
	root := filepath.Join(cfg.Output.BaseDir, "production", id)
	_ = os.MkdirAll(root, 0700)
	job := ProductionJob{SchemaVersion: 1, ID: id, Status: "running", Stage: "layers", Checkpoints: map[string]*ProductionStageResult{}, Attempts: []ProductionAttempt{{Stage: "layers", Status: "running", StartedAt: time.Now().Add(-time.Hour)}}}
	data, _ := json.Marshal(job)
	_ = os.WriteFile(filepath.Join(root, "job.json"), data, 0600)
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	got, _ := q.Get(id)
	if got.Status != "interrupted" || got.UnmeasuredAttempts != 1 || got.MeasuredSeconds != 0 || got.Attempts[0].WallSeconds != nil {
		t.Fatalf("invented interrupted measurements: %+v", got)
	}
}

func TestProductionValidationRejectsUnsafeOptionsAndInput(t *testing.T) {
	cfg, source := productionFixture(t)
	q, err := NewProductionQueue(cfg, fakeProductionRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	for _, options := range []ProductionOptions{{Tier: "imaginary"}, {Priority: 101}, {MaxRetries: 4}, {ComputeBudget: -1}} {
		if _, err = q.Enqueue(source, options); err == nil {
			t.Fatalf("unsafe options accepted %+v", options)
		}
	}
	if _, err = q.Enqueue(filepath.Join(cfg.Output.BaseDir, "secret.png"), ProductionOptions{}); err == nil {
		t.Fatal("external path accepted")
	}
	if _, err = q.Get("../x"); !errors.Is(err, ErrProductionNotFound) {
		t.Fatal("invalid job lookup")
	}
}

package services

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestLatestAndModelScansExcludeTrashAndAllowRestore(t *testing.T) {
	cfg := historyTestConfig(t)
	active := trashTestWork(t, cfg, "active")
	trashed := trashTestWork(t, cfg, "trashed")
	activePath := stringField(active, "model3_json")
	trashPath := stringField(trashed, "model3_json")
	newer := time.Now().Add(time.Hour)
	if err := os.Chtimes(trashPath, newer, newer); err != nil {
		t.Fatal(err)
	}
	if err := TrashWork(cfg, workIDFor(trashed)); err != nil {
		t.Fatal(err)
	}
	for _, staleLatest := range []bool{false, true} {
		if staleLatest {
			writeLatestGeneration(cfg, trashed)
		}
		latest, err := GetLatestGeneration(cfg)
		if err != nil || stringField(latest, "model3_json") != activePath {
			t.Fatalf("latest = %v, err = %v", latest, err)
		}
		if path, err := findNewestModel3(cfg.Output.BaseDir); err != nil || path != activePath {
			t.Fatalf("newest = %q, err = %v", path, err)
		}
		models := ListExportedModels(cfg)
		if len(models) != 1 || stringField(models[0], "model3_json") != activePath {
			t.Fatalf("models = %v", models)
		}
	}
	if _, err := RestoreWork(cfg, workIDFor(trashed)); err != nil {
		t.Fatal(err)
	}
	if models := ListExportedModels(cfg); len(models) != 2 {
		t.Fatalf("restored models = %v", models)
	}
	if path, err := findNewestModel3(cfg.Output.BaseDir); err != nil || path != trashPath {
		t.Fatalf("restored newest = %q, err = %v", path, err)
	}
}

func TestLatestAndModelScansWithOnlyTrash(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "trashed")
	if err := TrashWork(cfg, workIDFor(record)); err != nil {
		t.Fatal(err)
	}
	writeLatestGeneration(cfg, record)
	if latest, err := GetLatestGeneration(cfg); err == nil || latest != nil {
		t.Fatalf("latest = %v, err = %v", latest, err)
	}
	if models := ListExportedModels(cfg); len(models) != 0 {
		t.Fatalf("models = %v", models)
	}
	if _, err := os.Stat(stringField(record, "model3_json")); err != nil {
		t.Fatalf("artifact missing: %v", err)
	}
}

func TestLatestExcludesTrashByIdentityOrLegacyPath(t *testing.T) {
	for _, field := range []string{"id", "image_path", "model3_json"} {
		t.Run(field, func(t *testing.T) {
			cfg := historyTestConfig(t)
			record := trashTestWork(t, cfg, "trashed")
			if err := TrashWork(cfg, workIDFor(record)); err != nil {
				t.Fatal(err)
			}
			writeLatestGeneration(cfg, map[string]interface{}{field: record[field]})
			if latest, err := GetLatestGeneration(cfg); err == nil || latest != nil {
				t.Fatalf("latest = %v, err = %v", latest, err)
			}
		})
	}
}

func TestModelScansExcludeAllTrashOwnershipPaths(t *testing.T) {
	cfg := historyTestConfig(t)
	paths := []string{
		filepath.Join(cfg.Output.BaseDir, "primary", "main.model3.json"),
		filepath.Join(cfg.Output.BaseDir, "extra", "extra.model3.json"),
		filepath.Join(cfg.Output.BaseDir, "model-dir", "nested", "model.model3.json"),
		filepath.Join(cfg.Output.BaseDir, "layers", "export", "layer.model3.json"),
	}
	for _, path := range paths {
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte("{}"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	record := map[string]interface{}{
		"model3_json": paths[0],
		"layers_dir":  filepath.Join(cfg.Output.BaseDir, "layers"),
		"output_dir":  cfg.Output.BaseDir,
		"models": []map[string]interface{}{
			{"model3_json": paths[1]},
			{"model_dir": filepath.Join(cfg.Output.BaseDir, "model-dir")},
		},
	}
	if err := writeTrash(cfg, []map[string]interface{}{nil, record}); err != nil {
		t.Fatal(err)
	}
	if models := ListExportedModels(cfg); len(models) != 0 {
		t.Fatalf("models = %v", models)
	}
	if path, err := findNewestModel3(cfg.Output.BaseDir); err == nil {
		t.Fatalf("newest = %q", path)
	}
	untracked := filepath.Join(cfg.Output.BaseDir, "model-dir-sibling", "visible.model3.json")
	if err := os.MkdirAll(filepath.Dir(untracked), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(untracked, []byte("{}"), 0o644); err != nil {
		t.Fatal(err)
	}
	latest, err := GetLatestGeneration(cfg)
	if err != nil || stringField(latest, "model3_json") != untracked {
		t.Fatalf("latest = %v, err = %v", latest, err)
	}
	if models := ListExportedModels(cfg); len(models) != 1 || stringField(models[0], "model3_json") != untracked {
		t.Fatalf("models = %v", models)
	}
}

func TestModelScansSkipExplicitlyUnreadyMoc3(t *testing.T) {
	cfg := historyTestConfig(t)
	ready := filepath.Join(cfg.Output.BaseDir, "ready", "ready.model3.json")
	failed := filepath.Join(cfg.Output.BaseDir, "failed", "failed.model3.json")
	for _, path := range []string{ready, failed} {
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte("{}"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	meta := func(path string, value bool) {
		t.Helper()
		data := []byte(`{"moc3":{"runtime_ready":` + map[bool]string{true: "true", false: "false"}[value] + `}}`)
		if err := os.WriteFile(filepath.Join(filepath.Dir(path), "build_meta.json"), data, 0o644); err != nil {
			t.Fatal(err)
		}
	}
	meta(ready, true)
	meta(failed, false)
	newer := time.Now().Add(time.Hour)
	if err := os.Chtimes(failed, newer, newer); err != nil {
		t.Fatal(err)
	}
	path, err := findNewestModel3(cfg.Output.BaseDir)
	if err != nil || path != ready {
		t.Fatalf("newest = %q, err = %v", path, err)
	}
}

func TestLatestRecordSkipsExplicitlyUnreadyModel(t *testing.T) {
	cfg := historyTestConfig(t)
	ready := filepath.Join(cfg.Output.BaseDir, "ready", "ready.model3.json")
	failed := filepath.Join(cfg.Output.BaseDir, "failed", "failed.model3.json")
	for _, path := range []string{ready, failed} {
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte("{}"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(filepath.Dir(failed), "build_meta.json"), []byte(`{"moc3":{"runtime_ready":false}}`), 0o644); err != nil {
		t.Fatal(err)
	}
	writeLatestGeneration(cfg, map[string]interface{}{"model3_json": failed, "runtime_ready": false})
	latest, err := GetLatestGeneration(cfg)
	if err != nil || stringField(latest, "model3_json") != ready {
		t.Fatalf("latest = %v, err = %v", latest, err)
	}
}

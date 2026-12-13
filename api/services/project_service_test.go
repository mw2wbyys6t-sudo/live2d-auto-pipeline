package services

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"live2d-api/config"
	"live2d-api/models"
)

func TestProjectCRUDAndRestart(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	s, err := NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	p, err := s.Create(models.CreateProjectRequest{Name: "角色", Profile: "设定"})
	if err != nil {
		t.Fatal(err)
	}
	if p.Stage != models.ProjectStageCreation || p.SchemaVersion != 1 {
		t.Fatalf("bad defaults: %+v", p)
	}
	raw, err := os.ReadFile(filepath.Join(cfg.Output.BaseDir, "projects", p.ProjectID, "project.json"))
	if err != nil || !json.Valid(raw) {
		t.Fatalf("invalid persisted project: %s %v", raw, err)
	}
	s, err = NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	empty := ""
	p, err = s.Update(p.ProjectID, models.UpdateProjectRequest{Profile: &empty, Cover: &empty})
	if err != nil || p.Profile != "" || p.Name != "角色" {
		t.Fatalf("patch failed: %+v %v", p, err)
	}
	list, err := s.List()
	if err != nil || len(list) != 1 {
		t.Fatalf("list: %+v %v", list, err)
	}
	ready := "ready"
	if _, err = s.Update(p.ProjectID, models.UpdateProjectRequest{Status: &ready}); !errors.Is(err, ErrInvalidProject) {
		t.Fatalf("false ready accepted: %v", err)
	}
	if err = s.Delete(p.ProjectID); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Get(p.ProjectID); !errors.Is(err, ErrProjectNotFound) {
		t.Fatalf("deleted project: %v", err)
	}
	for _, id := range []string{"", "..", "../outside", "a/b", `a\b`} {
		if _, err = s.Get(id); !errors.Is(err, ErrInvalidProject) {
			t.Fatalf("accepted %q: %v", id, err)
		}
	}
}

func TestProjectFailedSavePreservesRecord(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	s, err := NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	p, err := s.Create(models.CreateProjectRequest{Name: "before"})
	if err != nil {
		t.Fatal(err)
	}
	before, err := os.ReadFile(filepath.Join(s.dir, p.ProjectID, "project.json"))
	if err != nil {
		t.Fatal(err)
	}
	s.dir = filepath.Join(s.dir, p.ProjectID, "project.json")
	if _, err = s.Create(models.CreateProjectRequest{Name: "cannot save"}); err == nil {
		t.Fatal("save failure hidden")
	}
	after, err := os.ReadFile(s.dir)
	if err != nil || string(before) != string(after) {
		t.Fatalf("existing record changed: %v", err)
	}
}

func TestProjectReadyRequiresBuildEvidence(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	model := filepath.Join(cfg.Output.BaseDir, "test.model3.json")
	if err := os.WriteFile(model, []byte(`{}`), 0600); err != nil {
		t.Fatal(err)
	}
	writeGenerationHistory(cfg, []map[string]interface{}{{"id": "w_ready", "model3_json": model, "runtime_ready": true}})
	s, err := NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.Create(models.CreateProjectRequest{Name: "test", WorkID: "w_ready", Status: "ready"}); !errors.Is(err, ErrInvalidProject) {
		t.Fatalf("missing build evidence accepted: %v", err)
	}
	if err = os.WriteFile(filepath.Join(cfg.Output.BaseDir, "build_meta.json"), []byte(`{"moc3":{"runtime_ready":true},"layer_order":{"issue_count":0}}`), 0600); err != nil {
		t.Fatal(err)
	}
	p, err := s.Create(models.CreateProjectRequest{Name: "test", WorkID: "w_ready", Status: "ready"})
	if err != nil {
		t.Fatal(err)
	}
	if err = os.Remove(model); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Update(p.ProjectID, models.UpdateProjectRequest{}); !errors.Is(err, ErrInvalidProject) {
		t.Fatalf("missing model still ready: %v", err)
	}
}

func TestProjectLegacyLinksAndRestartIdempotency(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	s, err := NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	p, err := s.Create(models.CreateProjectRequest{Name: "legacy"})
	if err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(p)
	if err != nil {
		t.Fatal(err)
	}
	var legacy map[string]interface{}
	if err = json.Unmarshal(raw, &legacy); err != nil {
		t.Fatal(err)
	}
	legacy["links"] = []map[string]interface{}{{"work_id": "w_old", "image_path": "old.png", "layers_dir": "layers", "psd_path": "old.psd", "model3_json": "old.model3.json", "model_dir": "model", "runtime_ready": false}}
	raw, err = json.Marshal(legacy)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(s.dir, p.ProjectID, "project.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
	s, err = NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	got, created, err := s.CreateOrGet(models.CreateProjectRequest{WorkID: "w_old", Name: "must not replace"})
	if err != nil || created || got.ProjectID != p.ProjectID || got.Name != "legacy" {
		t.Fatalf("restart idempotency: %+v %v %v", got, created, err)
	}
	if len(got.Links.Models) != 1 || len(got.Links.WorkIDs) != 1 || len(got.Links.LayersDirs) != 1 || len(got.Links.PSDPaths) != 1 {
		t.Fatalf("legacy migration: %+v", got.Links)
	}
	if _, err = s.Update(got.ProjectID, models.UpdateProjectRequest{}); err != nil {
		t.Fatal(err)
	}
	raw, err = os.ReadFile(filepath.Join(s.dir, p.ProjectID, "project.json"))
	if err != nil {
		t.Fatal(err)
	}
	var migrated map[string]json.RawMessage
	if err = json.Unmarshal(raw, &migrated); err != nil || migrated["links"][0] != '{' {
		t.Fatalf("links not persisted as object: %s %v", raw, err)
	}
}

func TestProjectWorkRegistration(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	image := filepath.Join(cfg.Output.BaseDir, "old.png")
	if err := os.WriteFile(image, []byte("image"), 0600); err != nil {
		t.Fatal(err)
	}
	work, err := RecordUploadedWork(cfg, image, "", "old", "")
	if err != nil {
		t.Fatal(err)
	}
	s, err := NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	id := work["id"].(string)
	p, err := s.Create(models.CreateProjectRequest{Name: "import", WorkID: id})
	if err != nil || len(p.Links.WorkIDs) != 1 || p.OriginalArtwork != image {
		t.Fatalf("import: %+v %v", p, err)
	}
	p, err = s.Update(p.ProjectID, models.UpdateProjectRequest{WorkID: &id})
	if err != nil || len(p.Links.WorkIDs) != 1 {
		t.Fatalf("not idempotent: %+v %v", p, err)
	}
	missing := "w_missing"
	if _, err = s.Update(p.ProjectID, models.UpdateProjectRequest{WorkID: &missing}); !errors.Is(err, ErrProjectWorkNotFound) {
		t.Fatalf("missing work: %v", err)
	}
	if err = os.Remove(image); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Update(p.ProjectID, models.UpdateProjectRequest{WorkID: &id}); !errors.Is(err, ErrProjectWorkNotFound) {
		t.Fatalf("missing artifact: %v", err)
	}
}

// AppendArtifacts 只做去重追加：空路径跳过、去空格，重复目录不叠加，
// 已有的 links 引用不能被导入动作清掉。
func TestAppendArtifactsDedupesAndPreservesLinks(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	s, err := NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	p, err := s.Create(models.CreateProjectRequest{Name: "links"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.AppendArtifacts(p.ProjectID, "output/existing_dir", ""); err != nil {
		t.Fatal(err)
	}
	if _, err = s.AppendArtifacts(p.ProjectID, " output/psd_layers_a ", "output/uploads/a.psd"); err != nil {
		t.Fatal(err)
	}
	if _, err = s.AppendArtifacts(p.ProjectID, "output/psd_layers_a", "output/uploads/a.psd"); err != nil {
		t.Fatal(err)
	}
	if _, err = s.AppendArtifacts(p.ProjectID, "", "  "); err != nil {
		t.Fatal(err)
	}
	p, err = s.Get(p.ProjectID)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Join(p.Links.LayersDirs, ",") != "output/existing_dir,output/psd_layers_a" {
		t.Fatalf("layers_dirs 未去重追加: %+v", p.Links.LayersDirs)
	}
	if strings.Join(p.Links.PSDPaths, ",") != "output/uploads/a.psd" {
		t.Fatalf("psd_paths 未去重追加: %+v", p.Links.PSDPaths)
	}
	if len(p.Links.WorkIDs) != 0 || len(p.Links.Models) != 0 {
		t.Fatalf("追加 links 破坏了既有引用: %+v", p.Links)
	}
	if _, err = s.AppendArtifacts("p_missing", "x", "y"); !errors.Is(err, ErrProjectNotFound) {
		t.Fatalf("missing project: %v", err)
	}
	if _, err = s.AppendArtifacts("../outside", "x", "y"); !errors.Is(err, ErrInvalidProject) {
		t.Fatalf("invalid id: %v", err)
	}
}

package handlers

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
	"live2d-api/config"
	"live2d-api/models"
	"live2d-api/services"
)

func TestProjectExportAssociationFailureReturnsArtifact(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	svc, err := services.NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	p, err := svc.Create(models.CreateProjectRequest{Name: "export"})
	if err != nil {
		t.Fatal(err)
	}
	model := filepath.Join(cfg.Output.BaseDir, "model.model3.json")
	h := &Handler{cfg: cfg, projectSvc: svc, exportModel: func(context.Context, string, string, string) (map[string]interface{}, error) {
		if err := os.WriteFile(model, []byte(`{}`), 0600); err != nil {
			t.Fatal(err)
		}
		return map[string]interface{}{"success": true, "model3_json": model, "moc3": map[string]interface{}{"runtime_ready": true}}, nil
	}}
	r := gin.New()
	r.POST("/export", h.ExportLive2D)
	raw, _ := json.Marshal(map[string]string{"project_id": p.ProjectID, "work_id": "w_missing"})
	w := httptest.NewRecorder()
	r.ServeHTTP(w, httptest.NewRequest("POST", "/export", strings.NewReader(string(raw))))
	if w.Code != 500 || !strings.Contains(w.Body.String(), "project_association_failed") || !strings.Contains(w.Body.String(), "model3_json") {
		t.Fatalf("artifact failure not explicit: %d %s", w.Code, w.Body.String())
	}
}

func TestProjectListContractAndCreateWorkIdempotency(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	image := filepath.Join(cfg.Output.BaseDir, "old.png")
	if err := os.WriteFile(image, []byte("image"), 0600); err != nil {
		t.Fatal(err)
	}
	work, err := services.RecordUploadedWork(cfg, image, "", "old", "")
	if err != nil {
		t.Fatal(err)
	}
	svc, err := services.NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	h := &Handler{projectSvc: svc}
	r := gin.New()
	r.POST("/projects", h.CreateProject)
	r.GET("/projects", h.ListProjects)
	body, _ := json.Marshal(map[string]interface{}{"name": "import", "work_id": work["id"], "status": "blocked"})
	var id string
	for i, status := range []int{201, 200} {
		w := httptest.NewRecorder()
		r.ServeHTTP(w, httptest.NewRequest("POST", "/projects", strings.NewReader(string(body))))
		if w.Code != status {
			t.Fatalf("create %d: %d %s", i, w.Code, w.Body.String())
		}
		var response struct {
			Data struct {
				ProjectID string                     `json:"project_id"`
				Links     map[string]json.RawMessage `json:"links"`
			} `json:"data"`
		}
		if err := json.Unmarshal(w.Body.Bytes(), &response); err != nil {
			t.Fatal(err)
		}
		if i == 0 {
			id = response.Data.ProjectID
		} else if id != response.Data.ProjectID {
			t.Fatal("created duplicate")
		}
		for _, key := range []string{"work_ids", "generation_task_ids", "layers_dirs", "psd_paths", "models", "export_paths"} {
			if raw := response.Data.Links[key]; len(raw) == 0 || raw[0] != '[' {
				t.Fatalf("missing array %s: %s", key, w.Body.String())
			}
		}
	}
	w := httptest.NewRecorder()
	r.ServeHTTP(w, httptest.NewRequest("GET", "/projects", nil))
	var response struct {
		Data struct {
			Projects []models.Project `json:"projects"`
			Count    int              `json:"count"`
		} `json:"data"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &response); err != nil {
		t.Fatal(err)
	}
	if response.Data.Count != 1 || len(response.Data.Projects) != 1 {
		t.Fatalf("list contract: %s", w.Body.String())
	}
}

func TestProjectHTTP(t *testing.T) {
	gin.SetMode(gin.TestMode)
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	svc, err := services.NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	h := &Handler{projectSvc: svc}
	r := gin.New()
	r.POST("/projects", h.CreateProject)
	r.GET("/projects", h.ListProjects)
	r.GET("/projects/:id", h.GetProject)
	r.PATCH("/projects/:id", h.UpdateProject)
	r.DELETE("/projects/:id", h.DeleteProject)
	for _, tc := range []struct {
		method, path, body string
		status             int
	}{
		{"POST", "/projects", `{"name":"test"}`, 201},
		{"GET", "/projects", "", 200},
		{"POST", "/projects", `{"name":""}`, 400},
		{"POST", "/projects", `{"name":"test","links":[]}`, 400},
		{"GET", "/projects/missing", "", 404},
		{"GET", "/projects/bad.id", "", 400},
		{"PATCH", "/projects/missing", `{"name":"changed"}`, 404},
		{"PATCH", "/projects/missing", `{"links":[]}`, 400},
		{"DELETE", "/projects/missing", "", 404},
	} {
		req := httptest.NewRequest(tc.method, tc.path, strings.NewReader(tc.body))
		req.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		r.ServeHTTP(w, req)
		if w.Code != tc.status {
			t.Fatalf("%s %s: %d %s", tc.method, tc.path, w.Code, w.Body.String())
		}
	}
}

package handlers

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"testing"

	"github.com/gin-gonic/gin"
	"live2d-api/config"
	"live2d-api/models"
	"live2d-api/services"
)

func TestExportLive2DUpdatesRequestedWork(t *testing.T) {
	for _, target := range []string{"older_id", "older_layers", "temporary_id", "latest", "unknown", "unspecified"} {
		for _, ready := range []bool{false, true} {
			t.Run(target+"/"+map[bool]string{false: "blocked", true: "ready"}[ready], func(t *testing.T) {
				cfg := &config.Config{Output: config.OutputConfig{BaseDir: t.TempDir()}}
				works := make([]map[string]interface{}, 0, 2)
				for _, name := range []string{"A", "B"} {
					image := filepath.Join(cfg.Output.BaseDir, name+".png")
					if err := os.WriteFile(image, []byte("png"), 0o644); err != nil {
						t.Fatal(err)
					}
					services.RecordLatestGeneration(cfg, &models.GenerateImageResponse{
						Success: true, ImagePath: image, PromptUser: name,
						LayersDir: filepath.Join(cfg.Output.BaseDir, "layers_"+name),
						OutputDir: cfg.Output.BaseDir,
					})
					work, err := services.GetLatestGeneration(cfg)
					if err != nil {
						t.Fatal(err)
					}
					works = append(works, work)
				}
				latestBefore, err := os.ReadFile(filepath.Join(cfg.Output.BaseDir, "latest_generation.json"))
				if err != nil {
					t.Fatal(err)
				}
				req := models.ExportModelRequest{CharacterID: "character", ModelName: "model"}
				wantIndex := 0
				switch target {
				case "older_id":
					req.WorkID, _ = works[0]["id"].(string)
				case "older_layers":
					req.LayersDir, _ = works[0]["layers_dir"].(string)
				case "temporary_id":
					req.WorkID = "temporary"
					req.LayersDir, _ = works[0]["layers_dir"].(string)
				case "latest":
					wantIndex = 1
					req.WorkID, _ = works[1]["id"].(string)
				case "unknown":
					wantIndex = -1
					req.WorkID = "unknown"
				default:
					wantIndex = -1
				}
				model3 := filepath.Join(cfg.Output.BaseDir, "exports", "model.model3.json")
				if err := os.MkdirAll(filepath.Dir(model3), 0o755); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(model3, []byte("{}"), 0o644); err != nil {
					t.Fatal(err)
				}
				h := &Handler{cfg: cfg, exportModel: func(ctx context.Context, characterID, layersDir, outputDir string) (map[string]interface{}, error) {
					return map[string]interface{}{
						"success": true, "model3_json": model3, "output_dir": filepath.Dir(model3),
						"moc3": map[string]interface{}{"moc3_written": ready, "runtime_ready": ready},
					}, nil
				}}
				gin.SetMode(gin.TestMode)
				router := gin.New()
				router.POST("/api/export/live2d", h.ExportLive2D)
				body, err := json.Marshal(req)
				if err != nil {
					t.Fatal(err)
				}
				request := httptest.NewRequest(http.MethodPost, "/api/export/live2d", bytes.NewReader(body))
				request.Header.Set("Content-Type", "application/json")
				recorder := httptest.NewRecorder()
				router.ServeHTTP(recorder, request)
				wantStatus := http.StatusOK
				if !ready {
					wantStatus = http.StatusUnprocessableEntity
					wantIndex = -1
				}
				if recorder.Code != wantStatus {
					t.Fatalf("status=%d body=%s", recorder.Code, recorder.Body.String())
				}
				latestAfter, err := os.ReadFile(filepath.Join(cfg.Output.BaseDir, "latest_generation.json"))
				if err != nil {
					t.Fatal(err)
				}
				if (target != "latest" || !ready) && !bytes.Equal(latestBefore, latestAfter) {
					t.Fatalf("latest B changed after exporting %s: %s", target, latestAfter)
				}
				history := services.ListGenerations(cfg, 10)
				if len(history) != 2 {
					t.Fatalf("history count=%d", len(history))
				}
				for i, before := range works {
					var after map[string]interface{}
					for _, item := range history {
						if item["id"] == before["id"] {
							after = item
						}
					}
					if i != wantIndex {
						if !reflect.DeepEqual(before, after) {
							t.Fatalf("unrelated work changed: before=%v after=%v", before, after)
						}
						continue
					}
					if after["model3_json"] != model3 || after["runtime_ready"] != ready || after["output_dir"] != filepath.Dir(model3) {
						t.Fatalf("export fields missing: %v", after)
					}
					modelList, _ := after["models"].([]map[string]interface{})
					if ready && (len(modelList) != 1 || modelList[0]["model3_json"] != model3) {
						t.Fatalf("model not attached to target work: %v", after)
					}
				}
				if target == "latest" && ready {
					latest, err := services.GetLatestGeneration(cfg)
					if err != nil || latest["model3_json"] != model3 || latest["runtime_ready"] != ready {
						t.Fatalf("latest B export missing: %v, %v", latest, err)
					}
				}
			})
		}
	}
}

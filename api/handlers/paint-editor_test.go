package handlers

import (
	"bytes"
	"encoding/json"
	"image"
	"image/color"
	"image/png"
	"mime/multipart"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"github.com/gin-gonic/gin"
	"live2d-api/config"
	"live2d-api/models"
	"live2d-api/services"
)

func TestPaintEditorSaveReopenPreservesSource(t *testing.T) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = t.TempDir()
	source := filepath.Join(cfg.Output.BaseDir, "source.png")
	original := []byte("original unchanged")
	if err := os.WriteFile(source, original, 0600); err != nil {
		t.Fatal(err)
	}
	svc, err := services.NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	project, err := svc.Create(models.CreateProjectRequest{Name: "paint", OriginalArtwork: source})
	if err != nil {
		t.Fatal(err)
	}
	h := &Handler{cfg: cfg, projectSvc: svc}
	r := gin.New()
	h.RegisterArtworkRoutes(r.Group("/api"))
	var body bytes.Buffer
	form := multipart.NewWriter(&body)
	part, _ := form.CreateFormFile("file", "manual.png")
	img := image.NewNRGBA(image.Rect(0, 0, 24, 16))
	img.SetNRGBA(5, 6, color.NRGBA{R: 220, A: 255})
	if err := png.Encode(part, img); err != nil {
		t.Fatal(err)
	}
	form.WriteField("source", source)
	form.WriteField("note", "手工修补")
	form.Close()
	req := httptest.NewRequest("POST", "/api/projects/"+project.ProjectID+"/artwork", &body)
	req.Header.Set("Content-Type", form.FormDataContentType())
	response := httptest.NewRecorder()
	r.ServeHTTP(response, req)
	if response.Code != 201 {
		t.Fatalf("save: %d %s", response.Code, response.Body.String())
	}
	var result struct {
		Data struct {
			Path string `json:"path"`
		} `json:"data"`
	}
	if err := json.Unmarshal(response.Body.Bytes(), &result); err != nil {
		t.Fatal(err)
	}
	f, err := os.Open(result.Data.Path)
	if err != nil {
		t.Fatal(err)
	}
	decoded, err := png.Decode(f)
	f.Close()
	if err != nil || decoded.Bounds().Dx() != 24 || decoded.Bounds().Dy() != 16 {
		t.Fatalf("PNG readback: %v", err)
	}
	red, _, _, alpha := decoded.At(5, 6).RGBA()
	if red == 0 || alpha != 65535 {
		t.Fatal("paint pixel missing")
	}
	svc, err = services.NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	reopened, err := svc.Get(project.ProjectID)
	if err != nil || len(reopened.Versions) != 1 || reopened.Versions[0]["kind"] != "manual_artwork" || reopened.OriginalArtwork != source {
		t.Fatalf("reopen: %+v %v", reopened, err)
	}
	data, _ := os.ReadFile(source)
	if !bytes.Equal(data, original) {
		t.Fatal("source overwritten")
	}
	bad := httptest.NewRecorder()
	r.ServeHTTP(bad, httptest.NewRequest("POST", "/api/projects/missing/artwork", bytes.NewReader(nil)))
	if bad.Code != 404 {
		t.Fatalf("unknown project: %d", bad.Code)
	}
}

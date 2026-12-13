package handlers

import (
	"bytes"
	"encoding/json"
	"image"
	"image/color"
	"image/png"
	"mime/multipart"
	"net/http"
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

// pngBytes 生成标准库可解码的最小合法 PNG。
func pngBytes(t *testing.T, w, h int) []byte {
	t.Helper()
	img := image.NewNRGBA(image.Rect(0, 0, w, h))
	for x := 0; x < w; x++ {
		for y := 0; y < h; y++ {
			img.Set(x, y, color.NRGBA{R: byte(x + 1), G: byte(y + 2), B: 3, A: 255})
		}
	}
	var b bytes.Buffer
	if err := png.Encode(&b, img); err != nil {
		t.Fatal(err)
	}
	return b.Bytes()
}

// newImportHandler 构造带项目服务的 Handler；PNG 导入不依赖 python 桥。
func newImportHandler(t *testing.T) (*gin.Engine, *config.Config, *services.ProjectService, *models.Project) {
	t.Helper()
	gin.SetMode(gin.TestMode)
	cfg := config.DefaultConfig()
	cfg.Output.BaseDir = t.TempDir()
	svc, err := services.NewProjectService(cfg)
	if err != nil {
		t.Fatal(err)
	}
	p, err := svc.Create(models.CreateProjectRequest{Name: "导入项目"})
	if err != nil {
		t.Fatal(err)
	}
	h := &Handler{cfg: cfg, projectSvc: svc}
	r := gin.New()
	r.POST("/import/pngs", h.ImportPNGs)
	r.POST("/import/psd", h.ImportPSD)
	r.GET("/api/generations", h.ListGenerations)
	return r, cfg, svc, p
}

func postImportPNGs(t *testing.T, r *gin.Engine, projectID string) *httptest.ResponseRecorder {
	t.Helper()
	var body bytes.Buffer
	w := multipart.NewWriter(&body)
	for _, name := range []string{"top.png", "bottom.png"} {
		part, err := w.CreateFormFile("files", name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err = part.Write(pngBytes(t, 4, 3)); err != nil {
			t.Fatal(err)
		}
	}
	if projectID != "" {
		if err := w.WriteField("project_id", projectID); err != nil {
			t.Fatal(err)
		}
	}
	if err := w.Close(); err != nil {
		t.Fatal(err)
	}
	req := httptest.NewRequest(http.MethodPost, "/import/pngs", &body)
	req.Header.Set("Content-Type", w.FormDataContentType())
	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, req)
	return rec
}

func TestImportPNGsProjectIDNilService(t *testing.T) {
	gin.SetMode(gin.TestMode)
	cfg := config.DefaultConfig()
	cfg.Output.BaseDir = t.TempDir()
	r := gin.New()
	r.POST("/import/pngs", (&Handler{cfg: cfg}).ImportPNGs)
	rec := postImportPNGs(t, r, "p_whatever")
	if rec.Code != http.StatusServiceUnavailable {
		t.Fatalf("code=%d body=%s", rec.Code, rec.Body.String())
	}
}

func TestImportPNGsUnknownProjectRejectedBeforeImport(t *testing.T) {
	r, cfg, _, _ := newImportHandler(t)
	rec := postImportPNGs(t, r, "p_missing")
	if rec.Code != http.StatusNotFound || !strings.Contains(rec.Body.String(), "项目不存在") {
		t.Fatalf("code=%d body=%s", rec.Code, rec.Body.String())
	}
	entries, err := os.ReadDir(cfg.Output.BaseDir)
	if err != nil {
		t.Fatal(err)
	}
	for _, entry := range entries {
		if strings.HasPrefix(entry.Name(), "png_import_") {
			t.Fatalf("项目校验失败前不应产生导入目录: %v", entries)
		}
	}
}

func TestImportPNGsWithoutProjectKeepsLegacyShape(t *testing.T) {
	r, _, svc, p := newImportHandler(t)
	rec := postImportPNGs(t, r, "")
	if rec.Code != http.StatusOK {
		t.Fatalf("code=%d body=%s", rec.Code, rec.Body.String())
	}
	var resp models.Response
	if err := json.Unmarshal(rec.Body.Bytes(), &resp); err != nil {
		t.Fatal(err)
	}
	data := resp.Data.(map[string]interface{})
	if _, ok := data["layers_dir"]; !ok {
		t.Fatalf("缺少 layers_dir: %v", data)
	}
	if _, ok := data["project_id"]; ok {
		t.Fatalf("不传 project_id 时响应不应出现项目字段: %v", data)
	}
	got, err := svc.Get(p.ProjectID)
	if err != nil {
		t.Fatal(err)
	}
	if len(got.Links.LayersDirs) != 0 || len(got.Links.PSDPaths) != 0 {
		t.Fatalf("不传 project_id 不应写项目: %+v", got.Links)
	}
}

func TestImportPNGsAppendsLayersDirDeduped(t *testing.T) {
	r, _, svc, p := newImportHandler(t)
	rec := postImportPNGs(t, r, p.ProjectID)
	if rec.Code != http.StatusOK {
		t.Fatalf("code=%d body=%s", rec.Code, rec.Body.String())
	}
	var resp models.Response
	if err := json.Unmarshal(rec.Body.Bytes(), &resp); err != nil {
		t.Fatal(err)
	}
	data := resp.Data.(map[string]interface{})
	if data["project_id"] != p.ProjectID {
		t.Fatalf("project_id 未回填: %v", data)
	}
	if failed, ok := data["project_association_failed"].(bool); ok && failed {
		t.Fatalf("关联失败标记出现在成功响应: %v", data)
	}
	first, _ := data["layers_dir"].(string)
	got, err := svc.Get(p.ProjectID)
	if err != nil {
		t.Fatal(err)
	}
	if len(got.Links.LayersDirs) != 1 || got.Links.LayersDirs[0] != first {
		t.Fatalf("layers_dirs=%+v want [%s]", got.Links.LayersDirs, first)
	}
	if len(got.Links.PSDPaths) != 0 {
		t.Fatalf("PNG 导入不应写 psd_paths: %+v", got.Links.PSDPaths)
	}
	// 同一目录重复追加（模拟重试）不得叠加条目。
	if _, err = svc.AppendArtifacts(p.ProjectID, first, ""); err != nil {
		t.Fatal(err)
	}
	got, err = svc.Get(p.ProjectID)
	if err != nil {
		t.Fatal(err)
	}
	if len(got.Links.LayersDirs) != 1 {
		t.Fatalf("重复目录未去重: %+v", got.Links.LayersDirs)
	}
}

// PSD 成功路径需要 python 桥，这里只验证 project_id 在进入桥之前被校验：
// pythonBridge 为 nil，若早退逻辑失效会直接 panic 而非 404。
func TestImportPSDUnknownProjectRejectedBeforeBridge(t *testing.T) {
	r, _, _, _ := newImportHandler(t)
	var body bytes.Buffer
	w := multipart.NewWriter(&body)
	part, err := w.CreateFormFile("file", "character.psd")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = part.Write([]byte("fake psd payload")); err != nil {
		t.Fatal(err)
	}
	if err = w.WriteField("project_id", "p_missing"); err != nil {
		t.Fatal(err)
	}
	if err = w.Close(); err != nil {
		t.Fatal(err)
	}
	req := httptest.NewRequest(http.MethodPost, "/import/psd", &body)
	req.Header.Set("Content-Type", w.FormDataContentType())
	rec := httptest.NewRecorder()
	r.ServeHTTP(rec, req)
	if rec.Code != http.StatusNotFound {
		t.Fatalf("code=%d body=%s", rec.Code, rec.Body.String())
	}
}

func TestImportPSDWithoutProjectUnchangedBehavior(t *testing.T) {
	// 不传 project_id：行为与旧客户端一致——直达 python 桥。
	// 这里 pythonBridge 为 nil，桥调用会 panic，说明请求通过了参数区、
	// 没有被新增的项目校验拦截。
	r, _, _, _ := newImportHandler(t)
	var body bytes.Buffer
	w := multipart.NewWriter(&body)
	part, err := w.CreateFormFile("file", "character.psd")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = part.Write([]byte("fake psd payload")); err != nil {
		t.Fatal(err)
	}
	if err = w.Close(); err != nil {
		t.Fatal(err)
	}
	req := httptest.NewRequest(http.MethodPost, "/import/psd", &body)
	req.Header.Set("Content-Type", w.FormDataContentType())
	defer func() {
		if recovered := recover(); recovered == nil {
			t.Fatal("expected nil pythonBridge panic: project validation must not block project_id-less imports")
		}
	}()
	_ = httptest.NewRecorder()
	r.ServeHTTP(httptest.NewRecorder(), req)
}

func TestListGenerationsLimitOffset(t *testing.T) {
	gin.SetMode(gin.TestMode)
	h := newHistoryHandler(t)
	// recordHistory 按 charsDir/image.png 落盘；5 条独立作品，新的在前。
	images := make([]string, 0, 5)
	for i := 0; i < 5; i++ {
		charDir := filepath.Join(h.cfg.Output.BaseDir, "gen-page", string(rune('a'+i)))
		recordHistory(t, h, charDir, "分页")
		images = append(images, filepath.Join(charDir, "image.png"))
	}
	r := gin.New()
	r.GET("/api/generations", h.ListGenerations)
	list := func(query string) []map[string]interface{} {
		rec := httptest.NewRecorder()
		r.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/generations"+query, nil))
		if rec.Code != http.StatusOK {
			t.Fatalf("query=%s code=%d body=%s", query, rec.Code, rec.Body.String())
		}
		var resp models.Response
		if err := json.Unmarshal(rec.Body.Bytes(), &resp); err != nil {
			t.Fatal(err)
		}
		data := resp.Data.(map[string]interface{})
		items, _ := data["generations"].([]interface{})
		out := make([]map[string]interface{}, len(items))
		for i, item := range items {
			out[i] = item.(map[string]interface{})
		}
		if count, ok := data["count"].(float64); ok && int(count) != len(out) {
			t.Fatalf("query=%s count=%d len=%d", query, int(count), len(out))
		}
		return out
	}
	// 旧客户端（不传参数）：默认一页 20，能拿到全部 5 条，新的在前。
	base := list("")
	if len(base) != 5 || base[0]["image_path"] != images[4] {
		t.Fatalf("默认行为变化: %+v", base)
	}
	if page := list("?limit=2&offset=2"); len(page) != 2 || page[0]["image_path"] != images[2] || page[1]["image_path"] != images[1] {
		t.Fatalf("limit=2&offset=2: %+v", page)
	}
	if page := list("?limit=2&offset=4"); len(page) != 1 || page[0]["image_path"] != images[0] {
		t.Fatalf("offset=4 尾页: %+v", page)
	}
	if page := list("?offset=99"); len(page) != 0 {
		t.Fatalf("offset 越界应为空: %+v", page)
	}
	// 非法 offset 按 0 处理；超量 limit 不再被 50 卡住（记录不足时全量返回）。
	if page := list("?offset=bad"); len(page) != 5 {
		t.Fatalf("非法 offset: %+v", page)
	}
	if page := list("?limit=100000"); len(page) != 5 {
		t.Fatalf("超量 limit 仍按存活记录返回: %+v", page)
	}
	// 坏产物过滤在分页之前：删掉最新一条后第一页应从次新开始。
	if err := os.Remove(images[4]); err != nil {
		t.Fatal(err)
	}
	if page := list("?limit=1"); len(page) != 1 || page[0]["image_path"] != images[3] {
		t.Fatalf("坏产物应被过滤: %+v", page)
	}
}

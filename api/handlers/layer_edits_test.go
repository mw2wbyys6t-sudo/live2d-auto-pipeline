package handlers

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"github.com/gin-gonic/gin"
	"image"
	_ "image/png"
	"live2d-api/models"
	"live2d-api/services"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestEditedPSDRealFixtureAcceptance(t *testing.T) {
	fixture := os.Getenv("EDITED_PSD_FIXTURE")
	if fixture == "" {
		t.Skip("set EDITED_PSD_FIXTURE for local acceptance")
	}
	fixture, err := filepath.Abs(fixture)
	if err != nil {
		t.Fatal(err)
	}
	root, err := filepath.Abs("../..")
	if err != nil {
		t.Fatal(err)
	}
	acceptance := filepath.Join(root, "output", "edited_psd_acceptance")
	if err := os.MkdirAll(acceptance, 0755); err != nil {
		t.Fatal(err)
	}
	copied, err := os.MkdirTemp(acceptance, "fixture_")
	if err != nil {
		t.Fatal(err)
	}
	hashes := func(dir string) map[string]string {
		result := map[string]string{}
		entries, err := os.ReadDir(dir)
		if err != nil {
			t.Fatal(err)
		}
		for _, entry := range entries {
			if entry.IsDir() {
				continue
			}
			b, err := os.ReadFile(filepath.Join(dir, entry.Name()))
			if err != nil {
				t.Fatal(err)
			}
			result[entry.Name()] = fmt.Sprintf("%x", sha256.Sum256(b))
		}
		return result
	}
	before := hashes(fixture)
	for name := range before {
		b, err := os.ReadFile(filepath.Join(fixture, name))
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(copied, name), b, 0644); err != nil {
			t.Fatal(err)
		}
	}
	h := newHistoryHandler(t)
	h.cfg.Output.BaseDir = acceptance
	h.cfg.Python.ScriptsDir = root
	python, err := exec.LookPath("python")
	if err != nil {
		t.Fatal(err)
	}
	h.cfg.Python.PythonPath = python
	h.pythonBridge = services.NewPythonBridge(h.cfg)
	index, err := services.ListLayers(h.cfg, copied)
	if err != nil {
		t.Fatal(err)
	}
	if len(index.Layers) < 2 {
		t.Fatal("fixture needs at least two layers")
	}
	f, err := os.Open(filepath.Join(copied, index.Layers[0].Name+".png"))
	if err != nil {
		t.Fatal(err)
	}
	size, _, err := image.DecodeConfig(f)
	f.Close()
	if err != nil {
		t.Fatal(err)
	}
	if index.CanvasWidth != size.Width || index.CanvasHeight != size.Height {
		t.Fatalf("index canvas differs from PNG %dx%d", index.CanvasWidth, index.CanvasHeight)
	}
	req := models.PSDLayerRequest{LayersDir: copied, CanvasWidth: index.CanvasWidth, CanvasHeight: index.CanvasHeight}
	for i := len(index.Layers) - 1; i >= 0; i-- {
		req.Layers = append(req.Layers, models.LayerEdit{Name: index.Layers[i].Name, Visible: true, Opacity: 1})
	}
	req.Layers[0].Visible = false
	req.Layers[1].Opacity = 0.4
	gin.SetMode(gin.TestMode)
	r := gin.New()
	r.PUT("/api/layers", h.UpdateLayers)
	r.GET("/api/layers", h.ListLayers)
	r.POST("/api/psd-plan", h.CreatePSDPlan)
	call := func(method, path string, payload interface{}) []byte {
		b, err := json.Marshal(payload)
		if err != nil {
			t.Fatal(err)
		}
		w := httptest.NewRecorder()
		r.ServeHTTP(w, httptest.NewRequest(method, path, bytes.NewReader(b)))
		if w.Code != http.StatusOK {
			t.Fatalf("%s returned %d %s", path, w.Code, w.Body.String())
		}
		return w.Body.Bytes()
	}
	call(http.MethodPut, "/api/layers", req)
	call(http.MethodPut, "/api/layers", req)
	var saved struct {
		Data services.LayersIndex `json:"data"`
	}
	if err := json.Unmarshal(call(http.MethodGet, "/api/layers?dir="+url.QueryEscape(copied), nil), &saved); err != nil {
		t.Fatal(err)
	}
	for i, layer := range saved.Data.Layers {
		edit := req.Layers[i]
		if layer.Name != edit.Name || layer.DrawIndex != i || layer.Visible == nil || *layer.Visible != edit.Visible || layer.Opacity == nil || *layer.Opacity != edit.Opacity {
			t.Fatalf("saved state mismatch %+v", layer)
		}
	}
	var exported struct {
		Data models.PSDLayerResponse `json:"data"`
	}
	if err := json.Unmarshal(call(http.MethodPost, "/api/psd-plan", req), &exported); err != nil {
		t.Fatal(err)
	}
	params := map[string]interface{}{"fixture": fixture, "copy": copied, "request": req, "export": exported.Data, "hashes_before": before, "report_path": filepath.Join(acceptance, "report.json")}
	paramsPath := filepath.Join(copied, "acceptance_params.json")
	b, err := json.Marshal(params)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(paramsPath, b, 0644); err != nil {
		t.Fatal(err)
	}
	code := `import sys,json,hashlib,platform
from pathlib import Path
from PIL import Image
from psd_tools import PSDImage
import psd_tools
p=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
r=p['request']; e=p['export']; psd=PSDImage.open(e['psd_path'])
assert len(psd)==len(r['layers'])==e['layer_count']
assert [l.name for l in psd]==[s['name'] for s in r['layers']]
checks=[]
for l,s in zip(psd,r['layers']):
    assert l.visible==s['visible']
    assert l.opacity==round(s['opacity']*255)
    source=Image.open(Path(p['copy'])/(s['name']+'.png')).convert('RGBA')
    assert l.topil().convert('RGBA').tobytes()==source.tobytes()
    checks.append(dict(name=l.name,visible=l.visible,opacity=l.opacity))
assert psd.size==(r['canvas_width'],r['canvas_height'])
composite=psd.composite()
assert composite.size==psd.size
original_after={n:hashlib.sha256((Path(p['fixture'])/n).read_bytes()).hexdigest() for n in p['hashes_before']}
copied_after={n:hashlib.sha256((Path(p['copy'])/n).read_bytes()).hexdigest() for n in p['hashes_before']}
assert original_after==copied_after==p['hashes_before']
report=dict(status='passed',python_exit_code=0,python=sys.executable,python_version=platform.python_version(),psd_tools=psd_tools.__version__,fixture=p['fixture'],copied_fixture=p['copy'],psd_path=e['psd_path'],psd_sha256=hashlib.sha256(Path(e['psd_path']).read_bytes()).hexdigest(),layer_count=len(psd),png_file_count=len(list(Path(p['fixture']).glob('*.png'))),canvas=list(psd.size),composite_size=list(composite.size),layers=checks,hashes_before=p['hashes_before'],hashes_original_after=original_after,hashes_copy_after=copied_after,source_unchanged=True,rgba_pixels_equal=True,http_statuses=[200,200,200,200],limitations=['name.png in same directory required','manifest metadata not consumed by edited export','Photoshop/Cubism host not verified'])
Path(p['report_path']).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(report=p['report_path'],psd_sha256=report['psd_sha256'],layer_count=len(psd))))
`
	out, err := exec.Command(python, "-c", code, paramsPath).CombinedOutput()
	if err != nil {
		t.Fatalf("readback %v %s", err, out)
	}
	t.Logf("acceptance %s", out)
}

func TestUpdateLayersContract(t *testing.T) {
	h := newHistoryHandler(t)
	dir := filepath.Join(h.cfg.Output.BaseDir, "layers")
	if err := os.MkdirAll(dir, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "back.png"), []byte("source"), 0644); err != nil {
		t.Fatal(err)
	}
	gin.SetMode(gin.TestMode)
	r := gin.New()
	r.PUT("/api/layers", h.UpdateLayers)
	for _, tc := range []struct {
		layer  map[string]interface{}
		status int
	}{
		{map[string]interface{}{"name": "back", "visible": false, "opacity": 0.5}, http.StatusOK},
		{map[string]interface{}{"name": "unknown", "visible": true, "opacity": 1}, http.StatusBadRequest},
		{map[string]interface{}{"name": "back", "visible": true, "opacity": 1, "blend_mode": "multiply"}, http.StatusBadRequest},
	} {
		data, _ := json.Marshal(map[string]interface{}{"layers_dir": dir, "layers": []interface{}{tc.layer}, "canvas_width": 2, "canvas_height": 2})
		w := httptest.NewRecorder()
		r.ServeHTTP(w, httptest.NewRequest(http.MethodPut, "/api/layers", bytes.NewReader(data)))
		if w.Code != tc.status {
			t.Fatalf("status %d body %s", w.Code, w.Body.String())
		}
	}
}

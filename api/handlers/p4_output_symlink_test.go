package handlers

// P4-C（补）：/output 静态服务不得跟随指向输出根之外的符号链接。
//
// 词法 isPathSafe 只挡住 "../"，挡不住 output 目录内植入的软链：若某产物是
// 指向 base 外的 symlink，http.ServeFile 会跟随读出任意文件。ServeOutput 现在
// 对最终路径 EvalSymlinks 后再确认真实目标仍在 base 内。

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"

	"live2d-api/config"
)

func TestServeOutputRejectsSymlinkOutsideBase(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("创建符号链接在 Windows 上需要特权，跳过")
	}
	gin.SetMode(gin.TestMode)

	baseDir := t.TempDir()
	// 密文放在 base 之外。
	outsideDir := t.TempDir()
	secret := filepath.Join(outsideDir, "id_rsa")
	if err := os.WriteFile(secret, []byte("TOPSECRET_LEAKED"), 0600); err != nil {
		t.Fatal(err)
	}
	// base 内放一个指向密文的软链。
	link := filepath.Join(baseDir, "generated.png")
	if err := os.Symlink(secret, link); err != nil {
		t.Fatal(err)
	}

	cfg := &config.Config{Output: config.OutputConfig{BaseDir: baseDir}}
	h := &Handler{cfg: cfg}
	r := gin.New()
	r.GET("/output/*filepath", h.ServeOutput)

	req := httptest.NewRequest(http.MethodGet, "/output/generated.png", nil)
	req.Host = "127.0.0.1"
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)

	if strings.Contains(w.Body.String(), "TOPSECRET_LEAKED") {
		t.Fatalf("跟随软链泄露了 base 外文件内容: code=%d", w.Code)
	}
	if w.Code == http.StatusOK {
		t.Errorf("越界软链请求不应返回 200，实得 %d", w.Code)
	}
}

func TestServeOutputStillServesRegularFile(t *testing.T) {
	gin.SetMode(gin.TestMode)
	baseDir := t.TempDir()
	good := filepath.Join(baseDir, "ok.png")
	if err := os.WriteFile(good, []byte("\x89PNG ok"), 0644); err != nil {
		t.Fatal(err)
	}
	cfg := &config.Config{Output: config.OutputConfig{BaseDir: baseDir}}
	h := &Handler{cfg: cfg}
	r := gin.New()
	r.GET("/output/*filepath", h.ServeOutput)

	req := httptest.NewRequest(http.MethodGet, "/output/ok.png", nil)
	req.Host = "127.0.0.1"
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Errorf("正常文件应返回 200，实得 %d", w.Code)
	}
}

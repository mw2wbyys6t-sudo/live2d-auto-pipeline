package main

// 无头本地 JSON 计算引擎安全响应头回归测试。
//
// 纯原生桌面架构已移除全部内嵌 Web UI、Tauri WebView 与浏览器端 WASM：
// live2d-api 只作为本机无头 JSON/二进制引擎运行，绝不提供 HTML 页面或浏览器脚本执行环境。
// 因此 Content-Security-Policy 必须锁定为 default-src 'none' / frame-ancestors 'none'，
// Permissions-Policy 必须禁用浏览器端摄像头/麦克风/定位能力（面捕与语音全部在原生层执行）。

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
)

func cspSources(csp, directive string) []string {
	for _, part := range strings.Split(csp, ";") {
		fields := strings.Fields(part)
		if len(fields) > 0 && fields[0] == directive {
			return fields[1:]
		}
	}
	return nil
}

func TestSecurityHeadersHeadlessStrictPolicy(t *testing.T) {
	gin.SetMode(gin.TestMode)
	r := gin.New()
	r.Use(securityHeadersMiddleware())
	r.GET("/probe", func(c *gin.Context) { c.String(http.StatusOK, "ok") })

	req := httptest.NewRequest(http.MethodGet, "/probe", nil)
	w := httptest.NewRecorder()
	r.ServeHTTP(w, req)

	csp := w.Header().Get("Content-Security-Policy")
	if got := cspSources(csp, "default-src"); len(got) != 1 || got[0] != "'none'" {
		t.Errorf("headless API default-src 必须为 'none'，实得 %v (CSP=%s)", got, csp)
	}
	if got := cspSources(csp, "frame-ancestors"); len(got) != 1 || got[0] != "'none'" {
		t.Errorf("frame-ancestors 必须保持 'none'，实得 %v (CSP=%s)", got, csp)
	}
	for _, forbidden := range []string{"unsafe-eval", "unsafe-inline", "cdn.jsdelivr.net", "storage.googleapis.com", "blob:"} {
		if strings.Contains(csp, forbidden) {
			t.Errorf("headless API CSP 不得包含浏览器放宽项 %q (CSP=%s)", forbidden, csp)
		}
	}

	pp := w.Header().Get("Permissions-Policy")
	for _, mustContain := range []string{"camera=()", "microphone=()", "geolocation=()"} {
		if !strings.Contains(pp, mustContain) {
			t.Errorf("headless API Permissions-Policy 必须包含 %q，实得 %s", mustContain, pp)
		}
	}

	if got := w.Header().Get("X-Content-Type-Options"); got != "nosniff" {
		t.Errorf("X-Content-Type-Options 应为 nosniff，实得 %q", got)
	}
	if got := w.Header().Get("X-Frame-Options"); got != "DENY" {
		t.Errorf("X-Frame-Options 应为 DENY，实得 %q", got)
	}
}

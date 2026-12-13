package main

import (
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/gin-gonic/gin"
	"live2d-api/config"
	"live2d-api/handlers"
)

func TestStudioRoutes(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.Output.BaseDir = t.TempDir()
	r := gin.New()
	setupRoutes(r, handlers.NewHandler(cfg, nil, nil))
	s := httptest.NewServer(r)
	defer s.Close()
	for _, tc := range []struct {
		method, path string
		want         int
	}{
		{"GET", "/generate/tasks", 200},
		{"POST", "/layers/manual", 400},
		{"POST", "/rig-editor", 400},
		{"POST", "/projects/missing/artwork", 404},
	} {
		req, err := http.NewRequest(tc.method, s.URL+"/api"+tc.path, nil)
		if err != nil {
			t.Fatal(err)
		}
		resp, err := s.Client().Do(req)
		if err != nil {
			t.Fatal(err)
		}
		resp.Body.Close()
		if resp.StatusCode != tc.want {
			t.Errorf("%s: got %d, want %d", tc.path, resp.StatusCode, tc.want)
		}
	}
}

package services

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"live2d-api/config"
	"live2d-api/models"
)

func TestGenerationRequiresExplicitPlaceholder(t *testing.T) {
	python := testPythonPath(t)
	for _, provider := range []string{"", "auto", "openai", "comfyui", "local_placeholder"} {
		for _, scenario := range []string{"missing_script", "no_engine", "invalid_json", "failure", "placeholder", "partial", "real"} {
			t.Run(provider+"/"+scenario, func(t *testing.T) {
				root := t.TempDir()
				cfg := &config.Config{
					Python: config.PythonConfig{PythonPath: python, ScriptsDir: root, TimeoutSec: 5},
					Output: config.OutputConfig{BaseDir: filepath.Join(root, "output")},
				}
				if err := os.MkdirAll(filepath.Join(root, "core"), 0o755); err != nil {
					t.Fatal(err)
				}
				localScript := "from pathlib import Path\nPath('local_called').touch()\nprint('文件: placeholder.png')\n"
				if err := os.WriteFile(filepath.Join(root, "local_image_generator.py"), []byte(localScript), 0o644); err != nil {
					t.Fatal(err)
				}
				if scenario != "missing_script" {
					script := "import json,sys\nfrom pathlib import Path\nout=Path(sys.argv[sys.argv.index('--output')+1])\nimage=out/'image.png'\nimage.write_bytes(b'png')\n"
					results := map[string]string{
						"no_engine":   `{"success": False, "error_code": "no_image_engine"}`,
						"failure":     `{"success": False, "error": "upstream failed"}`,
						"placeholder": `{"success": True, "character_image": str(image), "steps": {"generate": {"provider": "local_placeholder"}}}`,
						"partial":     `{"success": False, "partial": True, "character_image": str(image), "error": "layering failed"}`,
						"real":        `{"success": True, "character_image": str(image)}`,
					}
					if scenario == "invalid_json" {
						script += "print('invalid output')\n"
					} else {
						script += "print(json.dumps(" + results[scenario] + "))\n"
					}
					if err := os.WriteFile(filepath.Join(root, "core", "workflow.py"), []byte(script), 0o644); err != nil {
						t.Fatal(err)
					}
				}
				resp, err := NewImageGenerator(cfg).GenerateWithCharacter(models.GenerateRequest{Prompt: "test", Provider: provider})
				explicit := provider == "local_placeholder"
				// A successful workflow response that identifies the local placeholder
				// is usable in automatic mode too. Only an actual no-engine failure
				// remains an error when the test workflow cannot produce any image.
				wantSuccess := explicit || scenario == "partial" || scenario == "real" || scenario == "placeholder"
				if wantSuccess {
					if err != nil || resp == nil || !resp.Success {
						t.Fatalf("expected success, got %+v, %v", resp, err)
					}
					if resp.Fallback != (scenario == "placeholder" || (explicit && scenario != "partial" && scenario != "real")) {
						t.Fatalf("unexpected fallback: %+v", resp)
					}
					if resp.Incomplete != (scenario == "partial") {
						t.Fatalf("unexpected incomplete: %+v", resp)
					}
				} else if err == nil || resp != nil {
					t.Fatalf("expected failure, got %+v, %v", resp, err)
				}
				if !explicit && scenario == "no_engine" && !errors.Is(err, ErrNoImageEngine) {
					t.Fatalf("expected ErrNoImageEngine, got %v", err)
				}
				if !explicit && scenario == "failure" && !strings.Contains(err.Error(), "upstream failed") {
					t.Fatalf("workflow error lost: %v", err)
				}
				_, statErr := os.Stat(filepath.Join(root, "local_called"))
				wantLocal := explicit && scenario != "placeholder" && scenario != "partial" && scenario != "real"
				if (statErr == nil) != wantLocal {
					t.Fatalf("local generator called=%v, want %v", statErr == nil, wantLocal)
				}
			})
		}
	}
}

func TestLegacyGenerateImageDoesNotFallBackToPlaceholder(t *testing.T) {
	cfg := &config.Config{Python: config.PythonConfig{ScriptsDir: t.TempDir()}}
	resp, err := NewImageGenerator(cfg).GenerateImage(models.GenerateImageRequest{Prompt: "test"})
	if err == nil || resp != nil || !strings.Contains(err.Error(), "工作流脚本不存在") {
		t.Fatalf("expected workflow failure, got %+v, %v", resp, err)
	}
}

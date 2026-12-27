package config

import (
	"path/filepath"
	"testing"
)

func TestOptionalDataRootUsesConfiguredEnvironmentAndDevelopmentOutput(t *testing.T) {
	cfg := DefaultConfig()
	cfg.DataDir = filepath.Join(t.TempDir(), "configured")
	t.Setenv("LIVE2D_DATA_DIR", filepath.Join(t.TempDir(), "environment"))
	if cfg.OptionalDataRoot() != cfg.DataDir {
		t.Fatal("configured root ignored")
	}
	cfg.DataDir = ""
	if filepath.Base(cfg.OptionalDataRoot()) != "environment" {
		t.Fatal("environment root ignored")
	}
	t.Setenv("LIVE2D_DATA_DIR", "")
	cfg.Output.BaseDir = t.TempDir()
	if cfg.OptionalDataRoot() != filepath.Join(cfg.Output.BaseDir, ".runtime-data") {
		t.Fatal("development root differs from installer")
	}
}

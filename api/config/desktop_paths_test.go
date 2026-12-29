package config

import (
	"os"
	"path/filepath"
	"testing"
)

// v0.10.13 起使用全新的 profile 子树；旧版本目录即使存在也不能读取。

func TestResolveDataRootUsesCleanProfile(t *testing.T) {
	root := t.TempDir()
	got := resolveDataRoot("windows", root, filepath.Join(root, "home"))
	want := filepath.Join(root, appDirName, appProfileDir)
	if got != want {
		t.Fatalf("Windows 数据根应为 %s，实际 %s", want, got)
	}
}

func TestResolveDataRootIgnoresLegacyWindowsDirs(t *testing.T) {
	root := t.TempDir()
	for _, name := range []string{appDirName, "Live2DMasterAgent", "live2d-master-agent"} {
		if err := os.MkdirAll(filepath.Join(root, name), 0o755); err != nil {
			t.Fatalf("构造旧目录失败: %v", err)
		}
	}
	got := resolveDataRoot("windows", root, filepath.Join(root, "home"))
	if got != filepath.Join(root, appDirName, appProfileDir) {
		t.Fatalf("旧目录存在时也必须走全新 profile，实际 %s", got)
	}
}

func TestResolveDocumentsRootUsesCleanProfile(t *testing.T) {
	root := t.TempDir()
	docs := filepath.Join(root, "Documents")
	if err := os.MkdirAll(filepath.Join(docs, "Live2DMasterAgent", "output"), 0o755); err != nil {
		t.Fatalf("构造旧产物目录失败: %v", err)
	}
	got := resolveDocumentsRoot("windows", root, root)
	want := filepath.Join(docs, appDirName, appProfileDir)
	if got != want {
		t.Fatalf("文档产物根应为 %s，实际 %s", want, got)
	}
}

func TestDocumentsAndDataRootsAreDistinctDirectories(t *testing.T) {
	root := t.TempDir()
	data := resolveDataRoot("windows", root, filepath.Join(root, "home"))
	docs := resolveDocumentsRoot("windows", root, root)
	if data == docs {
		t.Fatalf("数据根与文档根不应相同: %s", data)
	}
	if filepath.Base(data) != appProfileDir || filepath.Base(docs) != appProfileDir {
		t.Errorf("两处都应落在 profile 子树，实际 %s / %s", data, docs)
	}
}

func TestResolveDataRootUnixUsesCleanProfile(t *testing.T) {
	home := filepath.Join(t.TempDir(), "home")
	if err := os.MkdirAll(home, 0o755); err != nil {
		t.Fatalf("构造 home 失败: %v", err)
	}
	got := resolveDataRoot("linux", "", home)
	if got != filepath.Join(home, appDirNameUnix, appProfileDir) {
		t.Fatalf("Unix 数据根应为 profile 子树，实际 %s", got)
	}
}

// LogsDir 的取值必须与 core/app_paths.writable_data_root() 一致：
// 有可写数据根用它，没有则退回项目根（开发环境日志留在仓库里）。
// 两边规则一旦分叉，自检页报的路径就又指向一个不存在的地方。
func TestLogsDirFollowsDataRoot(t *testing.T) {
	root := t.TempDir()
	withData := &Config{DataDir: filepath.Join(root, "AppData", "PygmalionStudio"),
		Python: PythonConfig{ScriptsDir: filepath.Join(root, "install", "app")}}
	if got, want := withData.LogsDir(), filepath.Join(withData.DataDir, "logs"); got != want {
		t.Errorf("桌面版 LogsDir = %q，应为 %q（安装目录不可写，卸载还会带走日志）", got, want)
	}

	dev := &Config{Python: PythonConfig{ScriptsDir: filepath.Join(root, "repo")}}
	if got, want := dev.LogsDir(), filepath.Join(root, "repo", "logs"); got != want {
		t.Errorf("开发环境 LogsDir = %q，应为 %q（不该悄悄搬去用户目录）", got, want)
	}

	// ScriptsDir 也为空时退回产物目录，至少报一个真实存在概念的位置。
	empty := &Config{Output: OutputConfig{BaseDir: filepath.Join(root, "out")}}
	if got, want := empty.LogsDir(), filepath.Join(root, "out", "logs"); got != want {
		t.Errorf("无 ScriptsDir 时 LogsDir = %q，应为 %q", got, want)
	}
}

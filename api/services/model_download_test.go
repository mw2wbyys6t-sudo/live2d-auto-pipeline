package services

import (
	"testing"
)

func TestModelDownloaderListAndGuards(t *testing.T) {
	m := NewModelDownloader("") // 空 HfCache：未配置可写目录
	list := m.List()
	if list == nil {
		t.Fatal("清单为空时必须返回空数组（JSON []），不能是 nil")
	}
	if len(list) != 2 || list[0]["name"] != "sd15-inpaint" || list[0]["license"] != "CreativeML-OpenRAIL-M" ||
		list[1]["name"] != "anime-body" || list[1]["license"] != "Apache-2.0" {
		t.Fatalf("缺少固定版本和许可的补画模型清单: %v", list)
	}

	if err := m.Start("nonexistent-model"); err == nil {
		t.Fatal("未知模型 Start 应报错")
	}
	// 取消不存在的任务不报错（幂等）。
	m.Cancel("nonexistent-model")

	st := m.Status("nonexistent-model")
	if st.State != "idle" {
		t.Errorf("未下载状态应为 idle，实得 %q", st.State)
	}
}

func TestModelDownloaderEmptyCatalogIsArray(t *testing.T) {
	saved := optionalRegistry
	optionalRegistry = nil
	defer func() { optionalRegistry = saved }()
	if list := NewModelDownloader("").List(); list == nil || len(list) != 0 {
		t.Fatalf("empty catalog must be an array: %v", list)
	}
}

// TestModelDownloaderRejectsStartWithoutHfCache 守住「无可写目录不启动下载」：
// 临时注入一个条目，验证空 HfCache 时 Start 报错而不是写到只读安装目录。
func TestModelDownloaderRejectsStartWithoutHfCache(t *testing.T) {
	saved := optionalRegistry
	optionalRegistry = []OptionalComponent{{
		Name:       "probe",
		URL:        "https://example.invalid/probe.bin",
		RelPath:    "probe/probe.bin",
		SizeHintMB: 1,
	}}
	defer func() { optionalRegistry = saved }()

	m := NewModelDownloader("")
	if err := m.Start("probe"); err == nil {
		t.Fatal("空 HfCache 时 Start 应报错（无可写目录）")
	}
}

package services

import (
	"testing"
)

// 清单只读、未知组件报错、空缓存目录拒绝启动、取消幂等。
//
// 清单当前为空（重型学习式分层后端已移除，没有随包外下载的重模型），
// 此时 List() 必须返回空数组而不是 nil —— 接口直接把它序列化成 JSON 数组，
// nil 会变成 null，前端按数组渲染会崩。
func TestModelDownloaderListAndGuards(t *testing.T) {
	m := NewModelDownloader("") // 空 HfCache：未配置可写目录
	list := m.List()
	if list == nil {
		t.Fatal("清单为空时必须返回空数组（JSON []），不能是 nil")
	}
	if len(list) != 0 {
		t.Fatalf("当前可选模型清单应为空，实得 %d 项: %v", len(list), list)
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

package services

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"live2d-api/config"
	"live2d-api/models"
)

// trashTestWork 造一件带完整产物（图片 / 分层目录 / PSD / 导出模型）的作品。
func trashTestWork(t *testing.T, cfg *config.Config, name string) map[string]interface{} {
	t.Helper()
	dir := filepath.Join(cfg.Output.BaseDir, "characters", name)
	layers := filepath.Join(dir, "layers_1")
	modelDir := filepath.Join(dir, "model")
	for _, sub := range []string{layers, modelDir} {
		if err := os.MkdirAll(sub, 0o755); err != nil {
			t.Fatalf("创建目录失败: %v", err)
		}
	}
	image := filepath.Join(dir, "image.png")
	psd := filepath.Join(dir, "character.psd")
	model3 := filepath.Join(modelDir, "character.model3.json")
	for _, path := range []string{image, psd, model3} {
		if err := os.WriteFile(path, []byte("x"), 0o644); err != nil {
			t.Fatalf("写入产物失败: %v", err)
		}
	}

	RecordLatestGeneration(cfg, &models.GenerateImageResponse{
		ImagePath:  image,
		LayersDir:  layers,
		PSDPath:    psd,
		Model3JSON: model3,
		OutputDir:  dir,
		Success:    true,
		PromptUser: name,
	})

	items := ListGenerations(cfg, 0)
	if len(items) == 0 {
		t.Fatalf("作品没有落进历史")
	}
	return items[0]
}

func trashWorkID(t *testing.T, record map[string]interface{}) string {
	t.Helper()
	id := workIDFor(record)
	if id == "" {
		t.Fatalf("记录没有作品 id")
	}
	return id
}

func candidatePaths(candidates []PurgeCandidate) []string {
	out := make([]string, 0, len(candidates))
	for _, candidate := range candidates {
		out = append(out, candidate.Path)
	}
	return out
}

func hasCandidatePath(list []string, path string) bool {
	for _, item := range list {
		if item == path {
			return true
		}
	}
	return false
}

// coveredBy 判断路径是否会被列表里的某个目录候选一并删掉（预览只列父目录，
// 不重复列出其中的文件）。
func coveredBy(list []string, path string) bool {
	for _, item := range list {
		if item == path || strings.HasPrefix(path, item+string(filepath.Separator)) {
			return true
		}
	}
	return false
}

func protectedReason(candidates []PurgeCandidate, path string) string {
	for _, candidate := range candidates {
		if candidate.Path == path {
			return candidate.Reason
		}
	}
	return ""
}

func TestTrashWorkMovesRecordWithoutTouchingArtifacts(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "char_1")
	id := trashWorkID(t, record)
	image := stringField(record, "image_path")

	if err := TrashWork(cfg, id); err != nil {
		t.Fatalf("移入回收站失败: %v", err)
	}

	if items := ListGenerations(cfg, 0); len(items) != 0 {
		t.Fatalf("历史里还剩 %d 条", len(items))
	}
	if items := ListTrash(cfg); len(items) != 1 {
		t.Fatalf("回收站应有 1 条，实际 %d", len(items))
	}
	if _, err := os.Stat(image); err != nil {
		t.Fatalf("移入回收站不该动产物: %v", err)
	}
	if _, err := os.Stat(latestGenerationPath(cfg)); !os.IsNotExist(err) {
		t.Fatalf("latest 仍指向已回收的作品")
	}
}

func TestRestoreWorkPutsRecordBack(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "char_1")
	id := trashWorkID(t, record)

	if err := TrashWork(cfg, id); err != nil {
		t.Fatalf("移入回收站失败: %v", err)
	}
	restored, err := RestoreWork(cfg, id)
	if err != nil {
		t.Fatalf("恢复失败: %v", err)
	}
	if _, ok := restored["trashed_at"]; ok {
		t.Fatalf("恢复后不该还带着 trashed_at")
	}
	if items := ListGenerations(cfg, 0); len(items) != 1 {
		t.Fatalf("历史应恢复 1 条，实际 %d", len(items))
	}
	if items := ListTrash(cfg); len(items) != 0 {
		t.Fatalf("回收站应清空，实际 %d", len(items))
	}
}

func TestPlanPurgeProtectsSourceImageAndSharedRoot(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "char_1")
	id := trashWorkID(t, record)
	if err := TrashWork(cfg, id); err != nil {
		t.Fatalf("移入回收站失败: %v", err)
	}

	plan, err := PlanPurge(cfg, id)
	if err != nil {
		t.Fatalf("生成预览失败: %v", err)
	}

	deletable := candidatePaths(plan.Deletable)
	for _, field := range []string{"layers_dir", "psd_path", "model3_json"} {
		path, _ := filepath.Abs(stringField(record, field))
		if !coveredBy(deletable, path) {
			t.Fatalf("%s 应可删：%v", field, deletable)
		}
	}

	image, _ := filepath.Abs(stringField(record, "image_path"))
	if hasCandidatePath(deletable, image) {
		t.Fatalf("来源图永远不该进可删列表")
	}
	if reason := protectedReason(plan.Protected, image); reason == "" {
		t.Fatalf("来源图必须出现在受保护列表并写明理由")
	}
	if outputDir, _ := filepath.Abs(stringField(record, "output_dir")); hasCandidatePath(deletable, outputDir) {
		t.Fatalf("产物根目录永远不该进可删列表")
	}
}

func TestPlanPurgeProtectsPathsSharedWithAnotherWork(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "char_1")
	id := trashWorkID(t, record)

	// 另一件作品引用同一份 PSD：归属不明，必须保护。
	otherDir := filepath.Join(cfg.Output.BaseDir, "characters", "char_2")
	if err := os.MkdirAll(otherDir, 0o755); err != nil {
		t.Fatalf("创建目录失败: %v", err)
	}
	otherImage := filepath.Join(otherDir, "image.png")
	if err := os.WriteFile(otherImage, []byte("x"), 0o644); err != nil {
		t.Fatalf("写入图片失败: %v", err)
	}
	appendGenerationHistory(cfg, map[string]interface{}{
		"id":         "w_other",
		"image_path": otherImage,
		"psd_path":   stringField(record, "psd_path"),
		"created_at": "2026-01-01T00:00:00Z",
	})

	if err := TrashWork(cfg, id); err != nil {
		t.Fatalf("移入回收站失败: %v", err)
	}
	plan, err := PlanPurge(cfg, id)
	if err != nil {
		t.Fatalf("生成预览失败: %v", err)
	}

	psd, _ := filepath.Abs(stringField(record, "psd_path"))
	if hasCandidatePath(candidatePaths(plan.Deletable), psd) {
		t.Fatalf("被其他作品引用的 PSD 不该可删")
	}
	if reason := protectedReason(plan.Protected, psd); !strings.Contains(reason, "其他作品") {
		t.Fatalf("受保护理由应说明被其他作品引用，实际 %q", reason)
	}
}

func TestPlanPurgeProtectsWeightsAndPathsOutsideOutput(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "char_1")
	id := trashWorkID(t, record)

	outside := filepath.Join(t.TempDir(), "outside_layers")
	if err := os.MkdirAll(outside, 0o755); err != nil {
		t.Fatalf("创建目录失败: %v", err)
	}
	weights := filepath.Join(cfg.Output.BaseDir, "models", "custom", "layering")
	if err := os.MkdirAll(weights, 0o755); err != nil {
		t.Fatalf("创建目录失败: %v", err)
	}

	history := readGenerationHistory(cfg)
	for _, item := range history {
		if item != nil && workIDFor(item) == id {
			item["layers_dir"] = outside
			item["model_dir"] = weights
		}
	}
	writeGenerationHistory(cfg, history)
	if err := TrashWork(cfg, id); err != nil {
		t.Fatalf("移入回收站失败: %v", err)
	}

	plan, err := PlanPurge(cfg, id)
	if err != nil {
		t.Fatalf("生成预览失败: %v", err)
	}
	deletable := candidatePaths(plan.Deletable)
	if hasCandidatePath(deletable, outside) {
		t.Fatalf("产物目录外的路径不该可删")
	}
	if hasCandidatePath(deletable, weights) {
		t.Fatalf("模型权重目录不该可删")
	}
	if reason := protectedReason(plan.Protected, weights); !strings.Contains(reason, "权重") {
		t.Fatalf("权重目录的受保护理由不对：%q", reason)
	}
}

func TestPurgeRequiresExplicitConfirmation(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "char_1")
	id := trashWorkID(t, record)
	if err := TrashWork(cfg, id); err != nil {
		t.Fatalf("移入回收站失败: %v", err)
	}

	if _, err := PurgeWork(cfg, id, false); err == nil {
		t.Fatalf("未确认时必须拒绝永久删除")
	}
	if items := ListTrash(cfg); len(items) != 1 {
		t.Fatalf("拒绝后记录不该丢")
	}
	if _, err := os.Stat(stringField(record, "layers_dir")); err != nil {
		t.Fatalf("拒绝后产物不该被动: %v", err)
	}
}

func TestPurgeDeletesOnlyDeletablePaths(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "char_1")
	id := trashWorkID(t, record)
	if err := TrashWork(cfg, id); err != nil {
		t.Fatalf("移入回收站失败: %v", err)
	}

	plan, err := PurgeWork(cfg, id, true)
	if err != nil {
		t.Fatalf("永久删除失败: %v", err)
	}
	if len(plan.Failed) != 0 {
		t.Fatalf("不该有删除失败项: %+v", plan.Failed)
	}

	for _, field := range []string{"layers_dir", "psd_path", "model3_json"} {
		if _, err := os.Stat(stringField(record, field)); !os.IsNotExist(err) {
			t.Fatalf("%s 应已被删除", field)
		}
	}
	if _, err := os.Stat(stringField(record, "image_path")); err != nil {
		t.Fatalf("来源图必须保留: %v", err)
	}
	if items := ListTrash(cfg); len(items) != 0 {
		t.Fatalf("回收站应清空，实际 %d", len(items))
	}
}

func TestPlanPurgeRejectsWorkThatIsNotInTrash(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "char_1")

	if _, err := PlanPurge(cfg, trashWorkID(t, record)); err == nil {
		t.Fatalf("只有回收站里的作品才能永久删除")
	}
}

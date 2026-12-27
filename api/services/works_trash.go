package services

import (
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"maps"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"live2d-api/config"
)

// generations_trash.json 是回收站：作品先进这里，可以原样恢复；只有从回收站
// 出发才允许永久删除，而且必须显式二次确认。
//
// 硬规则（见 docs 与项目约定）：
//   - 来源图（image_path）永远不删——它可能是用户上传的原图；
//   - 产物根目录（output_dir）永远不删——所有作品共用；
//   - 模型权重 / 共享素材目录永远不删；
//   - 任何被其他作品引用的路径都不删；
//   - 不在产物目录内的路径不删（无法确认归属）。
//
// 可删的只有「这件作品独有、且在产物目录内」的分层目录、PSD 与导出模型。
const generationsTrashFileName = "generations_trash.json"

// Serialize record transactions across generation, manual editing and trash.
// Atomic replacement protects readers while this lock prevents lost updates.
var workRecordsMu sync.Mutex

// File operations are replaceable in package tests to exercise disk failures.
var workRecordCreateTemp = os.CreateTemp
var workRecordRename = os.Rename

// PurgeCandidate 一条待清理路径。Reason 非空表示受保护、不会被删。
type PurgeCandidate struct {
	Path   string `json:"path"`
	Kind   string `json:"kind"` // file | dir
	Reason string `json:"reason,omitempty"`
}

// PurgePlan 永久删除前的预览：删什么、护什么、为什么。
type PurgePlan struct {
	WorkID    string           `json:"work_id"`
	InTrash   bool             `json:"in_trash"`
	Deletable []PurgeCandidate `json:"deletable"`
	Protected []PurgeCandidate `json:"protected"`
	Failed    []PurgeCandidate `json:"failed,omitempty"`
}

var protectedSegments = map[string]bool{
	"models": true, "weights": true, "checkpoints": true,
	"loras": true, "embeddings": true, "cache": true, ".git": true,
}

var protectedExts = map[string]bool{
	".onnx": true, ".pt": true, ".pth": true, ".safetensors": true,
	".ckpt": true, ".bin": true,
}

func generationsTrashPath(cfg *config.Config) string {
	return filepath.Join(cfg.Output.BaseDir, generationsTrashFileName)
}

func readTrash(cfg *config.Config) []map[string]interface{} {
	if cfg == nil {
		return nil
	}
	data, err := os.ReadFile(generationsTrashPath(cfg))
	if err != nil {
		return nil
	}
	var items []map[string]interface{}
	if json.Unmarshal(data, &items) != nil {
		return nil
	}
	return items
}

func writeTrash(cfg *config.Config, items []map[string]interface{}) error {
	if cfg == nil {
		return fmt.Errorf("服务未就绪")
	}
	return writeWorkRecords(generationsTrashPath(cfg), items)
}

func readWorkRecords(path string) ([]map[string]interface{}, error) {
	data, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, fmt.Errorf("读取作品记录失败: %w", err)
	}
	var items []map[string]interface{}
	if err := json.Unmarshal(data, &items); err != nil {
		return nil, fmt.Errorf("解析作品记录失败: %w", err)
	}
	return items, nil
}

func writeWorkRecords(path string, items []map[string]interface{}) error {
	return writeWorkJSON(path, items)
}

func writeWorkJSON(path string, value interface{}) error {
	b, err := json.MarshalIndent(value, "", "  ")
	if err != nil {
		return fmt.Errorf("序列化作品记录失败: %w", err)
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return fmt.Errorf("创建作品记录目录失败: %w", err)
	}
	file, err := workRecordCreateTemp(filepath.Dir(path), ".work-records-*.tmp")
	if err != nil {
		return fmt.Errorf("创建作品记录临时文件失败: %w", err)
	}
	tmp := file.Name()
	defer os.Remove(tmp)
	if _, err := file.Write(b); err != nil {
		file.Close()
		return fmt.Errorf("写入作品记录失败: %w", err)
	}
	if err := file.Sync(); err != nil {
		file.Close()
		return fmt.Errorf("同步作品记录失败: %w", err)
	}
	if err := file.Close(); err != nil {
		return err
	}
	if err := workRecordRename(tmp, path); err != nil {
		_ = os.Remove(tmp)
		return fmt.Errorf("替换作品记录失败: %w", err)
	}
	return nil
}

func withoutIndex(items []map[string]interface{}, index int) []map[string]interface{} {
	out := make([]map[string]interface{}, 0, len(items))
	out = append(out, items[:index]...)
	out = append(out, items[index+1:]...)
	return out
}

// TrashWork 把作品移入回收站：只动记录，不碰磁盘产物，所以随时可以原样恢复。
func TrashWork(cfg *config.Config, id string) error {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	if cfg == nil {
		return fmt.Errorf("服务未就绪")
	}
	if id == "" {
		return fmt.Errorf("缺少作品 id")
	}
	history, err := readWorkRecords(generationsHistoryPath(cfg))
	if err != nil {
		return err
	}
	trash, err := readWorkRecords(generationsTrashPath(cfg))
	if err != nil {
		return err
	}
	for index, item := range history {
		if item == nil || workIDFor(item) != id {
			continue
		}
		item = maps.Clone(item)
		item["id"] = id
		item["trashed_at"] = time.Now().Format(time.RFC3339)
		kept := []map[string]interface{}{item}
		for _, existing := range trash {
			if existing != nil && workIDFor(existing) != id {
				kept = append(kept, existing)
			}
		}
		if err := writeTrash(cfg, kept); err != nil {
			return err
		}
		if err := writeWorkRecords(generationsHistoryPath(cfg), withoutIndex(history, index)); err != nil {
			return errors.Join(err, writeTrash(cfg, trash))
		}
		// latest 还指着这件作品时一并清掉，否则预览/桌宠会继续用它。
		if latest := readLatestRecord(cfg); latest != nil && workIDFor(latest) == id {
			if err := os.Remove(latestGenerationPath(cfg)); err != nil && !os.IsNotExist(err) {
				rollbackErr := writeWorkRecords(generationsHistoryPath(cfg), history)
				if rollbackErr != nil {
					return errors.Join(fmt.Errorf("清理最近作品记录失败: %w", err), rollbackErr)
				}
				return errors.Join(fmt.Errorf("清理最近作品记录失败: %w", err), writeTrash(cfg, trash))
			}
		}
		return nil
	}
	return fmt.Errorf("作品不存在或已被清理")
}

// ListTrash 列出回收站（新的在前）。产物可能已被用户手动删掉，这里不做存活过滤。
func ListTrash(cfg *config.Config) []map[string]interface{} {
	items := readTrash(cfg)
	out := make([]map[string]interface{}, 0, len(items))
	for _, item := range items {
		if item == nil {
			continue
		}
		enrichLatestGeneration(cfg, item)
		out = append(out, item)
	}
	return out
}

// RestoreWork 把作品从回收站放回历史（保持在最前）。
func RestoreWork(cfg *config.Config, id string) (map[string]interface{}, error) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	if cfg == nil {
		return nil, fmt.Errorf("服务未就绪")
	}
	if id == "" {
		return nil, fmt.Errorf("缺少作品 id")
	}
	trash, err := readWorkRecords(generationsTrashPath(cfg))
	if err != nil {
		return nil, err
	}
	history, err := readWorkRecords(generationsHistoryPath(cfg))
	if err != nil {
		return nil, err
	}
	for index, item := range trash {
		if item == nil || workIDFor(item) != id {
			continue
		}
		item = maps.Clone(item)
		delete(item, "trashed_at")
		item["restored_at"] = time.Now().Format(time.RFC3339)
		key := historyEntryKey(item)
		kept := []map[string]interface{}{item}
		for _, existing := range history {
			if existing == nil {
				continue
			}
			if key != "" && historyEntryKey(existing) == key {
				continue
			}
			kept = append(kept, existing)
		}
		if err := writeWorkRecords(generationsHistoryPath(cfg), kept); err != nil {
			return nil, err
		}
		if err := writeTrash(cfg, withoutIndex(trash, index)); err != nil {
			return nil, errors.Join(err, writeWorkRecords(generationsHistoryPath(cfg), history))
		}
		enrichLatestGeneration(cfg, item)
		return item, nil
	}
	return nil, fmt.Errorf("回收站里没有这件作品")
}

func isInside(path, dir string) bool {
	rel, err := filepath.Rel(dir, path)
	if err != nil {
		return false
	}
	return rel != "." && !strings.HasPrefix(rel, "..") && rel != ".."
}

// ownershipPaths 一条记录声称拥有的路径。刻意不含 output_dir：它是所有作品
// 共用的产物根目录，拿它当归属会让任何东西都变成「被其他作品引用」。
func ownershipPaths(record map[string]interface{}) []string {
	var out []string
	for _, field := range []string{"image_path", "layers_dir", "psd_path", "model3_json", "model_dir"} {
		if value := stringField(record, field); strings.TrimSpace(value) != "" {
			out = append(out, value)
		}
	}
	for _, model := range workModels(nil, record) {
		for _, field := range []string{"model3_json", "model_dir"} {
			if value := stringField(model, field); strings.TrimSpace(value) != "" {
				out = append(out, value)
			}
		}
	}
	if versions, ok := record["layer_versions"].([]interface{}); ok {
		for _, value := range versions {
			if version, ok := value.(map[string]interface{}); ok {
				out = append(out, ownershipPaths(version)...)
			}
		}
	}
	return out
}

// purgeCandidates 列出这件作品**可能**要清理的路径（还没做保护判定）。
func purgeCandidates(record map[string]interface{}) []PurgeCandidate {
	candidates := []PurgeCandidate{}
	add := func(path, kind string) {
		if strings.TrimSpace(path) != "" {
			candidates = append(candidates, PurgeCandidate{Path: path, Kind: kind})
		}
	}
	add(stringField(record, "layers_dir"), "dir")
	add(stringField(record, "psd_path"), "file")
	add(stringField(record, "model3_json"), "file")
	add(stringField(record, "model_dir"), "dir")
	for _, model := range workModels(nil, record) {
		add(stringField(model, "model3_json"), "file")
		add(stringField(model, "model_dir"), "dir")
	}
	return normalizeCandidates(candidates)
}

func normalizeCandidates(candidates []PurgeCandidate) []PurgeCandidate {
	seen := map[string]bool{}
	unique := make([]PurgeCandidate, 0, len(candidates))
	for _, candidate := range candidates {
		abs, err := filepath.Abs(candidate.Path)
		if err != nil {
			continue
		}
		candidate.Path = abs
		if seen[abs] {
			continue
		}
		seen[abs] = true
		unique = append(unique, candidate)
	}

	// 已经被某个目录候选覆盖的子路径不必单列（否则删目录后再删文件必然报错）。
	out := make([]PurgeCandidate, 0, len(unique))
	for _, candidate := range unique {
		nested := false
		for _, other := range unique {
			if other.Path == candidate.Path || other.Kind != "dir" {
				continue
			}
			if isInside(candidate.Path, other.Path) {
				nested = true
				break
			}
		}
		if !nested {
			out = append(out, candidate)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Path < out[j].Path })
	return out
}

func otherRecords(cfg *config.Config, id string) ([]map[string]interface{}, error) {
	history, err := readWorkRecords(generationsHistoryPath(cfg))
	if err != nil {
		return nil, err
	}
	trash, err := readWorkRecords(generationsTrashPath(cfg))
	if err != nil {
		return nil, err
	}
	all := append(history, trash...)
	out := make([]map[string]interface{}, 0, len(all))
	for _, item := range all {
		if item == nil || workIDFor(item) == id {
			continue
		}
		out = append(out, item)
	}
	return out, nil
}

func protectReason(cfg *config.Config, candidate PurgeCandidate,
	others []map[string]interface{}) string {
	base, err := filepath.Abs(cfg.Output.BaseDir)
	if err != nil {
		return "产物目录不可解析"
	}
	path := candidate.Path
	if path == base {
		return "产物根目录为所有作品共用"
	}
	if !isInside(path, base) {
		return "不在产物目录内，无法确认归属"
	}
	rel, err := filepath.Rel(base, path)
	if err == nil {
		for _, segment := range strings.Split(filepath.ToSlash(rel), "/") {
			if protectedSegments[strings.ToLower(segment)] {
				return "模型权重/共享素材目录受保护"
			}
		}
	}
	if protectedExts[strings.ToLower(filepath.Ext(path))] {
		return "模型权重文件受保护"
	}
	for _, other := range others {
		for _, claimed := range ownershipPaths(other) {
			abs, err := filepath.Abs(claimed)
			if err != nil {
				continue
			}
			if abs == path || isInside(path, abs) || isInside(abs, path) {
				return "被其他作品引用"
			}
		}
	}
	return ""
}

func purgeProtection(cfg *config.Config, candidate PurgeCandidate, record map[string]interface{}, others []map[string]interface{}) string {
	if reason := protectReason(cfg, candidate, others); reason != "" {
		return reason
	}
	if image := strings.TrimSpace(stringField(record, "image_path")); image != "" {
		abs, err := filepath.Abs(image)
		if err != nil {
			return "来源图路径不可解析"
		}
		if strings.EqualFold(abs, candidate.Path) || isInside(abs, candidate.Path) {
			return "来源图受保护"
		}
	}
	base, err := filepath.Abs(cfg.Output.BaseDir)
	if err != nil {
		return "产物目录不可解析"
	}
	for path := candidate.Path; isInside(path, base); path = filepath.Dir(path) {
		info, err := os.Lstat(path)
		if err != nil && !os.IsNotExist(err) {
			return "无法检查产物路径"
		}
		if err == nil && info.Mode()&os.ModeSymlink != 0 {
			return "符号链接路径无法确认归属"
		}
	}
	reason := ""
	err = filepath.WalkDir(candidate.Path, func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if entry.Type()&os.ModeSymlink != 0 {
			reason = "目录包含符号链接，无法确认归属"
			return fs.SkipAll
		}
		if reason = protectReason(cfg, PurgeCandidate{Path: path}, others); reason != "" {
			return fs.SkipAll
		}
		return nil
	})
	if err != nil && !os.IsNotExist(err) {
		return "无法检查目录内容"
	}
	return reason
}

// PlanPurge 预览永久删除会动哪些路径。只有回收站里的作品才能预览/执行。
func PlanPurge(cfg *config.Config, id string) (*PurgePlan, error) {
	if cfg == nil {
		return nil, fmt.Errorf("服务未就绪")
	}
	if id == "" {
		return nil, fmt.Errorf("缺少作品 id")
	}
	trash, err := readWorkRecords(generationsTrashPath(cfg))
	if err != nil {
		return nil, err
	}
	var record map[string]interface{}
	for _, item := range trash {
		if item != nil && workIDFor(item) == id {
			record = item
			break
		}
	}
	if record == nil {
		return nil, fmt.Errorf("只有回收站里的作品才能永久删除")
	}

	others, err := otherRecords(cfg, id)
	if err != nil {
		return nil, err
	}
	plan := &PurgePlan{WorkID: id, InTrash: true}

	for _, candidate := range purgeCandidates(record) {
		if reason := purgeProtection(cfg, candidate, record, others); reason != "" {
			candidate.Reason = reason
			plan.Protected = append(plan.Protected, candidate)
			continue
		}
		plan.Deletable = append(plan.Deletable, candidate)
	}

	// 永远不删的两类也列出来，让界面能解释「为什么图片还在」。
	if image := strings.TrimSpace(stringField(record, "image_path")); image != "" {
		if abs, err := filepath.Abs(image); err == nil {
			plan.Protected = append(plan.Protected, PurgeCandidate{
				Path: abs, Kind: "file", Reason: "来源图受保护",
			})
		}
	}
	if outputDir := strings.TrimSpace(stringField(record, "output_dir")); outputDir != "" {
		if abs, err := filepath.Abs(outputDir); err == nil {
			plan.Protected = append(plan.Protected, PurgeCandidate{
				Path: abs, Kind: "dir", Reason: "产物根目录为所有作品共用",
			})
		}
	}
	return plan, nil
}

// PurgeWork 永久删除：必须 confirm=true，且只删 PlanPurge 判定为可删的路径。
func PurgeWork(cfg *config.Config, id string, confirm bool) (*PurgePlan, error) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	if !confirm {
		return nil, fmt.Errorf("永久删除必须二次确认（confirm=true）")
	}
	plan, err := PlanPurge(cfg, id)
	if err != nil {
		return nil, err
	}

	for _, candidate := range plan.Deletable {
		var removeErr error
		if candidate.Kind == "dir" {
			removeErr = os.RemoveAll(candidate.Path)
		} else {
			removeErr = os.Remove(candidate.Path)
		}
		if removeErr != nil && !os.IsNotExist(removeErr) {
			candidate.Reason = removeErr.Error()
			plan.Failed = append(plan.Failed, candidate)
		}
	}

	if len(plan.Failed) != 0 {
		return plan, fmt.Errorf("部分产物删除失败，作品保留在回收站")
	}
	trash, err := readWorkRecords(generationsTrashPath(cfg))
	if err != nil {
		return plan, err
	}
	for index, item := range trash {
		if item != nil && workIDFor(item) == id {
			if err := writeTrash(cfg, withoutIndex(trash, index)); err != nil {
				return plan, err
			}
			break
		}
	}
	return plan, nil
}

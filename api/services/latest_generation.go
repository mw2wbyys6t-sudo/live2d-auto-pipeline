package services

import (
	"crypto/sha1"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"strings"
	"time"

	"live2d-api/config"
	"live2d-api/models"
)

// latest_generation.json 是「生成 → 分层 → 导出 → 桌宠」跨页面接力的记录文件，
// 与 Python 端 api_server.py 的 _record_generation 保持同一份契约。
const latestGenerationFileName = "latest_generation.json"

func latestGenerationPath(cfg *config.Config) string {
	return filepath.Join(cfg.Output.BaseDir, latestGenerationFileName)
}

// RecordLatestGeneration 在角色工作流成功后落盘最近一次生成记录（尽力而为，
// 失败不影响主流程）。字段与 Python 端 _record_generation 对齐。
func RecordLatestGeneration(cfg *config.Config, resp *models.GenerateImageResponse) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	if cfg == nil || resp == nil {
		return
	}
	record := map[string]interface{}{
		"id":               newWorkID(),
		"character_id":     resp.CharacterID,
		"image_path":       resp.ImagePath,
		"image_url":        outputURLForPath(cfg, resp.ImagePath, resp.ImageURL),
		"layers_dir":       resp.LayersDir,
		"psd_path":         resp.PSDPath,
		"model3_json":      resp.Model3JSON,
		"output_dir":       resp.OutputDir,
		"width":            resp.Width,
		"height":           resp.Height,
		"prompt":           resp.PromptUser,
		"effective_prompt": resp.EffectivePrompt,
		"prompt_sent":      resp.PromptSent,
		"prompt_lang":      resp.PromptLang,
		"prompt_mismatch":  resp.PromptMismatch,
		// 占位图必须能在重开界面后仍然认得出来：只挂在当次响应上的话，
		// 用户刷新一次左栏，那张假立绘就又变成一次"正常成功"了。
		"fallback":        resp.Fallback,
		"fallback_reason": resp.FallbackReason,
		// 部分成功同样必须落盘：否则刷新左栏后，这件的"后续失败"提示消失，
		// 又变成一次看起来完整、实际没有分层/模型的作品。
		"incomplete":        resp.Incomplete,
		"incomplete_reason": resp.IncompleteReason,
		"size_downgraded":   resp.SizeDowngraded,
		"created_at":        time.Now().Format(time.RFC3339),
	}
	writeLatestGeneration(cfg, record)
	appendGenerationHistoryLocked(cfg, record)
}

// outputURLForPath 优先由 output 目录内的真实路径推导 Web URL；推导失败
// （例如路径不在 output 下）才退回调用方给的原值。
func outputURLForPath(cfg *config.Config, path, fallback string) string {
	if url := OutputURLFor(cfg, path); url != "" {
		return url
	}
	return fallback
}

func writeLatestGeneration(cfg *config.Config, record map[string]interface{}) {
	if cfg == nil {
		return
	}
	if err := writeWorkJSON(latestGenerationPath(cfg), record); err != nil {
		log.Printf("preserving latest generation after record write failure: %v", err)
	}
}

// OutputURLFor 把 output 目录内文件的绝对路径转换为可被 /output/* 静态路由
// 直接服务的 Web URL；不在 output 目录内或出错时返回空串。
func OutputURLFor(cfg *config.Config, path string) string {
	if path == "" || cfg == nil {
		return ""
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		return ""
	}
	base, err := filepath.Abs(cfg.Output.BaseDir)
	if err != nil {
		return ""
	}
	rel, err := filepath.Rel(base, abs)
	if err != nil || rel == ".." || strings.HasPrefix(rel, "..") {
		return ""
	}
	return "/output/" + filepath.ToSlash(rel)
}

// enrichLatestGeneration 在读取到的记录上补充前端可直接使用的派生字段：
// model3_url（Web 可加载的 model3.json 地址）、model_dir（桌宠部署所需目录）、
// psd_url。旧记录或缺字段的回退扫描结果都会被补齐。
func enrichLatestGeneration(cfg *config.Config, record map[string]interface{}) {
	model3JSON, _ := record["model3_json"].(string)
	if model3JSON != "" {
		if record["model_dir"] == "" || record["model_dir"] == nil {
			record["model_dir"] = filepath.Dir(model3JSON)
		}
		if record["model3_url"] == "" || record["model3_url"] == nil {
			record["model3_url"] = OutputURLFor(cfg, model3JSON)
		}
	}
	psdPath, _ := record["psd_path"].(string)
	if psdPath != "" && (record["psd_url"] == "" || record["psd_url"] == nil) {
		record["psd_url"] = OutputURLFor(cfg, psdPath)
	}
	ensureWorkIdentity(cfg, record)
}

// GetLatestGeneration 返回最近一次成功生成的产物。
// 优先读取 latest_generation.json；不存在时回退为扫描 output 目录下
// 最新的 *.model3.json（覆盖纯 Go 侧生成/导出后未写记录的场景）。
func GetLatestGeneration(cfg *config.Config) (map[string]interface{}, error) {
	trash := generationTrashIndex(cfg)
	if data, err := os.ReadFile(latestGenerationPath(cfg)); err == nil {
		var record map[string]interface{}
		if json.Unmarshal(data, &record) == nil && len(record) > 0 && recordFilesExist(record) &&
			latestRecordRuntimeReady(record) && !trash.containsRecord(record) {
			enrichLatestGeneration(cfg, record)
			return record, nil
		}
	}

	model3JSON, err := findNewestModel3OutsideTrash(cfg.Output.BaseDir, trash)
	if err != nil {
		return nil, err
	}
	record := map[string]interface{}{
		"character_id": "",
		"image_path":   "",
		"image_url":    "",
		"layers_dir":   "",
		"psd_path":     "",
		"model3_json":  model3JSON,
		"output_dir":   filepath.Dir(model3JSON),
		"created_at":   time.Now().Format(time.RFC3339),
	}
	if known, ready := model3RuntimeReady(model3JSON); known {
		record["runtime_ready"] = ready
	}
	enrichLatestGeneration(cfg, record)
	return record, nil
}

// latestRecordRuntimeReady prevents a failed export from becoming the startup
// model merely because latest_generation.json still points at its half-written
// model3.json. Old records without runtime_ready remain compatible.
func latestRecordRuntimeReady(record map[string]interface{}) bool {
	if record == nil || strings.TrimSpace(stringField(record, "model3_json")) == "" {
		return true
	}
	value, ok := record["runtime_ready"].(bool)
	return !ok || value
}

// RecordLatestExport 在成功导出后把模型产物并入最近生成记录。
// 这是「导出 → 预览 / 桌宠」的交接枢纽：预览页自动加载与桌宠部署的
// model_dir 都来自这份记录，导出完成即立即可用。
func RecordLatestExport(cfg *config.Config, model3JSON, outputDir string, runtimeReady bool) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	if cfg == nil || model3JSON == "" {
		return
	}
	record := map[string]interface{}{}
	if data, err := os.ReadFile(latestGenerationPath(cfg)); err == nil {
		_ = json.Unmarshal(data, &record)
	}
	// 先记下这条记录在历史里的身份，再动它。
	identity := exportIdentity(record)
	record["model3_json"] = model3JSON
	record["output_dir"] = outputDir
	record["model_dir"] = filepath.Dir(model3JSON)
	record["model3_url"] = OutputURLFor(cfg, model3JSON)
	record["runtime_ready"] = runtimeReady
	if _, ok := record["created_at"]; !ok {
		record["created_at"] = time.Now().Format(time.RFC3339)
	}
	writeLatestGeneration(cfg, record)
	// 历史条目必须一起改，否则它停在「没有模型」的状态：前端按
	// [layers_dir, model3_json, output_dir, image_path] 算作品 id，两份记录的
	// id 因此不同，左栏同一件作品出现两条（一条带「模型」徽章一条不带），
	// 而 latest 里那份还可能挂着**上一个**作品的 model3 —— 预览/导出就被
	// 标成已完成，点进去却是空作品。实测（2026-10-30 安装包）：
	// /api/generations 报 6 条，左栏显示 7 件作品。
	mergeIntoGenerationHistoryLocked(cfg, identity, map[string]interface{}{
		"model3_json":   model3JSON,
		"output_dir":    outputDir,
		"model_dir":     filepath.Dir(model3JSON),
		"model3_url":    OutputURLFor(cfg, model3JSON),
		"runtime_ready": runtimeReady,
	})
}

func RecordWorkExport(cfg *config.Config, workID, layersDir, model3JSON, outputDir string, runtimeReady bool) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	if cfg == nil || model3JSON == "" || (workID == "" && layersDir == "") {
		return
	}
	workID = ResolveWorkID(cfg, workID, layersDir)
	fields := map[string]interface{}{
		"model3_json":   model3JSON,
		"output_dir":    outputDir,
		"model_dir":     filepath.Dir(model3JSON),
		"model3_url":    OutputURLFor(cfg, model3JSON),
		"runtime_ready": runtimeReady,
	}
	history := readGenerationHistory(cfg)
	for _, item := range history {
		if item == nil || workIDFor(item) != workID {
			continue
		}
		for key, value := range fields {
			item[key] = value
		}
		writeGenerationHistory(cfg, history)
		syncLatestFields(cfg, workID, fields)
		return
	}
	latest := readLatestRecord(cfg)
	if latest == nil {
		return
	}
	if workID != "" {
		if workIDFor(latest) != workID {
			return
		}
	} else if stringField(latest, "layers_dir") != layersDir {
		return
	}
	for key, value := range fields {
		latest[key] = value
	}
	writeLatestGeneration(cfg, latest)
}

// exportIdentity 取一条记录里**不会因导出而变**的字段，用来在历史里找回同一次作品。
//
// 刻意不用 historyEntryKey：导出会把 output_dir / model3_json 从空变成有值，
// 键跟着变，「更新同一条」就退化成「新增一条」。
func exportIdentity(record map[string]interface{}) string {
	for _, field := range []string{"image_path", "layers_dir"} {
		if v, ok := record[field].(string); ok && v != "" {
			return v
		}
	}
	return ""
}

// mergeIntoGenerationHistory 把导出结果就地并进历史里的同一条记录。
// 找不到对应条目时什么都不做（不新增、不猜测），宁可少更新也不要造出第二条。
func mergeIntoGenerationHistory(cfg *config.Config, identity string, fields map[string]interface{}) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	mergeIntoGenerationHistoryLocked(cfg, identity, fields)
}

func mergeIntoGenerationHistoryLocked(cfg *config.Config, identity string, fields map[string]interface{}) {
	if cfg == nil || identity == "" {
		return
	}
	history := readGenerationHistory(cfg)
	for _, item := range history {
		if item == nil {
			continue
		}
		if exportIdentity(item) != identity {
			continue
		}
		for key, value := range fields {
			item[key] = value
		}
		writeGenerationHistory(cfg, history)
		return
	}
}

// ListExportedModels 列出 output 目录下全部已导出的 model3.json（按时间倒序），
// 供预览页的模型选择列表使用。
func ListExportedModels(cfg *config.Config) []map[string]interface{} {
	results := make([]map[string]interface{}, 0, 8)
	trash := generationTrashIndex(cfg)
	_ = filepath.WalkDir(cfg.Output.BaseDir, func(path string, d os.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		name := d.Name()
		if d.IsDir() {
			if strings.HasPrefix(name, ".") || name == "node_modules" {
				return filepath.SkipDir
			}
			return nil
		}
		if !strings.HasSuffix(name, ".model3.json") || trash.containsPath(path) {
			return nil
		}
		entry := map[string]interface{}{
			"model3_json": path,
			"output_dir":  filepath.Dir(path),
			"model3_url":  OutputURLFor(cfg, path),
			"name":        filepath.Base(filepath.Dir(path)),
		}
		if info, err := d.Info(); err == nil {
			entry["mod_time"] = info.ModTime().Format(time.RFC3339)
		}
		results = append(results, entry)
		return nil
	})
	return results
}

// generations_history.json 是工作台左栏「作品」列表的数据源：每次成功生成
// 追加一条，最新的排在最前。latest_generation.json 只保留一条，不足以支撑
// 多作品切换，也不该让「打开软件 → 继续上一件作品」依赖扫描目录的运气。
const (
	generationsHistoryFileName = "generations_history.json"
	// API page size is bounded. Stored projects are retained without a count cap.
	maxGenerationHistory   = 200
	defaultGenerationLimit = 20
)

func generationsHistoryPath(cfg *config.Config) string {
	return filepath.Join(cfg.Output.BaseDir, generationsHistoryFileName)
}

// historyEntryKey 用「这一件作品独有的产物路径」识别同一次作品：分层目录每次生成
// 都新建，是唯一稳定的身份；output_dir 在角色工作流里就是产物根目录（所有作品共用），
// 拿它当键会把历史压成一条。同一作品重生成时分层目录复用 → 替换旧条目而不是堆出一长串。
func historyEntryKey(record map[string]interface{}) string {
	for _, field := range []string{"layers_dir", "output_dir", "image_path"} {
		if v, ok := record[field].(string); ok && v != "" {
			return v
		}
	}
	if id, ok := record["character_id"].(string); ok && id != "" {
		if ts, ok := record["created_at"].(string); ok && ts != "" {
			return id + "@" + ts
		}
	}
	return ""
}

// readGenerationHistory 读取历史；文件缺失或损坏都返回空列表（左栏降级为空，
// 不是接口报错）。写入方会保留损坏文件并报告错误。
func readGenerationHistory(cfg *config.Config) []map[string]interface{} {
	data, err := os.ReadFile(generationsHistoryPath(cfg))
	if err != nil {
		return nil
	}
	var history []map[string]interface{}
	if json.Unmarshal(data, &history) != nil {
		return nil
	}
	return history
}

// appendGenerationHistory 把一条记录插到最前，按 key 去重并保留旧作品。
// 先写临时文件再 rename，避免进程中断留下半截 JSON 把整个历史弄失效。
func appendGenerationHistory(cfg *config.Config, record map[string]interface{}) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	appendGenerationHistoryLocked(cfg, record)
}

func appendGenerationHistoryLocked(cfg *config.Config, record map[string]interface{}) {
	if cfg == nil || record == nil {
		return
	}
	key := historyEntryKey(record)
	history, err := readWorkRecords(generationsHistoryPath(cfg))
	if err != nil {
		log.Printf("[warn] 保留原作品记录，追加失败: %v", err)
		return
	}
	kept := make([]map[string]interface{}, 0, len(history)+1)
	kept = append(kept, record)
	for _, item := range history {
		if key != "" && historyEntryKey(item) == key {
			continue
		}
		kept = append(kept, item)
	}
	writeGenerationHistory(cfg, kept)
}

func writeGenerationHistory(cfg *config.Config, history []map[string]interface{}) {
	if _, err := readWorkRecords(generationsHistoryPath(cfg)); err != nil {
		log.Printf("[warn] 保留损坏的作品记录: %v", err)
		return
	}
	if err := writeWorkRecords(generationsHistoryPath(cfg), history); err != nil {
		log.Printf("[warn] 保存作品记录失败: %v", err)
	}
}

// ListGenerations 返回工作台左栏的作品列表（新的在前）。limit<=0 用默认值，
// 超过上限按上限截断。
func ListGenerations(cfg *config.Config, limit int) []map[string]interface{} {
	if cfg == nil {
		return []map[string]interface{}{}
	}
	if limit <= 0 {
		limit = defaultGenerationLimit
	}
	if limit > maxGenerationHistory {
		limit = maxGenerationHistory
	}
	history := readGenerationHistory(cfg)
	if len(history) > limit {
		history = history[:limit]
	}
	alive := history[:0]
	for _, record := range history {
		if record == nil {
			continue
		}
		// 指向已被删除产物的记录不再列出：缩略图必然 404、整条也点不开。
		// 开发期清理 output/ 或用户自己删图片之后，界面应该像一台新软件，
		// 而不是排着一列坏掉的旧作品。
		if path := stringField(record, "image_path"); path != "" {
			if _, err := os.Stat(path); err != nil {
				continue
			}
		}
		enrichLatestGeneration(cfg, record)
		if url := outputURLForPath(cfg, stringField(record, "image_path"), stringField(record, "image_url")); url != "" {
			record["image_url"] = url
		}
		alive = append(alive, record)
	}
	return alive
}

// ListGenerationsPage 在存活过滤后的作品列表上做分页（新的在前）。
// limit 规则与 ListGenerations 一致（<=0 用默认值，超过封顶按封顶）；
// offset<0 按 0 处理，越界返回空列表。与 ListGenerations 的「先截断再过滤」
// 不同，分页必须先把坏产物剔除再切页，否则 offset 会随删除记录漂移。
func ListGenerationsPage(cfg *config.Config, limit, offset int) []map[string]interface{} {
	if cfg == nil {
		return []map[string]interface{}{}
	}
	if limit <= 0 {
		limit = defaultGenerationLimit
	}
	if limit > maxGenerationHistory {
		limit = maxGenerationHistory
	}
	if offset < 0 {
		offset = 0
	}
	history := readGenerationHistory(cfg)
	alive := make([]map[string]interface{}, 0, len(history))
	for _, record := range history {
		if record == nil {
			continue
		}
		if path := stringField(record, "image_path"); path != "" {
			if _, err := os.Stat(path); err != nil {
				continue
			}
		}
		enrichLatestGeneration(cfg, record)
		if url := outputURLForPath(cfg, stringField(record, "image_path"), stringField(record, "image_url")); url != "" {
			record["image_url"] = url
		}
		alive = append(alive, record)
	}
	if offset >= len(alive) {
		return []map[string]interface{}{}
	}
	alive = alive[offset:]
	if len(alive) > limit {
		alive = alive[:limit]
	}
	return alive
}

func stringField(record map[string]interface{}, field string) string {
	v, _ := record[field].(string)
	return v
}

// recordFilesExist 判断记录引用的产物是否还在盘上。
// 只校验非空字段：老记录可能没有 model3_json（还没导出过），那不是"文件被删"。
func recordFilesExist(record map[string]interface{}) bool {
	for _, field := range []string{"image_path", "model3_json"} {
		path := stringField(record, field)
		if path == "" {
			continue
		}
		if _, err := os.Stat(path); err != nil {
			return false
		}
	}
	return true
}

// findNewestModel3 递归查找 output 目录下 mtime 最新的 *.model3.json。
func findNewestModel3(baseDir string) (string, error) {
	cfg := &config.Config{}
	cfg.Output.BaseDir = baseDir
	return findNewestModel3OutsideTrash(baseDir, generationTrashIndex(cfg))
}

type generationTrash struct {
	ids   map[string]bool
	paths []string
}

func generationTrashIndex(cfg *config.Config) generationTrash {
	index := generationTrash{ids: make(map[string]bool)}
	for _, record := range readTrash(cfg) {
		if record == nil {
			continue
		}
		if id := workIDFor(record); id != "" {
			index.ids[id] = true
		}
		for _, path := range ownershipPaths(record) {
			if abs, err := filepath.Abs(path); err == nil {
				index.paths = append(index.paths, abs)
			}
		}
	}
	return index
}

func (trash generationTrash) containsPath(path string) bool {
	if path == "" {
		return false
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		return false
	}
	for _, claimed := range trash.paths {
		if abs == claimed || isInside(abs, claimed) {
			return true
		}
	}
	return false
}

func (trash generationTrash) containsRecord(record map[string]interface{}) bool {
	if trash.ids[workIDFor(record)] {
		return true
	}
	for _, path := range ownershipPaths(record) {
		if trash.containsPath(path) {
			return true
		}
	}
	return false
}

func findNewestModel3OutsideTrash(baseDir string, trash generationTrash) (string, error) {
	var newest string
	var newestMod time.Time
	err := filepath.WalkDir(baseDir, func(path string, d os.DirEntry, err error) error {
		if err != nil {
			return nil // 跳过不可读条目，不让单个损坏目录拖垮扫描
		}
		name := d.Name()
		if d.IsDir() {
			if strings.HasPrefix(name, ".") || name == "node_modules" {
				return filepath.SkipDir
			}
			return nil
		}
		if !strings.HasSuffix(name, ".model3.json") || trash.containsPath(path) {
			return nil
		}
		// 导出失败时 moc3/model3 文件可能已经落盘，但 build_meta.json 会明确
		// 写出 runtime_ready=false。最近作品只应回退到可部署产物，不能把刚失败
		// 的半成品当成工作台首屏模型。没有 build_meta 或旧格式没有该字段时保留
		// 兼容行为。
		if known, ready := model3RuntimeReady(path); known && !ready {
			return nil
		}
		if info, err := d.Info(); err == nil && info.ModTime().After(newestMod) {
			newestMod = info.ModTime()
			newest = path
		}
		return nil
	})
	if err != nil {
		return "", fmt.Errorf("扫描产物目录失败: %v", err)
	}
	if newest == "" {
		return "", fmt.Errorf("尚未有任何生成记录或可用的 Live2D 模型")
	}
	return newest, nil
}

// model3RuntimeReady 读取模型目录的官方内核验收结论。
// 返回 known=false 表示旧产物没有可用的 build_meta 证据，应继续按文件扫描。
func model3RuntimeReady(model3Path string) (known bool, ready bool) {
	metaPath := filepath.Join(filepath.Dir(model3Path), "build_meta.json")
	data, err := os.ReadFile(metaPath)
	if err != nil {
		return false, true
	}
	var meta struct {
		Moc3 map[string]interface{} `json:"moc3"`
	}
	if json.Unmarshal(data, &meta) != nil || meta.Moc3 == nil {
		return false, true
	}
	value, ok := meta.Moc3["runtime_ready"].(bool)
	if !ok {
		return false, true
	}
	return true, value
}

// ======================================================================
// 作品与多模型：id / 名称 / 分类 / 一个作品多个模型
// ======================================================================

// newWorkID 生成新作品的稳定 id。旧记录没有 id，按产物路径哈希推导（见 workIDFor），
// 因此改名、加模型都能落到同一条记录上。
func newWorkID() string {
	return fmt.Sprintf("w_%d", time.Now().UnixNano())
}

// workIDFor 返回记录的作品 id（不写回）。没有 id 的旧记录按身份字段做确定性哈希，
// 保证多次读取、前后端之间拿到的是同一个值。
func workIDFor(record map[string]interface{}) string {
	if record == nil {
		return ""
	}
	if id := stringField(record, "id"); id != "" {
		return id
	}
	key := historyEntryKey(record)
	if key == "" {
		key = stringField(record, "created_at")
	}
	if key == "" {
		return ""
	}
	sum := sha1.Sum([]byte(key))
	return "w_" + hex.EncodeToString(sum[:])[:12]
}

// ensureWorkIdentity 补齐 id / 名称 / 分类 / 模型列表，让老记录也能被前端统一消费。
func ensureWorkIdentity(cfg *config.Config, record map[string]interface{}) {
	if record == nil {
		return
	}
	if id := workIDFor(record); id != "" {
		record["id"] = id
	}
	if _, ok := record["name"]; !ok {
		record["name"] = ""
	}
	if _, ok := record["category"]; !ok {
		record["category"] = ""
	}
	record["models"] = workModels(cfg, record)
}

// workModels 归一化模型列表。旧记录只有顶层 model3_json，补一条「默认模型」，
// 这样"多模型"上线前导出的作品也能在模型库里正常显示。
func workModels(cfg *config.Config, record map[string]interface{}) []map[string]interface{} {
	list := make([]map[string]interface{}, 0, 2)
	switch raw := record["models"].(type) {
	case []map[string]interface{}:
		list = append(list, raw...)
	case []interface{}:
		for _, item := range raw {
			if entry, ok := item.(map[string]interface{}); ok {
				list = append(list, entry)
			}
		}
	}
	if len(list) == 0 {
		if model3 := stringField(record, "model3_json"); model3 != "" {
			list = append(list, map[string]interface{}{
				"id":            "m_default",
				"name":          "默认模型",
				"model3_json":   model3,
				"model3_url":    OutputURLFor(cfg, model3),
				"model_dir":     filepath.Dir(model3),
				"created_at":    stringField(record, "created_at"),
				"runtime_ready": record["runtime_ready"],
			})
		}
	}
	return list
}

func readLatestRecord(cfg *config.Config) map[string]interface{} {
	data, err := os.ReadFile(latestGenerationPath(cfg))
	if err != nil {
		return nil
	}
	var record map[string]interface{}
	if json.Unmarshal(data, &record) != nil {
		return nil
	}
	return record
}

// syncLatestFields 当 latest_generation.json 指向同一个作品时，把字段同步过去，
// 避免左栏（历史）与预览/桌宠（latest）各说各话。
func syncLatestFields(cfg *config.Config, workID string, fields map[string]interface{}) {
	latest := readLatestRecord(cfg)
	if latest == nil || workIDFor(latest) != workID {
		return
	}
	for key, value := range fields {
		latest[key] = value
	}
	writeLatestGeneration(cfg, latest)
}

// UpdateGenerationMeta 修改作品名称 / 分类。指针为 nil 表示该字段不动，
// 空串是合法值（清空分类）。返回更新后的完整记录。
func UpdateGenerationMeta(cfg *config.Config, id string, name, category *string) (map[string]interface{}, error) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	if cfg == nil {
		return nil, fmt.Errorf("服务未就绪")
	}
	if id == "" {
		return nil, fmt.Errorf("缺少作品 id")
	}
	history, err := readWorkRecords(generationsHistoryPath(cfg))
	if err != nil {
		return nil, err
	}
	for _, item := range history {
		if item == nil || workIDFor(item) != id {
			continue
		}
		item["id"] = id
		if name != nil {
			item["name"] = strings.TrimSpace(*name)
		}
		if category != nil {
			item["category"] = strings.TrimSpace(*category)
		}
		item["updated_at"] = time.Now().Format(time.RFC3339)
		if err := writeWorkRecords(generationsHistoryPath(cfg), history); err != nil {
			return nil, err
		}
		syncLatestFields(cfg, id, map[string]interface{}{
			"name":     item["name"],
			"category": item["category"],
		})
		enrichLatestGeneration(cfg, item)
		return item, nil
	}
	return nil, fmt.Errorf("作品不存在或已被清理")
}

// ResolveWorkID 接受前端传来的作品 id：先按 id 精确匹配；匹配不到（本地刚生成、
// id 还是按产物路径推导的临时值）时退回到 layers_dir 反查，保证导出模型挂得上。
func ResolveWorkID(cfg *config.Config, id, layersDir string) string {
	if cfg == nil {
		return id
	}
	history := readGenerationHistory(cfg)
	for _, item := range history {
		if item != nil && id != "" && workIDFor(item) == id {
			return id
		}
	}
	if layersDir != "" {
		for _, item := range history {
			if item != nil && stringField(item, "layers_dir") == layersDir {
				return workIDFor(item)
			}
		}
	}
	return id
}

// AppendWorkModel 把一次成功导出的模型挂到作品下。同一模型（按 id 或 model3 路径）
// 重复导出时原地替换，不会堆出多份。
func AppendWorkModel(cfg *config.Config, workID string, entry map[string]interface{}) {
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	if cfg == nil || workID == "" || entry == nil {
		return
	}
	history := readGenerationHistory(cfg)
	for _, item := range history {
		if item == nil || workIDFor(item) != workID {
			continue
		}
		item["id"] = workID
		list := workModels(cfg, item)
		replaced := false
		for i, existing := range list {
			sameID := stringField(existing, "id") != "" && stringField(existing, "id") == stringField(entry, "id")
			samePath := stringField(existing, "model3_json") != "" &&
				stringField(existing, "model3_json") == stringField(entry, "model3_json")
			if sameID || samePath {
				list[i] = entry
				replaced = true
				break
			}
		}
		if !replaced {
			list = append(list, entry)
		}
		item["models"] = list
		// 顶层字段始终指向"最新导出的模型"，预览/桌宠/打包继续按老契约读取。
		for _, key := range []string{"model3_json", "model3_url", "model_dir", "runtime_ready"} {
			item[key] = entry[key]
		}
		item["updated_at"] = time.Now().Format(time.RFC3339)
		writeGenerationHistory(cfg, history)
		syncLatestFields(cfg, workID, map[string]interface{}{
			"model3_json":   item["model3_json"],
			"model3_url":    item["model3_url"],
			"model_dir":     item["model_dir"],
			"runtime_ready": item["runtime_ready"],
		})
		return
	}
}

// RecordUploadedWork 登记一份"已有图片"的作品：不经过生成阶段，直接从分层开始。
// 名字只是给用户区分用的，允许为空（前端会回退显示提示词摘要）。
func RecordUploadedWork(cfg *config.Config, imagePath, imageURL, name, category string) (map[string]interface{}, error) {
	if cfg == nil {
		return nil, fmt.Errorf("服务未就绪")
	}
	if imagePath == "" {
		return nil, fmt.Errorf("缺少图片路径")
	}
	// image_path 来自请求体，若不加约束，本机任意进程可借登记接口探测
	// 文件系统（os.Stat 的存在性差异）并向 generations.json 投毒任意绝对
	// 路径。上传产物本就落在 output 目录内，这里限定其必须在输出根内。
	if err := validateWithinBase(imagePath, cfg.Output.BaseDir, "图片路径"); err != nil {
		return nil, err
	}
	if _, err := os.Stat(imagePath); err != nil {
		return nil, fmt.Errorf("图片不存在：%s", imagePath)
	}
	record := map[string]interface{}{
		"id":           newWorkID(),
		"character_id": "",
		"image_path":   imagePath,
		"image_url":    outputURLForPath(cfg, imagePath, imageURL),
		"layers_dir":   "",
		"psd_path":     "",
		"model3_json":  "",
		"output_dir":   "",
		"width":        0,
		"height":       0,
		"prompt":       "",
		"name":         strings.TrimSpace(name),
		"category":     strings.TrimSpace(category),
		"source":       "upload",
		"created_at":   time.Now().Format(time.RFC3339),
	}
	// 同一张图已经登记过（可能已经分层/建模）就复用原记录，
	// 不能因为再次导入把 layers/models 覆盖掉。
	key := historyEntryKey(record)
	for _, item := range readGenerationHistory(cfg) {
		if item != nil && key != "" && historyEntryKey(item) == key {
			enrichLatestGeneration(cfg, item)
			return item, nil
		}
	}
	appendGenerationHistory(cfg, record)
	enrichLatestGeneration(cfg, record)
	return record, nil
}

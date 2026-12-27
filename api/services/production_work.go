package services

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
)

// WorkbenchCopy preserves immutable production checkpoints. Existing manual
// edits are reused when the same checkpoint is opened again.
func (q *ProductionQueue) WorkbenchCopy(id string) (map[string]interface{}, error) {
	q.mu.Lock()
	defer q.mu.Unlock()
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	job := q.jobs[id]
	if job == nil {
		return nil, ErrProductionNotFound
	}
	layers, analysis := job.Checkpoints["layers"], job.Checkpoints["analysis"]
	if layers == nil || analysis == nil {
		return nil, errors.New("请等待图层阶段完成")
	}
	digest := sha256.New()
	fmt.Fprintln(digest, "workbench-copy-v2")
	for _, stage := range []string{"analysis", "layers", "rig"} {
		if cp := job.Checkpoints[stage]; cp != nil {
			if err := q.verifyCheckpoint(job, cp); err != nil {
				return nil, err
			}
			for _, a := range cp.Artifacts {
				fmt.Fprintln(digest, a.Path, a.SHA256)
			}
		}
	}
	workID := "w_prod_" + hex.EncodeToString(digest.Sum(nil))[:24]
	history, err := readWorkRecords(generationsHistoryPath(q.cfg))
	if err != nil {
		return nil, err
	}
	for _, record := range history {
		if workIDFor(record) == workID {
			enrichLatestGeneration(q.cfg, record)
			return record, nil
		}
	}
	trash, err := readWorkRecords(generationsTrashPath(q.cfg))
	if err != nil {
		return nil, err
	}
	for _, record := range trash {
		if workIDFor(record) == workID {
			return nil, errors.New("这个生产版本已移入回收站，请先恢复作品")
		}
	}
	workspace, err := os.MkdirTemp(q.cfg.Output.BaseDir, "production-work_")
	if err != nil {
		return nil, err
	}
	complete := false
	defer func() {
		if !complete {
			_ = os.RemoveAll(workspace)
		}
	}()
	copyFile := func(source, target string) error {
		if err := os.MkdirAll(filepath.Dir(target), 0700); err != nil {
			return err
		}
		in, err := os.Open(source)
		if err != nil {
			return err
		}
		defer in.Close()
		out, err := os.OpenFile(target, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			return err
		}
		_, writeErr := io.Copy(out, in)
		closeErr := out.Close()
		if writeErr != nil {
			return writeErr
		}
		return closeErr
	}
	resolve := func(cp *ProductionStageResult, key string) (string, error) {
		relative, _ := cp.Data[key].(string)
		if relative == "" {
			return "", errors.New("生产检查点缺少必要路径")
		}
		for _, a := range cp.Artifacts {
			if a.Path == relative {
				return ownedProductionPath(filepath.Join(q.dir, id), relative)
			}
		}
		return "", errors.New("路径未出现在已提交产物中")
	}
	source, err := resolve(analysis, "source")
	if err != nil {
		return nil, err
	}
	imagePath := filepath.Join(workspace, "source.png")
	if err = copyFile(source, imagePath); err != nil {
		return nil, err
	}
	relocations := [][2]string{{source, imagePath}}
	jsonCopies := []string{}
	record := map[string]interface{}{"id": workID, "production_job": id, "source": "production",
		"name": job.Name, "category": "", "image_path": imagePath, "image_url": OutputURLFor(q.cfg, imagePath),
		"width": analysis.Data["width"], "height": analysis.Data["height"], "created_at": job.CreatedAt,
		"qualified": false, "incomplete": true, "incomplete_reason": "生产候选版本，动态质量与外部宿主仍需验收"}
	for _, spec := range []struct{ stage, key, folder string }{{"layers", "manifest", "layers"}, {"rig", "model3", "model"}} {
		cp := job.Checkpoints[spec.stage]
		if cp == nil {
			continue
		}
		main, err := resolve(cp, spec.key)
		if err != nil {
			return nil, err
		}
		base := filepath.Dir(main)
		relocations = append(relocations, [2]string{base, filepath.Join(workspace, spec.folder)})
		for _, artifact := range cp.Artifacts {
			path, err := ownedProductionPath(filepath.Join(q.dir, id), artifact.Path)
			if err != nil {
				return nil, err
			}
			relative, err := filepath.Rel(base, path)
			if err != nil || relative == ".." || strings.HasPrefix(relative, ".."+string(filepath.Separator)) {
				return nil, errors.New("生产产物目录关系不正确")
			}
			if err = copyFile(path, filepath.Join(workspace, spec.folder, relative)); err != nil {
				return nil, err
			}
			if strings.HasSuffix(strings.ToLower(relative), ".json") {
				jsonCopies = append(jsonCopies, filepath.Join(workspace, spec.folder, relative))
			}
		}
		if spec.stage == "layers" {
			record["layers_dir"] = filepath.Join(workspace, "layers")
			if psd, err := resolve(cp, "psd"); err == nil {
				record["psd_path"] = filepath.Join(workspace, "layers", filepath.Base(psd))
			}
		} else {
			record["model3_json"] = filepath.Join(workspace, "model", filepath.Base(main))
			record["output_dir"] = filepath.Join(workspace, "model")
			record["runtime_ready"] = cp.Data["runtime_ready"] == true
		}
	}
	for _, path := range jsonCopies {
		if err = relocateProductionJSON(path, relocations); err != nil {
			return nil, err
		}
	}
	history = append([]map[string]interface{}{record}, history...)
	if err = writeWorkRecords(generationsHistoryPath(q.cfg), history); err != nil {
		return nil, err
	}
	complete = true
	enrichLatestGeneration(q.cfg, record)
	return record, nil
}

func relocateProductionJSON(path string, relocations [][2]string) error {
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	var value interface{}
	if err = json.Unmarshal(data, &value); err != nil {
		return err
	}
	var relocate func(interface{}) interface{}
	relocate = func(value interface{}) interface{} {
		switch item := value.(type) {
		case string:
			if !filepath.IsAbs(item) {
				return item
			}
			for _, mapping := range relocations {
				relative, err := filepath.Rel(mapping[0], item)
				if err == nil && relative != ".." && !strings.HasPrefix(relative, ".."+string(filepath.Separator)) {
					return filepath.Join(mapping[1], relative)
				}
			}
		case []interface{}:
			for i, child := range item {
				item[i] = relocate(child)
			}
		case map[string]interface{}:
			for key, child := range item {
				item[key] = relocate(child)
			}
		}
		return value
	}
	data, err = json.MarshalIndent(relocate(value), "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(path, data, 0600)
}

package services

import (
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"
)

// AdoptManualLayers snapshots a saved workbench version before rerunning the
// downstream pipeline. User edits and every earlier attempt remain untouched.
func (q *ProductionQueue) AdoptManualLayers(id, workID, expectedDir string) (*ProductionJob, error) {
	q.mu.Lock()
	defer q.mu.Unlock()
	workRecordsMu.Lock()
	defer workRecordsMu.Unlock()
	job := q.jobs[id]
	if job == nil {
		return nil, ErrProductionNotFound
	}
	if q.closed || job.Status == "queued" || job.Status == "running" || q.active[id] != nil {
		return nil, fmt.Errorf("%w，请先暂停任务并等待当前阶段停止", ErrProductionState)
	}
	if job.Checkpoints["analysis"] == nil {
		return nil, errors.New("请先完成输入检查")
	}
	history, err := readWorkRecords(generationsHistoryPath(q.cfg))
	if err != nil {
		return nil, err
	}
	var record map[string]interface{}
	for _, item := range history {
		if item != nil && workIDFor(item) == workID && stringField(item, "production_job") == id {
			record = item
			break
		}
	}
	if record == nil {
		return nil, errors.New("找不到这个任务对应的工作台作品")
	}
	dir := stringField(record, "layers_dir")
	if expectedDir == "" || filepath.Clean(dir) != filepath.Clean(expectedDir) {
		return nil, errors.New("工作台版本已变化，请刷新后重新提交")
	}
	index, err := ListLayers(q.cfg, dir)
	if err != nil {
		return nil, err
	}
	if index.LayerCount < 1 || index.LayerCount > 128 {
		return nil, errors.New("手工版本图层数量必须为 1..128")
	}
	root := filepath.Join(q.dir, id)
	snapshot, err := os.MkdirTemp(root, "manual-input-")
	if err != nil {
		return nil, err
	}
	committed := false
	defer func() {
		if !committed {
			_ = os.RemoveAll(snapshot)
		}
	}()
	names := []string{"layer_guide.json", "layer_edits.json", "previous-layer-manifest.json", "previous-joints.json", "layer_manifest.json", "joints.json"}
	for _, layer := range index.Layers {
		if layer.Name == "" || filepath.Base(layer.Name) != layer.Name || layer.Name == "." || layer.Name == ".." {
			return nil, errors.New("手工版本含有非法图层名称")
		}
		names = append(names, layer.Name+".png")
	}
	artifacts := []ProductionArtifact{}
	var total int64
	for _, name := range names {
		source := filepath.Join(dir, name)
		info, err := os.Lstat(source)
		if os.IsNotExist(err) && filepath.Ext(name) == ".json" {
			continue
		}
		if err != nil {
			return nil, err
		}
		if !info.Mode().IsRegular() || info.Size() > 64<<20 {
			return nil, errors.New("手工快照只接受 64 MiB 以内的普通文件")
		}
		total += info.Size()
		if total > 512<<20 {
			return nil, errors.New("手工快照总大小超过 512 MiB")
		}
		in, err := os.Open(source)
		if err != nil {
			return nil, err
		}
		target := filepath.Join(snapshot, name)
		out, err := os.OpenFile(target, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			in.Close()
			return nil, err
		}
		_, copyErr := io.Copy(out, io.LimitReader(in, (64<<20)+1))
		in.Close()
		syncErr, closeErr := out.Sync(), out.Close()
		if copyErr != nil || syncErr != nil || closeErr != nil {
			return nil, errors.Join(copyErr, syncErr, closeErr)
		}
		copied, err := os.Stat(target)
		if err != nil || copied.Size() != info.Size() {
			return nil, errors.New("复制期间图层发生变化，请重试")
		}
		hash, err := productionHash(target)
		if err != nil {
			return nil, err
		}
		relative, _ := filepath.Rel(root, target)
		artifacts = append(artifacts, ProductionArtifact{Path: filepath.ToSlash(relative), Size: copied.Size(), SHA256: hash})
	}
	before := cloneProductionJob(job)
	relative, _ := filepath.Rel(root, snapshot)
	job.ManualInput = filepath.ToSlash(relative)
	job.ManualArtifacts = artifacts
	job.ManualWorkID = workID
	for _, stage := range ProductionStages[1:] {
		delete(job.Checkpoints, stage)
	}
	job.Status, job.Stage, job.Progress = "queued", "layers", 20
	job.Error, job.Qualified = "", false
	job.Revision++
	job.UpdatedAt = time.Now().UTC()
	if err = q.save(job); err != nil {
		q.jobs[id] = before
		return nil, err
	}
	committed = true
	q.notify()
	return cloneProductionJob(job), nil
}

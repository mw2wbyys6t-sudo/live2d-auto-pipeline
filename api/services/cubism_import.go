package services

import (
	"context"
	"errors"
	"fmt"
	"io"
	"mime/multipart"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const maxCubismArchive = 128 << 20

const bridgeCubismImportScript = `
import json, sys
from drivers.live2d_runtime.import_package import import_package
params = json.loads(open(sys.argv[1], encoding="utf-8").read())
try:
    result = import_package(params["archive"], params["destination"])
    print(json.dumps({"ok": True, **result}, ensure_ascii=False))
except Exception as error:
    print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
`

// ImportCubismArchive always creates a new, application-owned package. Source
// files and previously imported models are never overwritten.
func (pb *PythonBridge) ImportCubismArchive(ctx context.Context, upload *multipart.FileHeader) (map[string]interface{}, error) {
	if upload == nil || !strings.EqualFold(filepath.Ext(upload.Filename), ".zip") || upload.Size <= 0 || upload.Size > maxCubismArchive {
		return nil, errors.New("请选择不超过 128 MiB 的 Live2D 模型 ZIP")
	}
	base := filepath.Join(pb.cfg.Output.BaseDir, "model-imports")
	if err := os.MkdirAll(base, 0755); err != nil {
		return nil, err
	}
	dir, err := os.MkdirTemp(base, "import-")
	if err != nil {
		return nil, err
	}
	committed := false
	defer func() {
		if !committed {
			_ = os.RemoveAll(dir)
		}
	}()
	source, err := upload.Open()
	if err != nil {
		return nil, err
	}
	defer source.Close()
	archive := filepath.Join(dir, "source.zip")
	file, err := os.OpenFile(archive, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return nil, err
	}
	size, copyErr := io.Copy(file, io.LimitReader(source, maxCubismArchive+1))
	closeErr := file.Close()
	if copyErr != nil {
		return nil, copyErr
	}
	if closeErr != nil {
		return nil, closeErr
	}
	if size <= 0 || size > maxCubismArchive {
		return nil, errors.New("模型 ZIP 大小超过限制")
	}
	response, err := pb.runBridgeTask(ctx, bridgeCubismImportScript, map[string]interface{}{"archive": archive, "destination": dir}, 5*time.Minute)
	if err != nil {
		return nil, err
	}
	result, ok := response["result"].(map[string]interface{})
	if !ok {
		return nil, errors.New("模型包导入未返回有效结果")
	}
	if valid, _ := result["ok"].(bool); !valid {
		message, _ := result["error"].(string)
		return nil, fmt.Errorf("模型包导入失败。%s", message)
	}
	models, ok := result["models"].([]interface{})
	if !ok || len(models) == 0 || len(models) > 16 {
		return nil, errors.New("模型包中未找到可用模型")
	}
	records := make([]map[string]interface{}, 0, len(models))
	for _, raw := range models {
		model, ok := raw.(map[string]interface{})
		if !ok {
			return nil, errors.New("模型描述无效")
		}
		rel, _ := model["manifest"].(string)
		manifest, err := ownedProductionPath(filepath.Join(dir, "package"), rel)
		if err != nil || !strings.HasSuffix(manifest, ".model3.json") {
			return nil, errors.New("模型包路径无效")
		}
		name, _ := model["name"].(string)
		id := newWorkID()
		model["work_id"] = id
		model["model3_json"] = manifest
		model["model3_url"] = OutputURLFor(pb.cfg, manifest)
		model["output_dir"] = filepath.Dir(manifest)
		record := map[string]interface{}{
			"id": id, "name": name, "character_id": name, "created_at": time.Now().UTC().Format(time.RFC3339Nano),
			"model3_json": manifest, "model3_url": model["model3_url"], "model_dir": filepath.Dir(manifest),
			"output_dir": filepath.Dir(manifest), "runtime_ready": false, "qualified": false, "review_required": true,
			"imported_model": true, "source_archive": archive, "source_sha256": result["source_sha256"],
			"core_consistency": model["core_consistency"], "validation_scope": result["validation_scope"],
		}
		records = append(records, record)
	}
	workRecordsMu.Lock()
	history, err := readWorkRecords(generationsHistoryPath(pb.cfg))
	if err == nil {
		err = writeWorkRecords(generationsHistoryPath(pb.cfg), append(records, history...))
	}
	workRecordsMu.Unlock()
	if err != nil {
		return nil, fmt.Errorf("模型已解析，保存作品记录失败，原有作品保持不变。%w", err)
	}
	committed = true
	result["source_url"] = OutputURLFor(pb.cfg, archive)
	return result, nil
}

package services

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestProductionCopyRelocatesNestedMetadata(t *testing.T) {
	base := t.TempDir()
	old := filepath.Join(base, "original")
	next := filepath.Join(base, "copy")
	path := filepath.Join(base, "guide.json")
	data, _ := json.Marshal(map[string]interface{}{"layers": []interface{}{map[string]interface{}{"path": filepath.Join(old, "face.png")}}, "untouched": filepath.Join(base, "user-project"), "relative": "textures/atlas.png"})
	os.WriteFile(path, data, 0600)
	if err := relocateProductionJSON(path, [][2]string{{old, next}}); err != nil {
		t.Fatal(err)
	}
	data, _ = os.ReadFile(path)
	var result map[string]interface{}
	json.Unmarshal(data, &result)
	actual := result["layers"].([]interface{})[0].(map[string]interface{})["path"]
	if actual != filepath.Join(next, "face.png") || result["relative"] != "textures/atlas.png" || result["untouched"] != filepath.Join(base, "user-project") {
		t.Fatal(string(data))
	}
}

func workCopyRunner(ctx context.Context, params map[string]interface{}) (*ProductionStageResult, error) {
	stage := params["stage"].(string)
	root := params["job_root"].(string)
	output := params["output"].(string)
	files := map[string]string{"result.txt": "ok"}
	data := map[string]interface{}{"state": "review_required"}
	switch stage {
	case "analysis":
		files = map[string]string{"source.png": "original"}
		data = map[string]interface{}{"source": output + "/source.png", "width": 64, "height": 96}
	case "layers":
		files = map[string]string{"layer_manifest.json": "{}", "face.png": "face", "masks/face.source.png": "mask", "character.psd": "psd"}
		data = map[string]interface{}{"manifest": output + "/layer_manifest.json", "psd": output + "/character.psd"}
	case "rig":
		files = map[string]string{"Character.model3.json": "{}", "texture.png": "texture"}
		data = map[string]interface{}{"model3": output + "/Character.model3.json", "runtime_ready": true}
	}
	result := &ProductionStageResult{Stage: stage, Data: data}
	for name, content := range files {
		relative := output + "/" + name
		path := filepath.Join(root, filepath.FromSlash(relative))
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			return nil, err
		}
		if err := os.WriteFile(path, []byte(content), 0600); err != nil {
			return nil, err
		}
		hash, err := productionHash(path)
		if err != nil {
			return nil, err
		}
		result.Artifacts = append(result.Artifacts, ProductionArtifact{Path: relative, Size: int64(len(content)), SHA256: hash})
	}
	return result, nil
}

func TestProductionWorkbenchCopyPreservesCheckpointsAndEdits(t *testing.T) {
	cfg, source := productionFixture(t)
	q, err := NewProductionQueue(cfg, workCopyRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, err := q.Enqueue(source, ProductionOptions{})
	if err != nil {
		t.Fatal(err)
	}
	job = waitProduction(t, q, job.ID, "review_required")
	record, err := q.WorkbenchCopy(job.ID)
	if err != nil {
		t.Fatal(err)
	}
	dir := record["layers_dir"].(string)
	if err = os.WriteFile(filepath.Join(dir, "face.png"), []byte("manual edit"), 0600); err != nil {
		t.Fatal(err)
	}
	again, err := q.WorkbenchCopy(job.ID)
	if err != nil {
		t.Fatal(err)
	}
	if again["id"] != record["id"] || again["layers_dir"] != dir {
		t.Fatal("existing edits were replaced")
	}
	data, _ := os.ReadFile(filepath.Join(dir, "face.png"))
	if string(data) != "manual edit" {
		t.Fatal("lost manual edit")
	}
	for _, cp := range job.Checkpoints {
		if err = q.verifyCheckpoint(job, cp); err != nil {
			t.Fatal(err)
		}
	}
	if _, err = os.Stat(filepath.Join(dir, "masks", "face.source.png")); err != nil {
		t.Fatal(err)
	}
	if record["qualified"] != false || record["incomplete"] != true {
		t.Fatal("candidate became qualified")
	}
}

func TestProductionWorkbenchDoesNotOverwriteCorruptHistory(t *testing.T) {
	cfg, source := productionFixture(t)
	q, err := NewProductionQueue(cfg, workCopyRunner)
	if err != nil {
		t.Fatal(err)
	}
	defer q.Close()
	job, err := q.Enqueue(source, ProductionOptions{})
	if err != nil {
		t.Fatal(err)
	}
	waitProduction(t, q, job.ID, "review_required")
	path := generationsHistoryPath(cfg)
	os.WriteFile(path, []byte("damaged evidence"), 0600)
	if _, err = q.WorkbenchCopy(job.ID); err == nil {
		t.Fatal("corrupt history must be preserved")
	}
	data, _ := os.ReadFile(path)
	if string(data) != "damaged evidence" {
		t.Fatal("history overwritten")
	}
}

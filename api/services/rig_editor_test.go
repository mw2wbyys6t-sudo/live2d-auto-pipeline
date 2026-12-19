package services

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestRigEditorSnapshotSurvivesAutomaticRebind(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "model")
	os.MkdirAll(dir, 0755)
	manifest := `{"Version":3,"FileReferences":{"Bindings":"model.bindings.json","Textures":["texture.png"],"Moc":"old.moc3"}}`
	binding := json.RawMessage(`{"version":1,"canvas":{"width":100,"height":100},"meshes":[{"id":"face","vertices":[0,0,10,0,0,10],"uvs":[0,0,1,0,0,1],"indices":[0,1,2],"deformer":""}],"deformers":[]}`)
	os.WriteFile(filepath.Join(dir, "model.model3.json"), []byte(manifest), 0644)
	os.WriteFile(filepath.Join(dir, "model.bindings.json"), binding, 0644)
	os.WriteFile(filepath.Join(dir, "texture.png"), []byte("texture"), 0644)
	if err := validateRigDocument(binding); err != nil {
		t.Fatalf("binding: %v", err)
	}
	svc := NewRigEditorService(root)
	first, err := svc.Load("/output/model/model.model3.json")
	if err != nil {
		t.Fatal(err)
	}
	saved, err := svc.Save(first.SourceURL, binding)
	if err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(dir, "model.bindings.json"), []byte(`{}`), 0644)
	loaded, err := svc.Load(first.SourceURL)
	if err != nil {
		t.Fatal(err)
	}
	var loadedDoc, savedDoc interface{}
	json.Unmarshal(loaded.Document, &loadedDoc)
	json.Unmarshal(saved.Document, &savedDoc)
	loadedJSON, _ := json.Marshal(loadedDoc)
	savedJSON, _ := json.Marshal(savedDoc)
	if loaded.ModelURL != saved.ModelURL || string(loadedJSON) != string(savedJSON) {
		t.Fatal("manual snapshot overwritten")
	}
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(saved.ModelURL[len("/output/"):]))); err != nil {
		t.Fatal(err)
	}
	if _, err := svc.Load("/output/../secret.model3.json"); err == nil {
		t.Fatal("traversal accepted")
	}
}

func TestRigEditorRealArtifact(t *testing.T) {
	root := os.Getenv("RIG_EDITOR_ACCEPTANCE_ROOT")
	if root == "" {
		t.Skip("real model acceptance not requested")
	}
	svc := NewRigEditorService(root)
	state, err := svc.Load("/output/rigged_1795247787/generated_character.model3.json")
	if err != nil {
		t.Fatal(err)
	}
	var doc map[string]interface{}
	if err = json.Unmarshal(state.Document, &doc); err != nil {
		t.Fatal(err)
	}
	meshes := doc["meshes"].([]interface{})
	vertices := meshes[0].(map[string]interface{})["vertices"].([]interface{})
	vertices[0] = vertices[0].(float64) + 1
	raw, _ := json.Marshal(doc)
	saved, err := svc.Save(state.SourceURL, raw)
	if err != nil {
		t.Fatal(err)
	}
	loaded, err := svc.Load(state.SourceURL)
	if err != nil || loaded.ModelURL != saved.ModelURL {
		t.Fatalf("readback failed: %v", err)
	}
	t.Logf("model_url=%s meshes=%d deformers=%d", saved.ModelURL, len(meshes), len(doc["deformers"].([]interface{})))
}

func TestRigEditorRejectsCycleAndBadGeometry(t *testing.T) {
	for _, raw := range []string{
		`{"version":1,"meshes":[{"id":"a","vertices":[0,0],"uvs":[0,0],"indices":[0,1,2]}],"deformers":[]}`,
		`{"version":1,"meshes":[{"id":"a","vertices":[0,0,1,0,0,1],"uvs":[0,0,1,0,0,1],"indices":[0,1,2],"keyforms":{"axes":[["X",[0,1]]],"vertices":[[0,0,1,0,0,1]]}}],"deformers":[]}`,
		`{"version":1,"meshes":[{"id":"a","vertices":[0,0,1,0,0,1],"uvs":[0,0,1,0,0,1],"indices":[0,1,2]}],"deformers":[{"id":"a","parent":"b"},{"id":"b","parent":"a"}]}`,
	} {
		if validateRigDocument(json.RawMessage(raw)) == nil {
			t.Fatal("invalid document accepted")
		}
	}
}

func TestRigEditorRecompileEndToEnd(t *testing.T) {
	py := os.Getenv("LIVE2D_TEST_PYTHON")
	if py == "" {
		t.Skip("set LIVE2D_TEST_PYTHON to run real Python .moc3 recompile test")
	}
	scriptsDir := filepath.Clean(filepath.Join("..", ".."))
	root := t.TempDir()
	dir := filepath.Join(root, "model")
	if err := os.MkdirAll(dir, 0755); err != nil {
		t.Fatal(err)
	}
	manifest := `{"Version":3,"FileReferences":{"Bindings":"model.bindings.json","Textures":["texture.png"],"Moc":"old.moc3"}}`
	binding := json.RawMessage(`{"version":1,"canvas":{"width":100,"height":100,"pixelsPerUnit":100},"parameters":[{"id":"ParamAngleX","min":-30,"max":30,"default":0}],"meshes":[{"id":"face","part":"face","vertices":[10,10,90,10,50,90],"uvs":[0,0,1,0,0.5,1],"indices":[0,1,2],"drawOrder":100,"opacity":1,"texture":0,"deformer":""}],"deformers":[]}`)
	if err := os.WriteFile(filepath.Join(dir, "model.model3.json"), []byte(manifest), 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "model.bindings.json"), binding, 0644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "texture.png"), []byte("texture"), 0644); err != nil {
		t.Fatal(err)
	}
	svc := NewRigEditorService(root)
	saved, err := svc.Save("/output/model/model.model3.json", binding)
	if err != nil {
		t.Fatal(err)
	}
	res, err := svc.Recompile(t.Context(), saved.SourceURL, py, scriptsDir)
	if err != nil {
		t.Fatal(err)
	}
	if !res.Success || res.Moc3Bytes < 64 {
		t.Fatalf("unexpected recompile result: %+v", res)
	}
	mocPath := filepath.Join(root, filepath.FromSlash(res.Moc3URL[len("/output/"):]))
	data, err := os.ReadFile(mocPath)
	if err != nil {
		t.Fatal(err)
	}
	if string(data[:4]) != "MOC3" {
		t.Fatalf("invalid MOC3 header: %q", string(data[:4]))
	}
}

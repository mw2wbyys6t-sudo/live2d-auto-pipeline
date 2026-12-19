package services

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"
)

var ErrRigEditorInvalid = errors.New("手工编辑数据或模型路径无效")

type RigRecompileResult struct {
	Success                bool   `json:"success"`
	SourceURL              string `json:"source_url"`
	ModelURL               string `json:"model_url"`
	Version                string `json:"version"`
	Moc3URL                string `json:"moc3_url"`
	Moc3Bytes              int    `json:"moc3_bytes"`
	MeshCount              int    `json:"mesh_count"`
	DeformerCount          int    `json:"deformer_count"`
	ParameterCount         int    `json:"parameter_count"`
	OfficialCoreConsistent *bool  `json:"official_core_consistent"`
	RuntimeReady           bool   `json:"runtime_ready"`
	Blocker                string `json:"blocker,omitempty"`
}

type RigEditorState struct {
	SourceURL   string          `json:"source_url"`
	ModelURL    string          `json:"model_url"`
	Version     string          `json:"version"`
	PreviewOnly bool            `json:"preview_only"`
	Document    json.RawMessage `json:"document"`
}
type RigEditorService struct {
	root string
	mu   sync.Mutex
}

func NewRigEditorService(root string) *RigEditorService { return &RigEditorService{root: root} }
func (s *RigEditorService) source(url string) (string, string, error) {
	if !strings.HasPrefix(url, "/output/") || strings.ContainsAny(url, "\\?#") {
		return "", "", ErrRigEditorInvalid
	}
	rel := strings.TrimPrefix(url, "/output/")
	if strings.Contains(rel, ":") || strings.HasPrefix(rel, "/") {
		return "", "", ErrRigEditorInvalid
	}
	for _, part := range strings.Split(rel, "/") {
		if part == ".." || part == "." || part == "" {
			return "", "", ErrRigEditorInvalid
		}
	}
	if !strings.HasSuffix(rel, ".model3.json") || strings.HasPrefix(rel, "rig-editor/") {
		return "", "", ErrRigEditorInvalid
	}
	p := filepath.Join(s.root, filepath.FromSlash(rel))
	resolvedRoot, err := filepath.EvalSymlinks(s.root)
	if err != nil {
		return "", "", err
	}
	root, err := filepath.Abs(resolvedRoot)
	if err != nil {
		return "", "", err
	}
	real, err := filepath.EvalSymlinks(p)
	if err != nil {
		return "", "", err
	}
	real, err = filepath.Abs(real)
	if err != nil {
		return "", "", err
	}
	within, err := filepath.Rel(root, real)
	if err != nil || within == ".." || strings.HasPrefix(within, ".."+string(filepath.Separator)) {
		return "", "", ErrRigEditorInvalid
	}
	hash := sha256.Sum256([]byte(url))
	return p, hex.EncodeToString(hash[:12]), nil
}
func (s *RigEditorService) Load(url string) (*RigEditorState, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	p, id, err := s.source(url)
	if err != nil {
		return nil, err
	}
	dir := filepath.Join(s.root, "rig-editor", id)
	entries, err := os.ReadDir(dir)
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return nil, err
	}
	sort.Slice(entries, func(i, j int) bool { return entries[i].Name() > entries[j].Name() })
	for _, entry := range entries {
		if !entry.IsDir() || strings.HasPrefix(entry.Name(), ".") {
			continue
		}
		raw, e := os.ReadFile(filepath.Join(dir, entry.Name(), "rig-editor-state.json"))
		if e != nil {
			continue
		}
		var state RigEditorState
		if e = json.Unmarshal(raw, &state); e != nil {
			return nil, e
		}
		return &state, nil
	}
	raw, err := os.ReadFile(p)
	if err != nil {
		return nil, err
	}
	var m struct{ FileReferences struct{ Bindings string } }
	if json.Unmarshal(raw, &m) != nil || m.FileReferences.Bindings == "" {
		return nil, ErrRigEditorInvalid
	}
	binding := filepath.Join(filepath.Dir(p), filepath.FromSlash(m.FileReferences.Bindings))
	rel, e := filepath.Rel(filepath.Dir(p), binding)
	if e != nil || filepath.IsAbs(m.FileReferences.Bindings) || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return nil, ErrRigEditorInvalid
	}
	real, e := filepath.EvalSymlinks(binding)
	if e != nil {
		return nil, e
	}
	realDir, e := filepath.EvalSymlinks(filepath.Dir(p))
	if e != nil {
		return nil, e
	}
	relative, e := filepath.Rel(realDir, real)
	if e != nil || relative == ".." || strings.HasPrefix(relative, ".."+string(filepath.Separator)) {
		return nil, ErrRigEditorInvalid
	}
	doc, err := os.ReadFile(real)
	if err != nil {
		return nil, err
	}
	if err = validateRigDocument(doc); err != nil {
		return nil, err
	}
	return &RigEditorState{SourceURL: url, ModelURL: url, PreviewOnly: true, Document: doc}, nil
}
func (s *RigEditorService) Save(url string, doc json.RawMessage) (*RigEditorState, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if err := validateRigDocument(doc); err != nil {
		return nil, err
	}
	source, id, err := s.source(url)
	if err != nil {
		return nil, err
	}
	parent := filepath.Join(s.root, "rig-editor", id)
	if err = os.MkdirAll(parent, 0755); err != nil {
		return nil, err
	}
	stage, err := os.MkdirTemp(parent, ".saving-")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(stage)
	err = filepath.WalkDir(filepath.Dir(source), func(path string, d os.DirEntry, e error) error {
		if e != nil {
			return e
		}
		if d.Type()&os.ModeSymlink != 0 {
			return ErrRigEditorInvalid
		}
		rel, e := filepath.Rel(filepath.Dir(source), path)
		if e != nil {
			return e
		}
		dest := filepath.Join(stage, rel)
		if d.IsDir() {
			if d.Name() == "rig-editor" {
				return filepath.SkipDir
			}
			return os.MkdirAll(dest, 0755)
		}
		if !d.Type().IsRegular() {
			return ErrRigEditorInvalid
		}
		in, e := os.Open(path)
		if e != nil {
			return e
		}
		defer in.Close()
		out, e := os.Create(dest)
		if e != nil {
			return e
		}
		_, e = io.Copy(out, in)
		closeErr := out.Close()
		if e != nil {
			return e
		}
		return closeErr
	})
	if err != nil {
		return nil, err
	}
	raw, err := os.ReadFile(source)
	if err != nil {
		return nil, err
	}
	var manifest map[string]interface{}
	if json.Unmarshal(raw, &manifest) != nil {
		return nil, ErrRigEditorInvalid
	}
	refs, ok := manifest["FileReferences"].(map[string]interface{})
	if !ok {
		return nil, ErrRigEditorInvalid
	}
	refs["Bindings"] = "rig-editor.bindings.json"
	// The original moc3 is retained for provenance only. Runtime-ready claims cannot describe edited geometry.
	delete(refs, "Moc")
	manifest["RigEditor"] = map[string]interface{}{"previewOnly": true, "source": url, "moc3RequiresRecompile": true}
	raw, err = json.MarshalIndent(manifest, "", "  ")
	if err != nil {
		return nil, err
	}
	if err = os.WriteFile(filepath.Join(stage, filepath.Base(source)), raw, 0644); err != nil {
		return nil, err
	}
	if err = os.WriteFile(filepath.Join(stage, "rig-editor.bindings.json"), doc, 0644); err != nil {
		return nil, err
	}
	version := fmt.Sprintf("%020d", time.Now().UnixNano())
	state := &RigEditorState{SourceURL: url, ModelURL: "/output/rig-editor/" + id + "/" + version + "/" + filepath.Base(source), Version: version, PreviewOnly: true, Document: doc}
	raw, err = json.MarshalIndent(state, "", "  ")
	if err != nil {
		return nil, err
	}
	if err = os.WriteFile(filepath.Join(stage, "rig-editor-state.json"), raw, 0644); err != nil {
		return nil, err
	}
	if err = os.Rename(stage, filepath.Join(parent, version)); err != nil {
		return nil, err
	}
	return state, nil
}

// Recompile compiles the latest saved rig-editor.bindings.json for sourceURL into a binary .moc3
// and updates the versioned model3.json with honest Cubism Core verification status.
func (s *RigEditorService) Recompile(ctx context.Context, url string, pythonPath string, scriptsDir string) (*RigRecompileResult, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	source, id, err := s.source(url)
	if err != nil {
		return nil, err
	}
	dir := filepath.Join(s.root, "rig-editor", id)
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	sort.Slice(entries, func(i, j int) bool { return entries[i].Name() > entries[j].Name() })
	var versionDir, versionName, modelURL string
	for _, entry := range entries {
		if !entry.IsDir() || strings.HasPrefix(entry.Name(), ".") {
			continue
		}
		statePath := filepath.Join(dir, entry.Name(), "rig-editor-state.json")
		raw, e := os.ReadFile(statePath)
		if e != nil {
			continue
		}
		var state RigEditorState
		if json.Unmarshal(raw, &state) != nil {
			continue
		}
		versionDir = filepath.Join(dir, entry.Name())
		versionName = entry.Name()
		modelURL = state.ModelURL
		break
	}
	if versionDir == "" {
		return nil, os.ErrNotExist
	}
	bindingsPath := filepath.Join(versionDir, "rig-editor.bindings.json")
	if _, err := os.Stat(bindingsPath); err != nil {
		return nil, err
	}
	baseName := strings.TrimSuffix(filepath.Base(source), ".model3.json")
	if baseName == "" {
		baseName = "character"
	}
	mocName := baseName + ".moc3"
	mocPath := filepath.Join(versionDir, mocName)
	model3Path := filepath.Join(versionDir, filepath.Base(source))

	if pythonPath == "" {
		pythonPath = "python3"
	}
	cmd := exec.CommandContext(ctx, pythonPath, "-B", "-m", "live2d_builder.exporter.bindings_recompile",
		"--bindings", bindingsPath,
		"--out", mocPath,
		"--model3", model3Path,
	)
	env := append(os.Environ(), "PYTHONIOENCODING=utf-8")
	if scriptsDir != "" {
		cmd.Dir = scriptsDir
		env = append(env, "PYTHONPATH="+scriptsDir)
	}
	cmd.Env = env
	configurePythonProcess(cmd)
	cmd.Cancel = func() error {
		killPythonProcess(cmd)
		return os.ErrProcessDone
	}
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		raw := strings.TrimSpace(stderr.String())
		if raw == "" {
			raw = strings.TrimSpace(stdout.String())
		}
		lines := strings.Split(raw, "\n")
		summary := strings.TrimSpace(lines[len(lines)-1])
		if len(summary) > 200 {
			summary = summary[len(summary)-200:]
		}
		if summary == "" {
			return nil, fmt.Errorf("重编译 .moc3 失败: %w", err)
		}
		return nil, fmt.Errorf("重编译 .moc3 失败: %s", summary)
	}
	lines := strings.Split(strings.TrimSpace(stdout.String()), "\n")
	if len(lines) == 0 || lines[len(lines)-1] == "" {
		return nil, errors.New("重编译 .moc3 未返回结果 JSON")
	}
	var pyOut struct {
		Success                bool   `json:"success"`
		Moc3Bytes              int    `json:"moc3_bytes"`
		MeshCount              int    `json:"mesh_count"`
		DeformerCount          int    `json:"deformer_count"`
		ParameterCount         int    `json:"parameter_count"`
		OfficialCoreConsistent *bool  `json:"official_core_consistent"`
		RuntimeReady           bool   `json:"runtime_ready"`
		Blocker                string `json:"blocker"`
	}
	if err := json.Unmarshal([]byte(lines[len(lines)-1]), &pyOut); err != nil {
		return nil, fmt.Errorf("解析重编译结果失败: %w", err)
	}
	return &RigRecompileResult{
		Success:                pyOut.Success,
		SourceURL:              url,
		ModelURL:               modelURL,
		Version:                versionName,
		Moc3URL:                "/output/rig-editor/" + id + "/" + versionName + "/" + mocName,
		Moc3Bytes:              pyOut.Moc3Bytes,
		MeshCount:              pyOut.MeshCount,
		DeformerCount:          pyOut.DeformerCount,
		ParameterCount:         pyOut.ParameterCount,
		OfficialCoreConsistent: pyOut.OfficialCoreConsistent,
		RuntimeReady:           pyOut.RuntimeReady,
		Blocker:                pyOut.Blocker,
	}, nil
}
func validateRigDocument(raw json.RawMessage) error {
	var doc struct {
		Version int
		Meshes  []struct {
			ID            string
			Vertices, UVs []float64
			Indices       []int
			Deformer      string
			Keyforms      *struct {
				Axes     []json.RawMessage
				Vertices [][]float64
			}
		}
		Deformers []struct {
			ID, Parent, Type string
			Rows, Cols       int
			Rest             []float64
			Axes             []json.RawMessage
			Grids            [][]float64
			Keyforms         []struct {
				Origin []float64
				Scale  float64
			}
		}
	}
	if json.Unmarshal(raw, &doc) != nil || doc.Version != 1 || len(doc.Meshes) == 0 {
		return ErrRigEditorInvalid
	}
	axisCount := func(axes []json.RawMessage) int {
		count := 1
		for _, raw := range axes {
			var axis []json.RawMessage
			if json.Unmarshal(raw, &axis) != nil || len(axis) != 2 {
				return 0
			}
			var id string
			var keys []float64
			if json.Unmarshal(axis[0], &id) != nil || id == "" || json.Unmarshal(axis[1], &keys) != nil || len(keys) == 0 {
				return 0
			}
			for i := 1; i < len(keys); i++ {
				if keys[i] <= keys[i-1] {
					return 0
				}
			}
			if count > 100000/len(keys) {
				return 0
			}
			count *= len(keys)
		}
		return count
	}
	parents := map[string]string{}
	for _, d := range doc.Deformers {
		if d.ID == "" {
			return ErrRigEditorInvalid
		}
		if _, ok := parents[d.ID]; ok {
			return ErrRigEditorInvalid
		}
		parents[d.ID] = d.Parent
		count := axisCount(d.Axes)
		if count == 0 {
			return ErrRigEditorInvalid
		}
		if d.Type == "rotation" {
			if len(d.Keyforms) != count {
				return ErrRigEditorInvalid
			}
			if len(d.Keyforms) == 0 {
				return ErrRigEditorInvalid
			}
			for _, k := range d.Keyforms {
				if len(k.Origin) != 2 || k.Scale <= 0 {
					return ErrRigEditorInvalid
				}
			}
		} else if d.Type == "warp" || d.Type == "" {
			if d.Rows < 1 || d.Cols < 1 || len(d.Rest) != 4 || d.Rest[2] <= d.Rest[0] || d.Rest[3] <= d.Rest[1] || len(d.Grids) == 0 {
				return ErrRigEditorInvalid
			}
			if len(d.Grids) != count {
				return ErrRigEditorInvalid
			}
			for _, g := range d.Grids {
				if len(g) != 2*(d.Rows+1)*(d.Cols+1) {
					return ErrRigEditorInvalid
				}
			}
		} else {
			return ErrRigEditorInvalid
		}
	}
	for id := range parents {
		seen := map[string]bool{}
		for p := id; p != ""; p = parents[p] {
			if seen[p] {
				return ErrRigEditorInvalid
			}
			seen[p] = true
			if _, ok := parents[p]; !ok {
				return ErrRigEditorInvalid
			}
		}
	}
	seen := map[string]bool{}
	for _, m := range doc.Meshes {
		if m.ID == "" || seen[m.ID] || len(m.Vertices) < 6 || len(m.Vertices)%2 != 0 || len(m.UVs) != len(m.Vertices) || len(m.Indices)%3 != 0 {
			return ErrRigEditorInvalid
		}
		seen[m.ID] = true
		for _, i := range m.Indices {
			if i < 0 || i >= len(m.Vertices)/2 {
				return ErrRigEditorInvalid
			}
		}
		if m.Deformer != "" {
			if _, ok := parents[m.Deformer]; !ok {
				return ErrRigEditorInvalid
			}
		}
		if m.Keyforms != nil {
			if count := axisCount(m.Keyforms.Axes); count == 0 || count != len(m.Keyforms.Vertices) {
				return ErrRigEditorInvalid
			}
			for _, v := range m.Keyforms.Vertices {
				if len(v) != len(m.Vertices) {
					return ErrRigEditorInvalid
				}
			}
		}
	}
	return nil
}

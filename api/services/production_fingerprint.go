package services

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

type productionFingerprintFile struct {
	Size     int64
	Modified time.Time
	Hash     string
}

// Professional analysis chooses the work canvas. An older manual snapshot
// can have the original resolution, so the worker and its cache must agree.
func (job *ProductionJob) usesManualInput(stage string) bool {
	return job.ManualInput != "" && (stage == "layers" ||
		(stage == "analysis" && job.Options.Tier == "professional"))
}

// stageFingerprint describes the actual local inputs used by a checkpoint.
// Legacy checkpoints remain on disk and are rebuilt when their provenance is
// missing. The cache avoids rereading unchanged model weights at every stage.
// Hash the worker's private job snapshot without blocking queue controls.
func (q *ProductionQueue) stageFingerprint(ctx context.Context, job *ProductionJob, stage string) (string, error) {
	dependencies := map[string][]string{
		"analysis":   {"core/production", "core/utils/image_utils.py"},
		"layers":     {"core/production", "core/segment_engine", "core/psd", "core/workflow.py", "core/utils", "core/custom_model"},
		"rig":        {"core/production", "live2d_builder", "drivers/live2d_runtime"},
		"validation": {"core/production", "core/qa", "drivers/live2d_runtime"},
		"delivery":   {"core/production"},
	}
	paths, ok := dependencies[stage]
	if !ok {
		return "", fmt.Errorf("未知阶段")
	}
	// The professional segmenter uses the same entry points and part profiles
	// as single-image Studio. Manual snapshots never re-run that segmenter.
	if stage == "layers" && job.Options.Tier == "professional" && job.ManualInput == "" {
		paths = append(paths, "scripts/studio_segment_52.py", "scripts/studio_cloth_lining.py",
			"core/character", "live2d_builder")
	}
	records := map[string]string{}
	root := q.cfg.Python.ScriptsDir
	for _, relative := range paths {
		if root == "" {
			continue
		}
		path := filepath.Join(root, filepath.FromSlash(relative))
		if err := q.fingerprintTree(ctx, path, "code/"+relative, records, true); err != nil {
			return "", err
		}
	}
	if stage == "layers" {
		for i, directory := range q.productionModelDirectories() {
			if err := q.fingerprintTree(ctx, directory, fmt.Sprintf("models/%d", i), records, false); err != nil {
				return "", err
			}
		}
	}
	upstream := map[string]string{}
	for _, name := range ProductionStages {
		if name == stage {
			break
		}
		if checkpoint := job.Checkpoints[name]; checkpoint != nil {
			data, err := json.Marshal(checkpoint)
			if err != nil {
				return "", err
			}
			h := sha256.Sum256(data)
			upstream[name] = hex.EncodeToString(h[:])
		}
	}
	input := map[string]interface{}{"version": 2, "stage": stage, "tier": job.Options.Tier,
		"python_path":   q.cfg.Python.PythonPath,
		"source_sha256": job.SourceSHA256, "files": records, "upstream": upstream}
	if job.usesManualInput(stage) {
		input["manual_artifacts"] = job.ManualArtifacts
	}
	data, err := json.Marshal(input)
	if err != nil {
		return "", err
	}
	h := sha256.Sum256(data)
	return hex.EncodeToString(h[:]), nil
}

// Match the local model search roots used by the Python workers, including
// development defaults. An empty ModelsDir does not mean no models are used.
func (q *ProductionQueue) productionModelDirectories() []string {
	root := q.cfg.Python.ScriptsDir
	paths := []string{}
	configured := q.cfg.Python.ModelsDir
	if configured == "" {
		configured = os.Getenv("LIVE2D_MODELS_DIR")
	}
	paths = append(paths, filepath.SplitList(configured)...)
	paths = append(paths, filepath.SplitList(os.Getenv("LIVE2D_CUSTOM_MODELS"))...)
	if root != "" {
		for _, base := range []string{root, filepath.Dir(root)} {
			paths = append(paths, filepath.Join(base, "models"), filepath.Join(base, "assets", "models"))
		}
		if home, err := os.UserHomeDir(); err == nil {
			for _, suffix := range []string{".rembg/models", ".u2net", ".cache/live2d/models", ".pygmalion-studio/models"} {
				paths = append(paths, filepath.Join(home, filepath.FromSlash(suffix)))
			}
		}
	}
	seen := map[string]bool{}
	result := []string{}
	for _, path := range paths {
		if strings.TrimSpace(path) == "" {
			continue
		}
		if !filepath.IsAbs(path) {
			path = filepath.Join(root, path)
		}
		path = filepath.Clean(path)
		key := strings.ToLower(path)
		if !seen[key] {
			seen[key] = true
			result = append(result, path)
		}
	}
	return result
}

func (q *ProductionQueue) fingerprintTree(ctx context.Context, path, label string, records map[string]string, code bool) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	info, err := os.Lstat(path)
	if os.IsNotExist(err) {
		records[label] = "missing"
		return nil
	}
	if err != nil {
		return err
	}
	if info.Mode()&os.ModeSymlink != 0 {
		return fmt.Errorf("资源不能使用符号链接")
	}
	files := []string{}
	if info.IsDir() {
		err = filepath.WalkDir(path, func(name string, entry fs.DirEntry, walkErr error) error {
			if err := ctx.Err(); err != nil {
				return err
			}
			if walkErr != nil {
				return walkErr
			}
			base := entry.Name()
			if entry.IsDir() {
				if name != path && (strings.HasPrefix(base, ".") || base == "__pycache__" || base == "tests" || base == "training") {
					return filepath.SkipDir
				}
				return nil
			}
			if entry.Type()&os.ModeSymlink != 0 {
				return fmt.Errorf("资源不能使用符号链接")
			}
			ext := strings.ToLower(filepath.Ext(base))
			if code && (ext != ".py" && ext != ".json" || strings.HasPrefix(base, "test_") || strings.HasSuffix(base, "_test.py")) {
				return nil
			}
			if !code {
				switch ext {
				case ".onnx", ".onnx_data", ".safetensors", ".json", ".pt", ".pth", ".task", ".tflite", ".bin", ".ckpt":
				default:
					if base != "merges.txt" {
						return nil
					}
				}
			}
			files = append(files, name)
			return nil
		})
		if err != nil {
			return err
		}
	} else if info.Mode().IsRegular() {
		files = append(files, path)
	} else {
		return fmt.Errorf("资源必须是普通文件")
	}
	sort.Strings(files)
	q.fingerprintMu.Lock()
	defer q.fingerprintMu.Unlock()
	if q.fingerprintFiles == nil {
		q.fingerprintFiles = map[string]productionFingerprintFile{}
	}
	for _, name := range files {
		if err := ctx.Err(); err != nil {
			return err
		}
		stat, err := os.Stat(name)
		if err != nil {
			return err
		}
		cached, exists := q.fingerprintFiles[name]
		// Source files are small and always rehashed. Large weights are cached
		// by size and modification time, and independently checked by loaders.
		if code || !exists || cached.Size != stat.Size() || !cached.Modified.Equal(stat.ModTime()) {
			hash, err := productionHashContext(ctx, name)
			if err != nil {
				return err
			}
			cached = productionFingerprintFile{stat.Size(), stat.ModTime(), hash}
			q.fingerprintFiles[name] = cached
		}
		key := label
		if info.IsDir() {
			relative, _ := filepath.Rel(path, name)
			key += "/" + filepath.ToSlash(relative)
		}
		records[key] = cached.Hash
	}
	return nil
}

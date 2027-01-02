package services

import (
	"context"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

type OptionalModelFile struct {
	File   string `json:"file"`
	URL    string `json:"url"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}

//go:embed data/sd15_manifest.json
var sd15ModelManifest []byte

//go:embed data/anime_body_manifest.json
var animeBodyManifest []byte

func optionalModelCatalog() []OptionalComponent {
	sd15 := pinnedComponent(sd15ModelManifest, "本机 SD 1.5 生成式局部补画，含安全检查器。先安装扩散运行时，下载约 2.6 GB。需复核生成细节。")
	sd15.Label = "SD 1.5 局部补画模型"
	body := pinnedComponent(animeBodyManifest, "本机动漫精细分层，识别 19 类部件并继续拆分五官和关节。需 PyTorch 运行时（由扩散运行时提供），下载约 1.3 GB。")
	body.Label = "动漫身体精细分层模型"
	const sam2Revision = "b9034919d2d898944252ac8984061e0efa48ed21"
	const sam2Base = "https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/" + sam2Revision + "/onnx/"
	return []OptionalComponent{
		sd15,
		body,
		{
			Name: "lama", Label: "LaMa 遮挡补画模型", RelPath: "lama", SizeHintMB: 199,
			Note:    "本地遮挡补画/局部重绘（LaMa ONNX）。未下载时自动回退确定性补全。",
			License: "Apache-2.0", LicenseURL: "https://huggingface.co/sapienkit/LaMa-ONNX",
			Files: []OptionalModelFile{{
				File:   "lama.onnx",
				URL:    "https://huggingface.co/sapienkit/LaMa-ONNX/resolve/0153b00d76c01058d825296ee162b46ff75ce05d/lama_fp32.onnx",
				SHA256: "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6",
				Size:   208044816,
			}},
		},
		{
			Name: "schp", Label: "SCHP 人像解析模型", RelPath: "schp", SizeHintMB: 66,
			Note:    "人像精拆（SCHP-LIP-20 ONNX）。未下载时回退规则拆分。",
			License: "MIT", LicenseURL: "https://huggingface.co/pirocheto/schp-lip-20",
			Files: []OptionalModelFile{{
				File:   "schp.onnx",
				URL:    "https://huggingface.co/pirocheto/schp-lip-20/resolve/7c0028fe34dcd8bd534ffa291a9086cdc856e4a9/onnx/schp-lip-20-int8-static.onnx",
				SHA256: "871c9e209dc67d6be61c73dcc79cb49e638fcf5bbc35a19b4c7429eba0bfc046",
				Size:   68314352,
			}},
		},
		{
			Name: "sam2", Label: "SAM 2.1 精细选区模型", RelPath: "sam2", SizeHintMB: 71,
			Note:    "AI 选区 / 提示词局部蒙版（SAM 2.1 ONNX）。未下载时相关选区功能不可用。",
			License: "Apache-2.0", LicenseURL: "https://github.com/facebookresearch/sam2",
			Files: []OptionalModelFile{
				{File: "vision_encoder_quantized.onnx", URL: sam2Base + "vision_encoder_quantized.onnx", SHA256: "8800fdd04b9045cb6060ba8962b83c78ce9bb0976da8f030afa073467a888524", Size: 441167},
				{File: "vision_encoder_quantized.onnx_data", URL: sam2Base + "vision_encoder_quantized.onnx_data", SHA256: "ea1f677596dc82cef0dc317d78135d892f4b26e20a4439f899aa58d84965b324", Size: 52573088},
				{File: "prompt_encoder_mask_decoder.onnx", URL: sam2Base + "prompt_encoder_mask_decoder.onnx", SHA256: "874414704c5d686db7d206a35f6e15d26563d50c8c4468fccc6739bd7e491dcf", Size: 213114},
				{File: "prompt_encoder_mask_decoder.onnx_data", URL: sam2Base + "prompt_encoder_mask_decoder.onnx_data", SHA256: "e9874d900dd4134ed60eab1e97910327c2419e0b2954485d8fd6e7f1a1470f47", Size: 20958208},
			},
		},
	}
}

func pinnedComponent(data []byte, note string) OptionalComponent {
	var manifest struct {
		Name       string              `json:"name"`
		License    string              `json:"license"`
		LicenseURL string              `json:"license_url"`
		Files      []OptionalModelFile `json:"files"`
	}
	if err := json.Unmarshal(data, &manifest); err != nil {
		panic(err)
	}
	var total int64
	for _, file := range manifest.Files {
		total += file.Size
	}
	return OptionalComponent{Name: manifest.Name, RelPath: manifest.Name, SizeHintMB: int((total + (1 << 20) - 1) / (1 << 20)),
		Note: note, RequiresPkg: "diffusion", License: manifest.License, LicenseURL: manifest.LicenseURL, Files: manifest.Files}
}

func (m *ModelDownloader) modelPath(relative string) (string, error) {
	return modelPathAt(m.baseDir, relative)
}

func modelPathAt(baseDir, relative string) (string, error) {
	if baseDir == "" || relative == "" || filepath.IsAbs(relative) || strings.Contains(relative, ":") {
		return "", fmt.Errorf("模型缓存路径无效")
	}
	root, err := filepath.Abs(baseDir)
	if err != nil {
		return "", err
	}
	path := filepath.Join(root, filepath.FromSlash(relative))
	rel, err := filepath.Rel(root, path)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return "", fmt.Errorf("模型缓存路径越界")
	}
	current := root
	for _, part := range append([]string{""}, strings.Split(rel, string(filepath.Separator))...) {
		current = filepath.Join(current, part)
		info, err := os.Lstat(current)
		if os.IsNotExist(err) {
			continue
		}
		if err != nil {
			return "", err
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return "", fmt.Errorf("模型缓存不能使用链接")
		}
	}
	return path, nil
}

// The caller holds mu. Successful validation is cached by file identity.
func (m *ModelDownloader) verifiedModelFile(relative, expected string, size int64) bool {
	return m.verifiedModelFileAt(m.baseDir, relative, expected, size)
}

func (m *ModelDownloader) verifiedModelFileAt(root, relative, expected string, size int64) bool {
	path, err := modelPathAt(root, relative)
	if err != nil {
		return false
	}
	info, err := os.Stat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 || size > 0 && info.Size() != size {
		return false
	}
	if len(expected) != 64 {
		return false
	}
	if cached, ok := m.verified[path]; ok && cached.Size == info.Size() && cached.Modified.Equal(info.ModTime()) {
		return strings.EqualFold(cached.Hash, expected)
	}
	hash, err := hashFile(path)
	if err != nil {
		return false
	}
	if m.verified == nil {
		m.verified = map[string]productionFingerprintFile{}
	}
	m.verified[path] = productionFingerprintFile{Size: info.Size(), Modified: info.ModTime(), Hash: hash}
	return strings.EqualFold(hash, expected)
}

func (m *ModelDownloader) runBundleDownload(ctx context.Context, c OptionalComponent) {
	var total, done int64
	for _, file := range c.Files {
		total += file.Size
	}
	for _, file := range c.Files {
		if ctx.Err() != nil {
			return
		}
		m.mu.Lock()
		ready := m.verifiedModelFile(filepath.Join(c.RelPath, filepath.FromSlash(file.File)), file.SHA256, file.Size)
		m.mu.Unlock()
		if ready {
			done += file.Size
			continue
		}
		err := m.downloadBundleFile(ctx, c, file, done, total)
		if err != nil {
			m.fail(c.Name, err)
			return
		}
		done += file.Size
	}
	if ctx.Err() != nil {
		return
	}
	m.update(c.Name, DownloadState{State: "ready", Progress: 100, DownloadedMB: mb(done), TotalMB: mb(total), Message: "全部文件已通过 SHA-256 校验", UpdatedAt: time.Now().Format(time.RFC3339)})
}

func (m *ModelDownloader) downloadBundleFile(ctx context.Context, c OptionalComponent, file OptionalModelFile, done, total int64) error {
	if file.Size <= 0 || len(file.SHA256) != 64 {
		return fmt.Errorf("模型清单缺少确切体积或校验值")
	}
	final, err := m.modelPath(filepath.Join(c.RelPath, filepath.FromSlash(file.File)))
	if err != nil {
		return err
	}
	tmp, err := m.modelPath(filepath.Join(c.RelPath, filepath.FromSlash(file.File)) + ".part")
	if err != nil {
		return err
	}
	if err = os.MkdirAll(filepath.Dir(final), 0755); err != nil {
		return err
	}
	var existing int64
	if info, err := os.Stat(tmp); err == nil {
		existing = info.Size()
	}
	// A complete interrupted payload can be committed without another request.
	if existing == file.Size {
		if hash, err := hashFile(tmp); err == nil && strings.EqualFold(hash, file.SHA256) {
			return os.Rename(tmp, final)
		}
		existing = 0
	}
	if existing > file.Size {
		existing = 0
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, file.URL, nil)
	if err != nil {
		return err
	}
	if existing > 0 {
		request.Header.Set("Range", fmt.Sprintf("bytes=%d-", existing))
	}
	client := &http.Client{Timeout: 30 * time.Minute}
	response, err := client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK && response.StatusCode != http.StatusPartialContent {
		return fmt.Errorf("%s 下载返回 HTTP %d", file.File, response.StatusCode)
	}
	mode := os.O_CREATE | os.O_WRONLY | os.O_TRUNC
	if existing > 0 && response.StatusCode == http.StatusPartialContent {
		if !strings.HasPrefix(response.Header.Get("Content-Range"), fmt.Sprintf("bytes %d-", existing)) {
			return fmt.Errorf("断点范围不匹配")
		}
		mode = os.O_CREATE | os.O_WRONLY | os.O_APPEND
	} else {
		existing = 0
	}
	stream, err := os.OpenFile(tmp, mode, 0600)
	if err != nil {
		return err
	}
	closed := false
	defer func() {
		if !closed {
			_ = stream.Close()
		}
	}()
	written := existing
	buffer := make([]byte, 256<<10)
	for {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		count, readErr := response.Body.Read(buffer)
		if count > 0 {
			if written+int64(count) > file.Size {
				return fmt.Errorf("%s 超过清单体积", file.File)
			}
			if _, err = stream.Write(buffer[:count]); err != nil {
				return err
			}
			written += int64(count)
			m.update(c.Name, DownloadState{State: "downloading", Progress: float64(done+written) / float64(total) * 100,
				DownloadedMB: mb(done + written), TotalMB: mb(total), Message: file.File, UpdatedAt: time.Now().Format(time.RFC3339)})
		}
		if readErr == io.EOF {
			break
		}
		if readErr != nil {
			return readErr
		}
	}
	if err = stream.Close(); err != nil {
		return err
	}
	closed = true
	if ctx.Err() != nil {
		return ctx.Err()
	}
	if written != file.Size {
		return fmt.Errorf("%s 下载不完整", file.File)
	}
	hash, err := hashFile(tmp)
	if err != nil {
		return err
	}
	if !strings.EqualFold(hash, file.SHA256) {
		return fmt.Errorf("%s SHA-256 校验失败", file.File)
	}
	return os.Rename(tmp, final)
}

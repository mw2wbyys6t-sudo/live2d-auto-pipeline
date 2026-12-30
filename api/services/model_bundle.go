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
	return []OptionalComponent{
		pinnedComponent(sd15ModelManifest, "本机 SD 1.5 生成式局部补画，含安全检查器。先安装扩散运行时，下载约 2.6 GB。需复核生成细节。"),
		pinnedComponent(animeBodyManifest, "本机动漫精细分层，识别 19 类部件并继续拆分五官和关节。需 PyTorch 运行时，下载约 1.3 GB。"),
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

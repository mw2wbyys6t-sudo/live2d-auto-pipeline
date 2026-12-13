package handlers

import (
	"archive/zip"
	"bytes"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"image/png"
	"io"
	"io/fs"
	"os"
	"path"
	"path/filepath"
	"strings"
)

// zipDirectory packs every regular file under dir into an in-memory zip.
// Paths inside the archive are relative to dir (the directory's base name
// is used as the top-level folder for easy extraction).
//
// 安全：跳过符号链接与非常规文件 —— os.Open 会跟随 symlink 打开目标，
// 攻击者在 output 目录植入指向 /etc/passwd 的软链后，打包下载会泄露目标
// 内容。只打包 info.Mode().IsRegular() 为 true 的条目。
func zipDirectory(dir string) ([]byte, error) { return zipWithMotion(dir, "") }

func zipWithMotion(dir, motion string) ([]byte, error) {
	var buf bytes.Buffer
	attached := false
	const filename = "studio-edit.motion3.json"
	zw := zip.NewWriter(&buf)
	root := filepath.Clean(dir)
	base := filepath.Base(root)

	err := filepath.Walk(root, func(path string, info os.FileInfo, err error) error {
		if err != nil {
			return err
		}
		if info.IsDir() {
			return nil
		}
		// 跳过符号链接、设备文件、命名管道等非常规文件
		if !info.Mode().IsRegular() {
			return nil
		}
		rel, err := filepath.Rel(root, path)
		if err != nil {
			return err
		}
		// Defensive: never write absolute or traversing entries.
		rel = filepath.ToSlash(rel)
		if strings.HasPrefix(rel, "../") || rel == ".." {
			return nil
		}
		arcName := base + "/" + rel
		if motion != "" && strings.EqualFold(rel, filename) {
			return fmt.Errorf("动作文件重名")
		}
		if motion != "" && !strings.Contains(rel, "/") && strings.HasSuffix(rel, ".model3.json") {
			if attached {
				return fmt.Errorf("存在多个模型入口")
			}
			raw, err := os.ReadFile(path)
			if err != nil {
				return err
			}
			var model map[string]json.RawMessage
			var refs map[string]json.RawMessage
			var groups map[string][]json.RawMessage
			if json.Unmarshal(raw, &model) != nil || json.Unmarshal(model["FileReferences"], &refs) != nil || refs == nil {
				return fmt.Errorf("模型入口无效")
			}
			if refs["Motions"] != nil && json.Unmarshal(refs["Motions"], &groups) != nil {
				return fmt.Errorf("动作组无效")
			}
			if groups == nil {
				groups = make(map[string][]json.RawMessage)
			}
			item, _ := json.Marshal(map[string]string{"File": filename})
			groups["Studio"] = append(groups["Studio"], item)
			refs["Motions"], _ = json.Marshal(groups)
			model["FileReferences"], _ = json.Marshal(refs)
			w, err := zw.Create(arcName)
			if err != nil {
				return err
			}
			if err := json.NewEncoder(w).Encode(model); err != nil {
				return err
			}
			attached = true
			return nil
		}
		w, err := zw.Create(arcName)
		if err != nil {
			return err
		}
		f, err := os.Open(path)
		if err != nil {
			return err
		}
		// 显式关闭而非 defer：walk 可能遍历数千文件，defer 会把全部 fd
		// 累积到函数返回前才释放，大目录会触发 "too many open files"。
		n, copyErr := io.Copy(w, f)
		closeErr := f.Close()
		if copyErr != nil {
			return copyErr
		}
		if closeErr != nil {
			return closeErr
		}
		if n != info.Size() {
			return fmt.Errorf("打包 %s 不完整: 写入 %d / 期望 %d 字节", path, n, info.Size())
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	if motion != "" {
		if !attached {
			return nil, fmt.Errorf("没有可添加动作的模型入口")
		}
		w, err := zw.Create(base + "/" + filename)
		if err != nil {
			return nil, err
		}
		if _, err := io.WriteString(w, motion); err != nil {
			return nil, err
		}
	}
	if err := zw.Close(); err != nil {
		return nil, err
	}
	return buf.Bytes(), nil
}

// validateArchiveMoc3 checks the container header and section bounds, not Core compatibility.
func validateArchiveMoc3(raw []byte) error {
	if len(raw) < 704 || string(raw[:4]) != "MOC3" || raw[4] < 1 || raw[4] > 5 || raw[5] > 1 {
		return fmt.Errorf("invalid moc3 header")
	}
	var order binary.ByteOrder = binary.LittleEndian
	if raw[5] == 1 {
		order = binary.BigEndian
	}
	for i := 0; i < 160; i++ {
		offset := uint64(order.Uint32(raw[64+i*4:]))
		length := uint64(0)
		if i == 0 {
			length = 128
		} else if i == 1 {
			length = 64
		} else if offset == 0 {
			continue
		}
		if offset < 704 || offset+length > uint64(len(raw)) {
			return fmt.Errorf("invalid moc3 section offset")
		}
	}
	return nil
}

// Validate the actual ZIP entries, including case and files omitted by the walker.
func validateModelArchive(data []byte) error {
	archive, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return fmt.Errorf("模型压缩包无法读取")
	}
	files := make(map[string]*zip.File)
	var manifests []*zip.File
	for _, f := range archive.File {
		files[f.Name] = f
		if strings.HasSuffix(f.Name, ".model3.json") {
			manifests = append(manifests, f)
		}
	}
	if len(manifests) == 0 {
		return fmt.Errorf("缺少 model3.json 入口")
	}
	type resource struct{ File string }
	for _, entry := range manifests {
		var model struct {
			RigEditor struct {
				PreviewOnly, Moc3RequiresRecompile bool
			}
			FileReferences struct {
				Moc, Physics, Pose, UserData, DisplayInfo string
				Textures                                  []string
				Expressions                               []resource
				Motions                                   map[string][]resource
			}
		}
		raw, err := fs.ReadFile(archive, entry.Name)
		if err != nil || json.Unmarshal(raw, &model) != nil {
			return fmt.Errorf("模型入口损坏: %s", entry.Name)
		}
		if model.RigEditor.PreviewOnly || model.RigEditor.Moc3RequiresRecompile {
			return fmt.Errorf("未编译的绑定预览不能作为正式模型交付: %s", entry.Name)
		}
		refs := model.FileReferences
		if !strings.HasSuffix(refs.Moc, ".moc3") || len(refs.Textures) == 0 {
			return fmt.Errorf("模型入口缺少 moc3 或纹理引用")
		}
		names := append([]string{refs.Moc}, refs.Textures...)
		for _, optional := range []string{refs.Physics, refs.Pose, refs.UserData, refs.DisplayInfo} {
			if optional != "" {
				names = append(names, optional)
			}
		}
		for _, exp := range refs.Expressions {
			names = append(names, exp.File)
		}
		for _, group := range refs.Motions {
			for _, motion := range group {
				names = append(names, motion.File)
			}
		}
		for _, name := range names {
			f := files[path.Join(path.Dir(entry.Name), name)]
			if !fs.ValidPath(strings.TrimPrefix(name, "./")) || strings.ContainsAny(name, `\:`) || f == nil || f.UncompressedSize64 == 0 {
				return fmt.Errorf("模型资源无效、缺失或为空: %s", name)
			}
		}
		read := func(name string) ([]byte, error) {
			return fs.ReadFile(archive, path.Join(path.Dir(entry.Name), name))
		}
		moc, err := read(refs.Moc)
		if err != nil || validateArchiveMoc3(moc) != nil {
			return fmt.Errorf("moc3 基本结构损坏: %s", refs.Moc)
		}
		for _, texture := range refs.Textures {
			raw, err := read(texture)
			if err != nil {
				return fmt.Errorf("纹理无法读取: %s", texture)
			}
			if _, err := png.Decode(bytes.NewReader(raw)); err != nil {
				return fmt.Errorf("纹理 PNG 解码失败: %s", texture)
			}
		}
		for _, group := range refs.Motions {
			for _, ref := range group {
				raw, err := read(ref.File)
				var motion struct {
					Version int
					Meta    struct{ Duration float64 }
					Curves  []struct {
						Id       string
						Segments []float64
					}
				}
				if err != nil || json.Unmarshal(raw, &motion) != nil || motion.Version != 3 || motion.Meta.Duration <= 0 || len(motion.Curves) == 0 {
					return fmt.Errorf("动作 JSON 无效: %s", ref.File)
				}
				for _, curve := range motion.Curves {
					if curve.Id == "" || len(curve.Segments) < 2 {
						return fmt.Errorf("动作曲线为空: %s", ref.File)
					}
				}
			}
		}
	}
	return nil
}

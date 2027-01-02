//go:build windows

// Standalone Windows launcher for the reversible garment-lining operation.
// Build this file explicitly, alongside studio_cloth_lining.py.
package main

import (
	"bytes"
	_ "embed"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"unicode/utf16"
	"unsafe"
)

//go:embed studio_cloth_lining.py
var liningScript []byte

const (
	title     = "Pygmalion Studio · 衣物补画"
	studioExe = "pygmalion-studio.exe"
)

// OPENFILENAMEW uses pointer-sized handles and the platform C alignment.
type openFileName struct {
	size                   uint32
	owner, instance        uintptr
	filter, customFilter   *uint16
	maxCustomFilter, index uint32
	file                   *uint16
	maxFile                uint32
	fileTitle              *uint16
	maxFileTitle           uint32
	initialDir, title      *uint16
	flags                  uint32
	fileOffset, extension  uint16
	defaultExtension       *uint16
	customData, hook       uintptr
	template               *uint16
	reserved               uintptr
	reservedValue, flagsEx uint32
}

func systemDLL(name string) *syscall.LazyDLL {
	return syscall.NewLazyDLL(filepath.Join(os.Getenv("SystemRoot"), "System32", name))
}

func message(text string, icon uintptr) {
	body, _ := syscall.UTF16PtrFromString(strings.ReplaceAll(text, "\x00", ""))
	caption, _ := syscall.UTF16PtrFromString(title)
	systemDLL("user32.dll").NewProc("MessageBoxW").Call(
		0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(caption)), icon)
}

func choose(caption, description, pattern string) (string, error) {
	lib := systemDLL("comdlg32.dll")
	// The common dialog expects a doubly terminated UTF-16 filter list.
	filter := utf16.Encode([]rune(description + "\x00" + pattern + "\x00\x00"))
	buf := make([]uint16, 32768)
	label, err := syscall.UTF16PtrFromString(caption)
	if err != nil {
		return "", err
	}
	dlg := openFileName{
		filter: &filter[0], index: 1, file: &buf[0], maxFile: uint32(len(buf)), title: label,
		// Explorer UI, existing file and directory, preserve cwd, hide read-only checkbox.
		flags: 0x00080000 | 0x00001000 | 0x00000800 | 0x00000008 | 0x00000004,
	}
	dlg.size = uint32(unsafe.Sizeof(dlg))
	ok, _, _ := lib.NewProc("GetOpenFileNameW").Call(uintptr(unsafe.Pointer(&dlg)))
	runtime.KeepAlive(dlg)
	if ok == 0 {
		code, _, _ := lib.NewProc("CommDlgExtendedError").Call()
		if code != 0 {
			return "", fmt.Errorf("无法显示文件选择窗口（错误码 0x%X）", code)
		}
		return "", nil // user cancelled
	}
	return syscall.UTF16ToString(buf), nil
}

func regular(path string) bool {
	meta, err := os.Stat(path)
	return err == nil && meta.Mode().IsRegular()
}

func studioPython(root string) (string, error) {
	if root == "" {
		return "", errors.New("未找到 Pygmalion Studio 安装目录")
	}
	root, err := filepath.Abs(root)
	if err != nil {
		return "", err
	}
	python := filepath.Join(root, "python", "python.exe")
	if !regular(filepath.Join(root, studioExe)) || !regular(python) {
		return "", fmt.Errorf("未找到完整的 Pygmalion Studio 及其随附的 Python 运行环境。\n%s", root)
	}
	return python, nil
}

func chooseStudio() (string, error) {
	if local := os.Getenv("LOCALAPPDATA"); filepath.IsAbs(local) {
		root := filepath.Join(local, "Programs", "Pygmalion Studio")
		if _, err := studioPython(root); err == nil {
			return root, nil
		}
	}
	exe, err := choose("请选择已安装的 Pygmalion Studio 主程序", "Pygmalion Studio 主程序", studioExe)
	if err != nil || exe == "" {
		return "", err
	}
	if !strings.EqualFold(filepath.Base(exe), studioExe) {
		return "", errors.New("请在安装目录中选择 pygmalion-studio.exe")
	}
	return filepath.Dir(exe), nil
}

func run(root, input, output string) (string, error) {
	python, err := studioPython(root)
	if err != nil {
		return "", err
	}
	input, err = filepath.Abs(input)
	if err != nil || !strings.EqualFold(filepath.Base(input), "layers.json") || !regular(input) {
		return "", errors.New("请选择首次自动分层文件夹中的 layers.json，或将该文件拖到补画工具上。")
	}
	// The only executable is the installed interpreter. Input is always an
	// absolute data argument. No shell, temporary script or input-side imports.
	args := []string{"-I", "-B", "-X", "utf8", "-", input}
	if output != "" {
		output, err = filepath.Abs(output)
		if err != nil {
			return "", err
		}
		args = append(args, "--output", output)
	}
	cmd := exec.Command(python, args...)
	cmd.Dir = filepath.Dir(python)
	cmd.Stdin = bytes.NewReader(liningScript)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	result, err := cmd.Output()
	if err != nil {
		detail := err.Error()
		var status *exec.ExitError
		if errors.As(err, &status) {
			if stderr := strings.TrimSpace(string(status.Stderr)); stderr != "" {
				detail = stderr
				if i := strings.LastIndex(stderr, ": error: "); i >= 0 {
					detail = stderr[i+len(": error: "):]
				}
			}
		}
		return "", fmt.Errorf("补画失败。请检查原始分层及输出位置。\n\n%s", detail)
	}
	path := strings.TrimSpace(string(result))
	if !filepath.IsAbs(path) || !strings.EqualFold(filepath.Base(path), "layers.json") ||
		!regular(path) || !regular(filepath.Join(filepath.Dir(path), "clothes_top_lining.png")) {
		return "", errors.New("补画程序已结束，但未找到可用的分层清单和上衣衬底。")
	}
	return path, nil
}

func interactive(args []string) error {
	var input string
	switch len(args) {
	case 0:
		path, err := choose("选择首次自动分层结果", "分层清单 (layers.json)", "layers.json")
		if err != nil || path == "" {
			return err
		}
		input = path
	case 1:
		input = args[0]
	default:
		return errors.New("每次请只拖入一个 layers.json 文件。")
	}
	root, err := chooseStudio()
	if err != nil || root == "" {
		return err
	}
	result, err := run(root, input, "")
	if err != nil {
		return err
	}
	message("已生成带上衣衬底的新分层副本，原始文件保持不变。\n\n请在 Pygmalion Studio 中选择「打开已保存图层」，或将下方文件拖入工作台。请检查转头和抬手时的衣物边缘。\n\n"+result, 0x40)
	return nil
}

func main() {
	args := os.Args[1:]
	if len(args) > 0 && args[0] == "--check" {
		if len(args) != 4 || args[3] == "" {
			fmt.Println("用法：--check <Studio 安装目录> <layers.json> <新输出目录>")
			os.Exit(2)
		}
		result, err := run(args[1], args[2], args[3])
		if err != nil {
			fmt.Println(err)
			os.Exit(1)
		}
		fmt.Println(result)
		return
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if err := interactive(args); err != nil {
		message(err.Error(), 0x10)
		os.Exit(1)
	}
}

//go:build windows

package services

import (
	"os/exec"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

func configurePythonProcess(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{
		HideWindow:    true,
		CreationFlags: windows.CREATE_NEW_PROCESS_GROUP,
	}
}

func killPythonProcess(cmd *exec.Cmd) {
	if cmd.Process == nil {
		return
	}
	root := uint32(cmd.Process.Pid)
	// Snapshot before terminating the parent. Descendants can inherit its
	// stdout handles and keep Cmd.Wait blocked after the parent has exited.
	children := make(map[uint32][]uint32)
	snapshot, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err == nil {
		defer windows.CloseHandle(snapshot)
		entry := windows.ProcessEntry32{Size: uint32(unsafe.Sizeof(windows.ProcessEntry32{}))}
		for err = windows.Process32First(snapshot, &entry); err == nil; err = windows.Process32Next(snapshot, &entry) {
			children[entry.ParentProcessID] = append(children[entry.ParentProcessID], entry.ProcessID)
		}
	}
	// Stop new children being spawned while releasing the existing tree.
	_ = cmd.Process.Kill()
	seen := map[uint32]bool{root: true}
	var terminate func(uint32)
	terminate = func(parent uint32) {
		for _, pid := range children[parent] {
			if seen[pid] {
				continue
			}
			seen[pid] = true
			terminate(pid)
			handle, openErr := windows.OpenProcess(windows.PROCESS_TERMINATE, false, pid)
			if openErr == nil {
				_ = windows.TerminateProcess(handle, 1)
				_ = windows.CloseHandle(handle)
			}
		}
	}
	terminate(root)
}

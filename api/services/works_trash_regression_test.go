package services

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func TestWorkRecordPersistenceErrors(t *testing.T) {
	for _, operation := range []string{"trash", "restore", "purge"} {
		for _, blocked := range []string{"history", "trash"} {
			if operation == "purge" && blocked == "history" {
				continue
			}
			t.Run(operation+"/"+blocked, func(t *testing.T) {
				cfg := historyTestConfig(t)
				record := trashTestWork(t, cfg, "persistence")
				id := trashWorkID(t, record)
				if operation != "trash" {
					if err := TrashWork(cfg, id); err != nil {
						t.Fatal(err)
					}
				}
				historyBefore := readGenerationHistory(cfg)
				trashBefore := readTrash(cfg)
				latestBefore, latestErr := os.ReadFile(latestGenerationPath(cfg))
				path := generationsHistoryPath(cfg)
				if blocked == "trash" {
					path = generationsTrashPath(cfg)
				}
				rename := workRecordRename
				workRecordRename = func(old, next string) error {
					if next == path {
						return os.ErrPermission
					}
					return rename(old, next)
				}
				t.Cleanup(func() { workRecordRename = rename })
				var err error
				switch operation {
				case "trash":
					err = TrashWork(cfg, id)
				case "restore":
					var restored map[string]interface{}
					restored, err = RestoreWork(cfg, id)
					if restored != nil {
						t.Fatalf("失败时返回了恢复记录: %v", restored)
					}
				case "purge":
					var plan *PurgePlan
					plan, err = PurgeWork(cfg, id, true)
					if plan == nil {
						t.Fatal("持久化失败时缺少删除结果")
					}
				}
				if err == nil {
					t.Fatal("持久化失败必须返回错误")
				}
				if got := readGenerationHistory(cfg); !reflect.DeepEqual(got, historyBefore) {
					t.Fatalf("失败后历史改变: %v", got)
				}
				if got := readTrash(cfg); !reflect.DeepEqual(got, trashBefore) {
					t.Fatalf("失败后回收站改变: %v", got)
				}
				latestAfter, afterErr := os.ReadFile(latestGenerationPath(cfg))
				if string(latestAfter) != string(latestBefore) || os.IsNotExist(latestErr) != os.IsNotExist(afterErr) {
					t.Fatal("失败后 latest 改变")
				}
				workRecordRename = rename
				switch operation {
				case "trash":
					err = TrashWork(cfg, id)
				case "restore":
					_, err = RestoreWork(cfg, id)
				case "purge":
					_, err = PurgeWork(cfg, id, true)
				}
				if err != nil {
					t.Fatalf("解除写入阻塞后重试失败: %v", err)
				}
			})
		}
	}
}

func TestWriteWorkRecordsReportsFailures(t *testing.T) {
	for _, failure := range []string{"marshal", "mkdir", "write", "rename"} {
		t.Run(failure, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "records.json")
			items := []map[string]interface{}{{"id": "work"}}
			switch failure {
			case "marshal":
				items[0]["invalid"] = make(chan int)
			case "mkdir":
				if err := os.WriteFile(path, []byte("x"), 0o644); err != nil {
					t.Fatal(err)
				}
				path = filepath.Join(path, "records.json")
			case "write":
				create := workRecordCreateTemp
				workRecordCreateTemp = func(dir, pattern string) (*os.File, error) { return nil, os.ErrPermission }
				t.Cleanup(func() { workRecordCreateTemp = create })
			case "rename":
				if err := os.Mkdir(path, 0o755); err != nil {
					t.Fatal(err)
				}
			}
			if err := writeWorkRecords(path, items); err == nil {
				t.Fatal("写入失败必须返回错误")
			}
			if failure == "rename" {
				files, err := filepath.Glob(filepath.Join(filepath.Dir(path), ".work-records-*.tmp"))
				if err != nil || len(files) != 0 {
					t.Fatalf("rename 失败留下临时文件: %v %v", files, err)
				}
			}
		})
	}
}

func TestWorkMutationsRejectUnreadableRecords(t *testing.T) {
	for _, operation := range []string{"trash", "restore", "plan", "purge"} {
		for _, file := range []string{generationsHistoryFileName, generationsTrashFileName} {
			t.Run(operation+"/"+file, func(t *testing.T) {
				cfg := historyTestConfig(t)
				record := trashTestWork(t, cfg, "corrupt")
				id := trashWorkID(t, record)
				if operation != "trash" {
					if err := TrashWork(cfg, id); err != nil {
						t.Fatal(err)
					}
				}
				path := filepath.Join(cfg.Output.BaseDir, file)
				if err := os.WriteFile(path, []byte("{broken"), 0o644); err != nil {
					t.Fatal(err)
				}
				var err error
				switch operation {
				case "trash":
					err = TrashWork(cfg, id)
				case "restore":
					_, err = RestoreWork(cfg, id)
				case "plan":
					_, err = PlanPurge(cfg, id)
				case "purge":
					_, err = PurgeWork(cfg, id, true)
				}
				if err == nil {
					t.Fatal("损坏记录必须返回错误")
				}
				data, err := os.ReadFile(path)
				if err != nil || string(data) != "{broken" {
					t.Fatalf("损坏记录被覆盖: %q, %v", data, err)
				}
				if _, err := os.Stat(stringField(record, "psd_path")); err != nil {
					t.Fatalf("读取失败后产物被删除: %v", err)
				}
			})
		}
	}
}

func TestPurgeProtectsDirectoryContents(t *testing.T) {
	for _, contents := range []string{"source", "source_alias", "weight", "weight_uppercase", "shared_directory"} {
		t.Run(contents, func(t *testing.T) {
			cfg := historyTestConfig(t)
			record := trashTestWork(t, cfg, "protected")
			id := trashWorkID(t, record)
			layers := stringField(record, "layers_dir")
			protected := filepath.Join(layers, "nested", "source.png")
			reason := "来源图"
			switch contents {
			case "source_alias":
				protected = layers
			case "weight":
				protected = filepath.Join(layers, "nested", "model.safetensors")
				reason = "权重"
			case "weight_uppercase":
				protected = filepath.Join(layers, "nested", "MODEL.PTH")
				reason = "权重"
			case "shared_directory":
				protected = filepath.Join(layers, "nested", "weights", "metadata.json")
				reason = "共享"
			}
			if contents != "source_alias" {
				if err := os.MkdirAll(filepath.Dir(protected), 0o755); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(protected, []byte("protected"), 0o644); err != nil {
					t.Fatal(err)
				}
			}
			if strings.HasPrefix(contents, "source") {
				history := readGenerationHistory(cfg)
				history[0]["image_path"] = protected
				writeGenerationHistory(cfg, history)
			}
			if err := TrashWork(cfg, id); err != nil {
				t.Fatal(err)
			}
			plan, err := PlanPurge(cfg, id)
			if err != nil {
				t.Fatal(err)
			}
			if coveredBy(candidatePaths(plan.Deletable), protected) {
				t.Fatalf("受保护文件被可删目录覆盖: %+v", plan.Deletable)
			}
			if got := protectedReason(plan.Protected, layers); !strings.Contains(got, reason) {
				t.Fatalf("目录保护理由 = %q，应包含 %q", got, reason)
			}
			if _, err := PurgeWork(cfg, id, true); err != nil {
				t.Fatal(err)
			}
			if _, err := os.Stat(protected); err != nil {
				t.Fatalf("受保护内容被删除: %v", err)
			}
			if _, err := os.Stat(stringField(record, "psd_path")); !os.IsNotExist(err) {
				t.Fatalf("专属 PSD 未清理: %v", err)
			}
		})
	}
}

func TestPurgeFailureRetainsRecordForRetry(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "retry")
	id := trashWorkID(t, record)
	psd := stringField(record, "psd_path")
	if err := os.Remove(psd); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(psd, 0o755); err != nil {
		t.Fatal(err)
	}
	child := filepath.Join(psd, "child")
	if err := os.WriteFile(child, []byte("x"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := TrashWork(cfg, id); err != nil {
		t.Fatal(err)
	}
	plan, err := PurgeWork(cfg, id, true)
	if err == nil || plan == nil || len(plan.Failed) != 1 || plan.Failed[0].Path != psd {
		t.Fatalf("删除失败结果不正确: %+v, %v", plan, err)
	}
	if items := readTrash(cfg); len(items) != 1 || workIDFor(items[0]) != id {
		t.Fatalf("删除失败后记录丢失: %v", items)
	}
	if err := os.Remove(child); err != nil {
		t.Fatal(err)
	}
	if _, err := PurgeWork(cfg, id, true); err != nil {
		t.Fatalf("重试失败: %v", err)
	}
	data, err := os.ReadFile(generationsTrashPath(cfg))
	if err != nil {
		t.Fatal(err)
	}
	var items []map[string]interface{}
	if err := json.Unmarshal(data, &items); err != nil || len(items) != 0 {
		t.Fatalf("重试后记录未清理: %s, %v", data, err)
	}
}

func TestPurgeProtectsSourceAliasedAsArtifact(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "source_alias")
	id := trashWorkID(t, record)
	history := readGenerationHistory(cfg)
	history[0]["psd_path"] = stringField(record, "image_path")
	writeGenerationHistory(cfg, history)
	if err := TrashWork(cfg, id); err != nil {
		t.Fatal(err)
	}
	plan, err := PurgeWork(cfg, id, true)
	if err != nil {
		t.Fatal(err)
	}
	image := stringField(record, "image_path")
	if coveredBy(candidatePaths(plan.Deletable), image) {
		t.Fatalf("来源图作为产物候选被删除: %+v", plan)
	}
	if _, err := os.Stat(image); err != nil {
		t.Fatal(err)
	}
}

func TestPurgeProtectsSymlinkContents(t *testing.T) {
	cfg := historyTestConfig(t)
	record := trashTestWork(t, cfg, "symlink")
	id := trashWorkID(t, record)
	layers := stringField(record, "layers_dir")
	link := filepath.Join(layers, "linked")
	if err := os.Symlink(t.TempDir(), link); err != nil {
		t.Skipf("环境不支持符号链接: %v", err)
	}
	if err := TrashWork(cfg, id); err != nil {
		t.Fatal(err)
	}
	plan, err := PurgeWork(cfg, id, true)
	if err != nil {
		t.Fatal(err)
	}
	if reason := protectedReason(plan.Protected, layers); !strings.Contains(reason, "符号链接") {
		t.Fatalf("符号链接目录未受保护: %+v", plan)
	}
	if _, err := os.Lstat(link); err != nil {
		t.Fatal(err)
	}
}

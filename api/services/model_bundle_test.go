package services

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func bundleFixture(t *testing.T, handler http.HandlerFunc) (*ModelDownloader, OptionalComponent) {
	t.Helper()
	server := httptest.NewServer(handler)
	t.Cleanup(server.Close)
	content := []byte("verified model payload")
	hash := sha256.Sum256(content)
	component := OptionalComponent{Name: "fixture", RelPath: "fixture", License: "fixture-license", Files: []OptionalModelFile{
		{File: "nested/model.bin", URL: server.URL + "/model", Size: int64(len(content)), SHA256: hex.EncodeToString(hash[:])},
	}}
	saved := optionalRegistry
	optionalRegistry = []OptionalComponent{component}
	t.Cleanup(func() { optionalRegistry = saved })
	return NewModelDownloader(t.TempDir()), component
}

func waitBundle(t *testing.T, m *ModelDownloader, name string) DownloadState {
	t.Helper()
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		m.mu.Lock()
		_, running := m.jobs[name]
		state := m.states[name]
		m.mu.Unlock()
		if !running {
			return state
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatal("download did not finish")
	return DownloadState{}
}

func TestReadOnlyBundledModelsAreVerifiedWithoutCacheWrites(t *testing.T) {
	var requests atomic.Int32
	_, component := bundleFixture(t, func(w http.ResponseWriter, r *http.Request) { requests.Add(1) })
	bundled := t.TempDir()
	path := filepath.Join(bundled, "fixture", "nested", "model.bin")
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte("verified model payload"), 0400); err != nil {
		t.Fatal(err)
	}
	cache := filepath.Join(t.TempDir(), "not-created")
	m := NewModelDownloader(cache, bundled)
	if got := m.List()[0]; got["state"] != "ready" || got["verified"] != true {
		t.Fatalf("%v", got)
	}
	if err := m.StartWithLicense(component.Name, component.License); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(cache); !os.IsNotExist(err) {
		t.Fatalf("unexpected cache writes: %v", err)
	}
	if requests.Load() != 0 {
		t.Fatal("bundled model must remain offline")
	}
	if err := os.Chmod(path, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte("damaged"), 0600); err != nil {
		t.Fatal(err)
	}
	if m.Status(component.Name).State != "error" {
		t.Fatal("corrupt bundled model reported ready")
	}
}

func TestModelBundleLicenseResumeAndCorruption(t *testing.T) {
	var requestedRange string
	m, c := bundleFixture(t, func(w http.ResponseWriter, r *http.Request) {
		requestedRange = r.Header.Get("Range")
		payload := "verified model payload"
		if requestedRange == "bytes=8-" {
			w.Header().Set("Content-Range", fmt.Sprintf("bytes 8-%d/%d", len(payload)-1, len(payload)))
			w.WriteHeader(http.StatusPartialContent)
			payload = payload[8:]
		}
		fmt.Fprint(w, payload)
	})
	if err := m.Start(c.Name); err == nil {
		t.Fatal("license must be acknowledged")
	}
	path := filepath.Join(m.baseDir, "fixture", "nested", "model.bin")
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path+".part", []byte("verified"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := m.StartWithLicense(c.Name, c.License); err != nil {
		t.Fatal(err)
	}
	if state := waitBundle(t, m, c.Name); state.State != "ready" {
		t.Fatalf("%+v", state)
	}
	if requestedRange != "bytes=8-" {
		t.Fatalf("missing range: %q", requestedRange)
	}
	if got := m.List()[0]; got["verified"] != true {
		t.Fatalf("%v", got)
	}
	if err := os.WriteFile(path, []byte("changed model payload!"), 0600); err != nil {
		t.Fatal(err)
	}
	if state := m.Status(c.Name); state.State != "error" {
		t.Fatalf("stale ready: %+v", state)
	}
	if got := m.List()[0]; got["verified"] != false || got["state"] != "error" {
		t.Fatalf("%v", got)
	}
}

func TestModelBundleHTTPAndHashFailures(t *testing.T) {
	for _, scenario := range []string{"404", "wrong-hash", "too-large", "short", "wrong-range"} {
		t.Run(scenario, func(t *testing.T) {
			m, c := bundleFixture(t, func(w http.ResponseWriter, r *http.Request) {
				switch scenario {
				case "404":
					http.Error(w, "missing", 404)
				case "wrong-hash":
					fmt.Fprint(w, strings.Repeat("x", 22))
				case "too-large":
					fmt.Fprint(w, strings.Repeat("x", 23))
				case "short":
					fmt.Fprint(w, "short")
				case "wrong-range":
					w.Header().Set("Content-Range", "bytes 0-21/22")
					w.WriteHeader(http.StatusPartialContent)
					fmt.Fprint(w, "verified model payload")
				}
			})
			path := filepath.Join(m.baseDir, "fixture", "nested", "model.bin")
			if scenario == "wrong-range" {
				if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(path+".part", []byte("verified"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			if err := m.StartWithLicense(c.Name, c.License); err != nil {
				t.Fatal(err)
			}
			if state := waitBundle(t, m, c.Name); state.State != "error" {
				t.Fatalf("%+v", state)
			}
			if _, err := os.Stat(path); !os.IsNotExist(err) {
				t.Fatal("invalid model was committed")
			}
		})
	}
}

func TestModelBundleRejectsUnsafePaths(t *testing.T) {
	m := NewModelDownloader(t.TempDir())
	for _, path := range []string{"", "../escape", "a/../../escape", "C:/escape"} {
		if _, err := m.modelPath(path); err == nil {
			t.Fatalf("accepted %q", path)
		}
	}
}

func TestModelBundleCommitsVerifiedCompletePartialWithoutNetwork(t *testing.T) {
	var requests atomic.Int32
	m, c := bundleFixture(t, func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		http.Error(w, "unexpected", 500)
	})
	path := filepath.Join(m.baseDir, "fixture", "nested", "model.bin")
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path+".part", []byte("verified model payload"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := m.StartWithLicense(c.Name, c.License); err != nil {
		t.Fatal(err)
	}
	if state := waitBundle(t, m, c.Name); state.State != "ready" {
		t.Fatalf("%+v", state)
	}
	if requests.Load() != 0 {
		t.Fatal("complete verified file was downloaded again")
	}
}

func TestModelBundleCancellationRetainsAndResumesPartial(t *testing.T) {
	var requests atomic.Int32
	m, c := bundleFixture(t, func(w http.ResponseWriter, r *http.Request) {
		if requests.Add(1) == 1 {
			fmt.Fprint(w, "verified")
			w.(http.Flusher).Flush()
			<-r.Context().Done()
			return
		}
		if r.Header.Get("Range") != "bytes=8-" {
			t.Errorf("unexpected resume range %q", r.Header.Get("Range"))
		}
		w.Header().Set("Content-Range", "bytes 8-21/22")
		w.WriteHeader(http.StatusPartialContent)
		fmt.Fprint(w, " model payload")
	})
	if err := m.StartWithLicense(c.Name, c.License); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(m.baseDir, "fixture", "nested", "model.bin.part")
	deadline := time.Now().Add(5 * time.Second)
	for {
		if info, err := os.Stat(path); err == nil && info.Size() == 8 {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("partial download did not arrive")
		}
		time.Sleep(5 * time.Millisecond)
	}
	m.Cancel(c.Name)
	if state := waitBundle(t, m, c.Name); state.State != "cancelled" {
		t.Fatalf("%+v", state)
	}
	if info, err := os.Stat(path); err != nil || info.Size() != 8 {
		t.Fatalf("partial lost: %v", err)
	}
	if err := m.StartWithLicense(c.Name, c.License); err != nil {
		t.Fatal(err)
	}
	if state := waitBundle(t, m, c.Name); state.State != "ready" {
		t.Fatalf("%+v", state)
	}
}

func TestSD15ManifestMatchesPythonAndIsPinned(t *testing.T) {
	data, err := os.ReadFile(filepath.Join("..", "..", "core", "segment_engine", "sd15_manifest.json"))
	if err != nil {
		t.Fatal(err)
	}
	if string(data) != string(sd15ModelManifest) {
		t.Fatal("Go and Python manifests differ")
	}
	data, err = os.ReadFile(filepath.Join("..", "..", "core", "segment_engine", "anime_body_manifest.json"))
	if err != nil || string(data) != string(animeBodyManifest) {
		t.Fatal("Go and Python anime manifests differ")
	}
	expectedCounts := map[string]int{"sd15-inpaint": 17, "anime-body": 4, "lama": 1, "schp": 1, "sam2": 4}
	catalog := optionalModelCatalog()
	if len(catalog) != len(expectedCounts) {
		t.Fatalf("unexpected optional catalog size: %d", len(catalog))
	}
	for _, c := range catalog {
		expected, known := expectedCounts[c.Name]
		if !known || len(c.Files) != expected {
			t.Fatalf("unexpected/incomplete model bundle %s (%d files)", c.Name, len(c.Files))
		}
		if c.Label == "" || c.License == "" || c.LicenseURL == "" {
			t.Fatalf("incomplete optional model metadata: %+v", c)
		}
		for _, file := range c.Files {
			if len(file.SHA256) != 64 || file.Size <= 0 || !strings.HasPrefix(file.URL, "https://") || file.File == "" {
				t.Fatalf("unverified file %+v in %s", file, c.Name)
			}
			switch c.Name {
			case "anime-body":
				if !strings.Contains(file.URL, "/24yearsold/l2d_sam_iter2/resolve/0b0608310fb7a89e32ecd7397147a249540cf1e7/") {
					t.Fatalf("unpinned %s", file.URL)
				}
			case "sam2":
				if !strings.Contains(file.URL, "/resolve/b9034919d2d898944252ac8984061e0efa48ed21/") {
					t.Fatalf("unpinned %s", file.URL)
				}
			default:
				if !strings.Contains(file.URL, "/resolve/") &&
					!strings.Contains(file.URL, "8a4288a76071f7280aedbdb3253bdb9e9d5d84bb") &&
					!strings.Contains(file.URL, "14d42d09bffd871b1666a084fc954a50cff72ac0") {
					t.Fatalf("unpinned %s", file.URL)
				}
			}
		}
	}
}

package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"live2d-api/config"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"live2d-api/handlers"
)

const desktopTestToken = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

func TestDesktopManagedAuthentication(t *testing.T) {
	next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(204) })
	h := desktopManagedHandler(next, 18437, desktopTestToken)
	for _, tc := range []struct {
		name, method, path, host, origin, cookie, auth, site string
		want                                                 int
	}{
		{name: "health bearer", method: "GET", path: "/__desktop/health", auth: "Bearer " + desktopTestToken, want: 200},
		{name: "health unauthenticated", method: "GET", path: "/__desktop/health", want: 401},
		{name: "health cookie insufficient", method: "GET", path: "/__desktop/health", cookie: desktopTestToken, want: 401},
		{name: "health wrong method", method: "POST", path: "/__desktop/health", auth: "Bearer " + desktopTestToken, want: 405},
		{name: "wrong host port", method: "GET", path: "/__desktop/health", host: "127.0.0.1:18438", auth: "Bearer " + desktopTestToken, want: 403},
		{name: "localhost rejected", method: "GET", path: "/api/info", host: "localhost:18437", cookie: desktopTestToken, want: 403},
		{name: "health foreign origin", method: "GET", path: "/__desktop/health", origin: "http://evil.test", auth: "Bearer " + desktopTestToken, want: 403},
		{name: "api cookie", method: "GET", path: "/api/info", cookie: desktopTestToken, want: 204},
		{name: "unauthenticated api", method: "GET", path: "/api/info", want: 401},
		{name: "api bearer insufficient", method: "GET", path: "/api/info", auth: "Bearer " + desktopTestToken, want: 401},
		{name: "same origin post", method: "POST", path: "/api/test", origin: "http://127.0.0.1:18437", cookie: desktopTestToken, want: 204},
		{name: "post without origin", method: "POST", path: "/api/test", cookie: desktopTestToken, want: 403},
		{name: "tauri forbidden", method: "GET", path: "/api/info", origin: "tauri://localhost", cookie: desktopTestToken, want: 403},
		{name: "different local port", method: "GET", path: "/api/info", origin: "http://127.0.0.1:3000", cookie: desktopTestToken, want: 403},
		{name: "cross site without origin", method: "GET", path: "/api/info", site: "cross-site", cookie: desktopTestToken, want: 403},
		{name: "start removed", method: "POST", path: "/__desktop/start", origin: "http://127.0.0.1:18437", cookie: desktopTestToken, want: 404},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest(tc.method, "http://127.0.0.1:18437"+tc.path, nil)
			if tc.host != "" {
				r.Host = tc.host
			}
			if tc.origin != "" {
				r.Header.Set("Origin", tc.origin)
			}
			r.Header.Set("Authorization", tc.auth)
			r.Header.Set("Sec-Fetch-Site", tc.site)
			if tc.cookie != "" {
				r.AddCookie(&http.Cookie{Name: "pygmalion_18437", Value: tc.cookie})
			}
			w := httptest.NewRecorder()
			h.ServeHTTP(w, r)
			if w.Code != tc.want {
				t.Fatalf("status %d, want %d", w.Code, tc.want)
			}
			if tc.want == 200 {
				want := fmt.Sprintf("pygmalion-studio|%s|1|%d", handlers.Version, desktopPID())
				if w.Body.String() != want {
					t.Fatalf("body %q", w.Body.String())
				}
				if w.Header().Get("Content-Length") != fmt.Sprint(len(want)) || w.Header().Get("Content-Type") != "text/plain" || !strings.Contains(w.Header().Get("Cache-Control"), "no-store") {
					t.Fatalf("headers %v", w.Header())
				}
			}
		})
	}
}

func TestDesktopManagedProcess(t *testing.T) {
	if os.Getenv("PYGMALION_TEST_CHILD") == "1" {
		flag.CommandLine = flag.NewFlagSet("desktop-child", flag.ExitOnError)
		for i, arg := range os.Args {
			if arg == "--" {
				os.Args = append([]string{os.Args[0]}, os.Args[i+1:]...)
				break
			}
		}
		main()
		return
	}
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	port := ln.Addr().(*net.TCPAddr).Port
	ln.Close()
	dir := t.TempDir()
	cfg := config.DefaultConfig()
	cfg.DataDir = dir
	cfg.Output.BaseDir = filepath.Join(dir, "output")
	data, _ := json.Marshal(cfg)
	configPath := filepath.Join(dir, "config.json")
	if err := os.WriteFile(configPath, data, 0600); err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command(os.Args[0], "-test.run=^TestDesktopManagedProcess$", "--", "-desktop-managed", "-host", "0.0.0.0", "-port", fmt.Sprint(port), "-config", configPath)
	cmd.Env = append(os.Environ(), "PYGMALION_TEST_CHILD=1")
	stdin, _ := cmd.StdinPipe()
	stdout, _ := cmd.StdoutPipe()
	var stderr bytes.Buffer
	cmd.Stderr = &stderr
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer cmd.Process.Kill()

	io.WriteString(stdin, desktopTestToken+"\n")
	ready := make(chan bool, 1)
	go func() {
		scanner := bufio.NewScanner(stdout)
		found := false
		for scanner.Scan() {
			if scanner.Text() == fmt.Sprintf("PYGMALION_READY:%d", port) {
				found = true
				ready <- true
			}
		}
		if !found {
			ready <- false
		}
	}()
	select {
	case ok := <-ready:
		if !ok {
			t.Fatalf("no readiness signal; stderr=%s", stderr.String())
		}
	case <-time.After(20 * time.Second):
		t.Fatal("readiness timeout")
	}
	client := &http.Client{Timeout: 3 * time.Second}
	req, _ := http.NewRequest("GET", fmt.Sprintf("http://127.0.0.1:%d/__desktop/health", port), nil)
	req.Header.Set("Authorization", "Bearer "+desktopTestToken)
	req.Close = true
	resp, err := client.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(resp.Body)
	resp.Body.Close()
	if string(body) != fmt.Sprintf("pygmalion-studio|%s|1|%d", handlers.Version, cmd.Process.Pid) {
		t.Fatalf("health status %d body %q", resp.StatusCode, string(body))
	}

	// Headless JSON API check: /api/info returns 200 application/json
	req, _ = http.NewRequest("GET", fmt.Sprintf("http://127.0.0.1:%d/api/info", port), nil)
	req.Header.Set("User-Agent", "desktop-test")
	req.AddCookie(&http.Cookie{Name: fmt.Sprintf("pygmalion_%d", port), Value: desktopTestToken})
	resp, err = client.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	body, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != 200 || !strings.Contains(resp.Header.Get("Content-Type"), "application/json") || len(body) == 0 {
		t.Fatalf("expected 200 JSON on /api/info, got status=%d ct=%q", resp.StatusCode, resp.Header.Get("Content-Type"))
	}

	// Zero-local-web check: /studio MUST NOT serve text/html (returns 404 JSON)
	req, _ = http.NewRequest("GET", fmt.Sprintf("http://127.0.0.1:%d/studio", port), nil)
	req.Header.Set("User-Agent", "desktop-test")
	req.AddCookie(&http.Cookie{Name: fmt.Sprintf("pygmalion_%d", port), Value: desktopTestToken})
	resp, err = client.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	_, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != http.StatusNotFound || strings.Contains(resp.Header.Get("Content-Type"), "text/html") {
		t.Fatalf("headless API must return 404 JSON for /studio (never HTML), got status=%d ct=%q", resp.StatusCode, resp.Header.Get("Content-Type"))
	}

	stdin.Close()
	done := make(chan error, 1)
	go func() { done <- cmd.Wait() }()
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("shutdown: %v", err)
		}
	case <-time.After(10 * time.Second):
		t.Fatal("EOF shutdown timeout")
	}
	if strings.Contains(stderr.String(), desktopTestToken) {
		t.Fatal("token logged")
	}
}

func TestDesktopManagedWebSocketAndDuplicateCookie(t *testing.T) {
	h := desktopManagedHandler(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(204) }), 18437, desktopTestToken)
	for _, tc := range []struct {
		origin     string
		duplicates bool
		want       int
	}{{"", false, 403}, {"http://127.0.0.1:3000", false, 403}, {"http://127.0.0.1:18437", false, 204}, {"http://127.0.0.1:18437", true, 401}} {
		req := httptest.NewRequest("GET", "http://127.0.0.1:18437/api/ws", nil)
		req.Header.Set("Upgrade", "websocket")
		if tc.origin != "" {
			req.Header.Set("Origin", tc.origin)
		}
		req.AddCookie(&http.Cookie{Name: "pygmalion_18437", Value: desktopTestToken})
		if tc.duplicates {
			req.AddCookie(&http.Cookie{Name: "pygmalion_18437", Value: desktopTestToken})
		}
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		if w.Code != tc.want {
			t.Fatalf("status %d want %d", w.Code, tc.want)
		}
	}
}

func TestDesktopShutdownCallsCleanup(t *testing.T) {
	server := httptest.NewUnstartedServer(http.NotFoundHandler())
	server.Start()
	cleaned := false
	shutdownDesktopServer(server.Config, func() { cleaned = true })
	defer server.Close()
	if !cleaned {
		t.Fatal("cleanup not called")
	}
	if _, err := server.Client().Get(server.URL); err == nil {
		t.Fatal("listener still accepts requests")
	}
}

func TestDesktopTokenInput(t *testing.T) {
	for _, input := range []string{"", "abc\n", strings.Repeat("g", 64) + "\n", desktopTestToken, desktopTestToken + " \n", strings.Repeat("a", 10000) + "\n"} {
		if _, err := readDesktopToken(bufio.NewReader(strings.NewReader(input))); err == nil {
			t.Fatal("accepted invalid input")
		}
	}
	for _, suffix := range []string{"\n", "\r\n"} {
		r := bufio.NewReader(strings.NewReader(desktopTestToken + suffix + "remaining"))
		token, err := readDesktopToken(r)
		if err != nil || token != desktopTestToken {
			t.Fatalf("token read: %v", err)
		}
		rest, _ := io.ReadAll(r)
		if string(rest) != "remaining" {
			t.Fatal("discarded buffered input")
		}
	}
}

func TestDesktopHealthConnectionClose(t *testing.T) {
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, port, _ := net.SplitHostPort(r.Host)
		var p int
		fmt.Sscan(port, &p)
		desktopManagedHandler(http.NotFoundHandler(), p, desktopTestToken).ServeHTTP(w, r)
	}))
	defer s.Close()
	conn, err := net.Dial("tcp", strings.TrimPrefix(s.URL, "http://"))
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	conn.SetDeadline(time.Now().Add(3 * time.Second))
	fmt.Fprintf(conn, "GET /__desktop/health HTTP/1.1\r\nHost: %s\r\nAuthorization: Bearer %s\r\nConnection: close\r\n\r\n", strings.TrimPrefix(s.URL, "http://"), desktopTestToken)
	resp, err := http.ReadResponse(bufio.NewReader(conn), nil)
	if err != nil {
		t.Fatal(err)
	}
	body, err := io.ReadAll(resp.Body)
	resp.Body.Close()
	if err != nil {
		t.Fatal(err)
	}
	want := fmt.Sprintf("pygmalion-studio|%s|1|%d", handlers.Version, desktopPID())
	if string(body) != want || resp.ContentLength != int64(len(want)) || !resp.Close {
		t.Fatalf("incomplete response: %q", body)
	}
}

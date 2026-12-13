package main

import (
	"bufio"
	"context"
	"crypto/subtle"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	"live2d-api/handlers"
)

func readDesktopToken(input *bufio.Reader) (string, error) {
	line, err := input.ReadSlice('\n')
	if err != nil {
		return "", errors.New("desktop token must be a newline-terminated 64-character hex string")
	}
	token := strings.TrimSuffix(strings.TrimSuffix(string(line), "\n"), "\r")
	if len(token) != 64 {
		return "", errors.New("invalid desktop token length")
	}
	if _, err := hex.DecodeString(token); err != nil {
		return "", errors.New("invalid desktop token encoding")
	}
	return token, nil
}

func desktopPID() int { return os.Getpid() }

func desktopManagedHandler(next http.Handler, port int, token string) http.Handler {
	host := "127.0.0.1:" + strconv.Itoa(port)
	origin := "http://" + host
	cookieName := "pygmalion_" + strconv.Itoa(port)
	matches := func(value string) bool { return subtle.ConstantTimeCompare([]byte(value), []byte(token)) == 1 }
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Pragma", "no-cache")
		w.Header().Set("Referrer-Policy", "no-referrer")
		origins := r.Header.Values("Origin")
		if r.Host != host || len(origins) > 1 || (len(origins) == 1 && origins[0] != origin) || r.Header.Get("Sec-Fetch-Site") == "cross-site" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		if r.URL.Path == "/__desktop/health" {
			if r.Method != http.MethodGet {
				w.WriteHeader(http.StatusMethodNotAllowed)
				return
			}
			values := r.Header.Values("Authorization")
			if len(values) != 1 || !strings.HasPrefix(values[0], "Bearer ") || !matches(strings.TrimPrefix(values[0], "Bearer ")) {
				w.WriteHeader(http.StatusUnauthorized)
				return
			}
			body := fmt.Sprintf("pygmalion-studio|%s|1|%d", handlers.Version, desktopPID())
			w.Header().Set("Content-Type", "text/plain")
			w.Header().Set("Content-Length", strconv.Itoa(len(body)))
			w.WriteHeader(http.StatusOK)
			_, _ = io.WriteString(w, body)
			return
		}
		if r.URL.Path == "/__desktop/start" {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		if (r.Method != http.MethodGet && r.Method != http.MethodHead) || strings.EqualFold(r.Header.Get("Upgrade"), "websocket") {
			if len(origins) != 1 {
				w.WriteHeader(http.StatusForbidden)
				return
			}
		}
		count := 0
		valid := false
		for _, cookie := range r.Cookies() {
			if cookie.Name == cookieName {
				count++
				valid = matches(cookie.Value)
			}
		}
		if count != 1 || !valid {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func shutdownDesktopServer(server *http.Server, cleanup func()) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if err := server.Shutdown(ctx); err != nil {
		_ = server.Close()
	}
	cleanup()
}

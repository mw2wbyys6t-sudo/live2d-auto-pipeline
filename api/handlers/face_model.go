package handlers

import (
    "crypto/sha256"
    "fmt"
    "io"
    "net/http"
    "os"
    "path/filepath"

    "github.com/gin-gonic/gin"
)

// Only serve the pinned public MediaPipe task. The browser decodes the video
// locally, and never sends the video, face crops or landmark data here.
func (h *Handler) FaceLandmarkerModel(c *gin.Context) {
    const name = "face_landmarker.task"
    const digest = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
    roots := filepath.SplitList(h.cfg.Python.ModelsDir)
    if root := h.cfg.Python.ScriptsDir; root != "" {
        roots = append(roots, filepath.Join(root, "models"), filepath.Join(root,".cache","desktop-bundle"))
    }
    for _, root := range roots {
        if root == "" { continue }
        f, err := os.Open(filepath.Join(root, name))
        if err != nil { continue }
        data, err := io.ReadAll(io.LimitReader(f, 4<<20))
        f.Close()
        if err == nil && fmt.Sprintf("%x", sha256.Sum256(data)) == digest {
            c.Header("Cache-Control", "private, max-age=3600")
            c.Header("X-Content-Type-Options", "nosniff")
            c.Data(http.StatusOK, "application/octet-stream", data)
            return
        }
    }
    c.Status(http.StatusNotFound)
}

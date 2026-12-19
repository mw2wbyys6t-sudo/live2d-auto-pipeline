package handlers

import (
	"encoding/json"
	"errors"
	"net/http"
	"os"

	"github.com/gin-gonic/gin"
	"live2d-api/services"
)

// RegisterRigEditorRoutes mounts below the existing authenticated /api group.
func RegisterRigEditorRoutes(api *gin.RouterGroup, svc *services.RigEditorService, pythonPathAndScripts ...string) {
	respond := func(c *gin.Context, state *services.RigEditorState, err error) {
		if err != nil {
			status := http.StatusInternalServerError
			message := "手工编辑存储失败"
			if errors.Is(err, services.ErrRigEditorInvalid) {
				status = http.StatusBadRequest
				message = err.Error()
			}
			if errors.Is(err, os.ErrNotExist) {
				status = http.StatusNotFound
				message = "模型文件不存在"
			}
			c.JSON(status, gin.H{"success": false, "error": message})
			return
		}
		c.JSON(http.StatusOK, gin.H{"success": true, "data": state})
	}
	api.GET("/rig-editor", func(c *gin.Context) { state, err := svc.Load(c.Query("model_url")); respond(c, state, err) })
	api.POST("/rig-editor", func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 32<<20)
		var req struct {
			SourceURL string          `json:"source_url"`
			Document  json.RawMessage `json:"document"`
		}
		if c.ShouldBindJSON(&req) != nil {
			c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "手工编辑请求无效"})
			return
		}
		state, err := svc.Save(req.SourceURL, req.Document)
		respond(c, state, err)
	})
	api.POST("/rig-editor/recompile", func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 1<<20)
		var req struct {
			SourceURL string `json:"source_url"`
		}
		if c.ShouldBindJSON(&req) != nil || req.SourceURL == "" {
			c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "重编译请求无效"})
			return
		}
		pyPath, scriptsDir := "", ""
		if len(pythonPathAndScripts) >= 1 {
			pyPath = pythonPathAndScripts[0]
		}
		if len(pythonPathAndScripts) >= 2 {
			scriptsDir = pythonPathAndScripts[1]
		}
		result, err := svc.Recompile(c.Request.Context(), req.SourceURL, pyPath, scriptsDir)
		if err != nil {
			status := http.StatusInternalServerError
			if errors.Is(err, services.ErrRigEditorInvalid) {
				status = http.StatusBadRequest
			} else if errors.Is(err, os.ErrNotExist) {
				status = http.StatusNotFound
			}
			c.JSON(status, gin.H{"success": false, "error": err.Error()})
			return
		}
		c.JSON(http.StatusOK, gin.H{"success": true, "data": result})
	})
}

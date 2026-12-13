package handlers

import (
	"mime/multipart"
	"net/http"
	"strings"

	"github.com/gin-gonic/gin"
	"live2d-api/models"
	"live2d-api/services"
)

func (h *Handler) RegisterArtworkRoutes(api *gin.RouterGroup) {
	api.POST("/projects/:id/artwork", h.saveManualArtwork)
}

func (h *Handler) saveManualArtwork(c *gin.Context) {
	if !h.projectAvailable(c) {
		return
	}
	if _, err := h.projectSvc.Get(c.Param("id")); err != nil {
		h.projectError(c, err)
		return
	}
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 26<<20)
	file, err := c.FormFile("file")
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "请选择不超过 25MB 的 PNG"})
		return
	}
	if c.Request.MultipartForm != nil {
		defer c.Request.MultipartForm.RemoveAll()
	}
	source, note := strings.TrimSpace(c.PostForm("source")), c.PostForm("note")
	if source == "" || len(source) > 4096 || len(note) > 2000 || !strings.HasSuffix(strings.ToLower(file.Filename), ".png") {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "PNG、来源或修改说明无效"})
		return
	}
	_, layers, err := services.ImportPNGSet(h.cfg, []*multipart.FileHeader{file})
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}
	path := layers[0]["path"].(string)
	version, err := h.projectSvc.AppendManualArtwork(c.Param("id"), source, path, note)
	if err != nil {
		c.JSON(http.StatusInternalServerError, models.Response{Success: false, Error: "PNG 已保存，但项目版本登记失败", Data: gin.H{"path": path, "url": services.OutputURLFor(h.cfg, path), "project_association_failed": true}})
		return
	}
	version["url"] = services.OutputURLFor(h.cfg, path)
	c.JSON(http.StatusCreated, models.Response{Success: true, Data: version})
}

package handlers

import (
	"errors"
	"net/http"
	"strconv"

	"github.com/gin-gonic/gin"
	"live2d-api/services"
)

func (h *Handler) RegisterCubismPreviewRoutes(api *gin.RouterGroup) {
	h.cubismPreview = services.NewCubismPreviewManager(h.cfg)
	respondError := func(c *gin.Context, err error) {
		status := http.StatusUnprocessableEntity
		if errors.Is(err, services.ErrCubismPreviewBusy) {
			status = http.StatusTooManyRequests
		}
		if errors.Is(err, services.ErrCubismPreviewMissing) {
			status = http.StatusGone
		}
		c.JSON(status, gin.H{"success": false, "error": err.Error()})
	}
	api.POST("/cubism-preview/sessions", func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 8192)
		var request struct {
			ModelURL string `json:"model_url"`
			Width    int    `json:"width"`
			Height   int    `json:"height"`
		}
		if c.ShouldBindJSON(&request) != nil {
			c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "原生预览请求无效"})
			return
		}
		manifest, err := services.ResolveCubismPreviewModel(h.cfg, h.production, request.ModelURL)
		if err != nil {
			respondError(c, errors.New("只允许预览当前应用已导入或已生成的模型"))
			return
		}
		info, err := h.cubismPreview.Create(c.Request.Context(), manifest, request.Width, request.Height)
		if err != nil {
			respondError(c, err)
			return
		}
		c.JSON(http.StatusCreated, gin.H{"success": true, "data": info})
	})
	api.POST("/cubism-preview/sessions/:id/frame", func(c *gin.Context) {
		c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 96<<10)
		var request struct {
			Parameters  map[string]float64 `json:"parameters"`
			PixelFormat string             `json:"pixel_format"`
		}
		if c.ShouldBindJSON(&request) != nil {
			c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "原生预览参数无效"})
			return
		}
		if request.PixelFormat == "" {
			request.PixelFormat = "png"
		}
		pixels, index, renderMS, err := h.cubismPreview.FrameFormat(c.Request.Context(), c.Param("id"), request.Parameters, request.PixelFormat)
		if err != nil {
			respondError(c, err)
			return
		}
		c.Header("Cache-Control", "no-store")
		c.Header("X-Cubism-Renderer", "cubism_native")
		c.Header("X-Cubism-Pixel-Format", request.PixelFormat)
		c.Header("X-Cubism-Frame", strconv.Itoa(index))
		c.Header("X-Cubism-Render-Ms", strconv.FormatFloat(renderMS, 'f', 2, 64))
		contentType := "image/png"
		if request.PixelFormat == "rgba_premultiplied_deflate" {
			contentType = "application/zlib"
		}
		c.Data(http.StatusOK, contentType, pixels)
	})
	api.DELETE("/cubism-preview/sessions/:id", func(c *gin.Context) { h.cubismPreview.Remove(c.Param("id")); c.Status(http.StatusNoContent) })
}

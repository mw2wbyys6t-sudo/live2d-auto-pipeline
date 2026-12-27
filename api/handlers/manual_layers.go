package handlers

import (
	"github.com/gin-gonic/gin"
	"live2d-api/services"
	"net/http"
)

func (h *Handler) RegisterManualLayerRoutes(group *gin.RouterGroup) {
	group.POST("/layers/manual", h.SaveManualLayers)
	group.POST("/layers/patch", h.PatchLayer)
	group.POST("/layers/segment", h.PromptedSegment)
}

func (h *Handler) PromptedSegment(c *gin.Context) {
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 32<<20)
	var req services.PromptedSegmentRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"message": "选区请求无效或超过 32 MiB"})
		return
	}
	data, err := h.pythonBridge.PromptedSegment(c.Request.Context(), req)
	if err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"message": err.Error()})
		return
	}
	c.JSON(http.StatusOK, gin.H{"data": data})
}

func (h *Handler) PatchLayer(c *gin.Context) {
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 64<<20)
	var req services.PatchRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"message": "选区请求无效或超过 64 MiB"})
		return
	}
	data, err := h.pythonBridge.PatchLayer(c.Request.Context(), req)
	if err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"message": err.Error()})
		return
	}
	c.JSON(http.StatusOK, gin.H{"data": data})
}

func (h *Handler) SaveManualLayers(c *gin.Context) {
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 96<<20)
	var req services.ManualLayersRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"status": "error", "message": "图层请求无效或超过 96 MiB"})
		return
	}
	result, err := services.SaveManualLayers(h.cfg, req)
	if err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"status": "error", "message": err.Error()})
		return
	}
	c.JSON(http.StatusOK, gin.H{"status": "ok", "data": result})
}

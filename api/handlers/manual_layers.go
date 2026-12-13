package handlers

import (
	"github.com/gin-gonic/gin"
	"live2d-api/services"
	"net/http"
)

func (h *Handler) RegisterManualLayerRoutes(group *gin.RouterGroup) {
	group.POST("/layers/manual", h.SaveManualLayers)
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

package handlers

import (
	"errors"
	"net/http"

	"github.com/gin-gonic/gin"
	"live2d-api/models"
	"live2d-api/services"
)

func (h *Handler) ImportCubismArchive(c *gin.Context) {
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 129<<20)
	upload, err := c.FormFile("file")
	if c.Request.MultipartForm != nil {
		defer c.Request.MultipartForm.RemoveAll()
	}
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "请选择 Live2D 模型 ZIP 文件"})
		return
	}
	result, err := h.pythonBridge.ImportCubismArchive(c.Request.Context(), upload)
	if err != nil {
		status := http.StatusUnprocessableEntity
		if errors.Is(err, services.ErrPythonTimeout) {
			status = http.StatusGatewayTimeout
		}
		c.JSON(status, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusCreated, models.Response{Success: true, Data: result, Message: "模型包已导入，运行与视觉质量仍需验收"})
}

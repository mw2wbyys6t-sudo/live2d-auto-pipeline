package handlers

import (
	"encoding/json"
	"errors"
	"io"
	"net/http"

	"github.com/gin-gonic/gin"
	"live2d-api/models"
	"live2d-api/services"
)

func (h *Handler) projectError(c *gin.Context, err error) {
	status := http.StatusInternalServerError
	message := "项目存储操作失败"
	switch {
	case errors.Is(err, services.ErrInvalidProject):
		status = http.StatusBadRequest
		message = err.Error()
	case errors.Is(err, services.ErrProjectNotFound), errors.Is(err, services.ErrProjectWorkNotFound):
		status = http.StatusNotFound
		message = err.Error()
	}
	c.JSON(status, models.Response{Success: false, Error: message})
}

func decodeProjectRequest(c *gin.Context, dst interface{}) bool {
	decoder := json.NewDecoder(c.Request.Body)
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(dst); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "项目请求字段无效"})
		return false
	}
	if err := decoder.Decode(new(interface{})); err != io.EOF {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "项目请求只能包含一个 JSON 对象"})
		return false
	}
	return true
}

func (h *Handler) projectAvailable(c *gin.Context) bool {
	if h.projectSvc != nil {
		return true
	}
	c.JSON(http.StatusServiceUnavailable, models.Response{Success: false, Error: "项目存储不可用"})
	return false
}

func (h *Handler) ListProjects(c *gin.Context) {
	if !h.projectAvailable(c) {
		return
	}
	projects, err := h.projectSvc.List()
	if err != nil {
		h.projectError(c, err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: gin.H{"projects": projects, "count": len(projects)}})
}

func (h *Handler) GetProject(c *gin.Context) {
	if !h.projectAvailable(c) {
		return
	}
	project, err := h.projectSvc.Get(c.Param("id"))
	if err != nil {
		h.projectError(c, err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: project})
}

func (h *Handler) CreateProject(c *gin.Context) {
	if !h.projectAvailable(c) {
		return
	}
	var req models.CreateProjectRequest
	if !decodeProjectRequest(c, &req) {
		return
	}
	project, created, err := h.projectSvc.CreateOrGet(req)
	if err != nil {
		h.projectError(c, err)
		return
	}
	status := http.StatusOK
	if created {
		status = http.StatusCreated
	}
	c.JSON(status, models.Response{Success: true, Data: project})
}

func (h *Handler) UpdateProject(c *gin.Context) {
	if !h.projectAvailable(c) {
		return
	}
	var req models.UpdateProjectRequest
	if !decodeProjectRequest(c, &req) {
		return
	}
	project, err := h.projectSvc.Update(c.Param("id"), req)
	if err != nil {
		h.projectError(c, err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: project})
}

func (h *Handler) DeleteProject(c *gin.Context) {
	if !h.projectAvailable(c) {
		return
	}
	if err := h.projectSvc.Delete(c.Param("id")); err != nil {
		h.projectError(c, err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true})
}

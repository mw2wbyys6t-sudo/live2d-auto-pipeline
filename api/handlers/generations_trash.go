package handlers

import (
	"net/http"
	"strings"

	"github.com/gin-gonic/gin"

	"live2d-api/models"
	"live2d-api/services"
)

// 作品回收站与永久删除。
//
// 路由刻意用静态子路径（/generations/trash 等）而不是 /generations/:id：
// gin 不允许同一层级既有静态段又有通配参数，而现有 /generations/latest 与
// /generations/models 已经占用了静态段。

// ListTrashedGenerations 回收站列表（GET /api/generations/trash）。
func (h *Handler) ListTrashedGenerations(c *gin.Context) {
	items := services.ListTrash(h.cfg)
	c.JSON(http.StatusOK, models.Response{Success: true, Data: map[string]interface{}{
		"generations": items,
		"count":       len(items),
	}})
}

// TrashGeneration 把作品移入回收站（POST /api/generations/trash）。
// 只动记录，不碰磁盘产物，所以可以原样恢复。
func (h *Handler) TrashGeneration(c *gin.Context) {
	var req models.WorkIDRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	if err := services.TrashWork(h.cfg, req.ID); err != nil {
		c.JSON(http.StatusNotFound, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "已移入回收站"})
}

// RestoreGeneration 从回收站恢复（POST /api/generations/restore）。
func (h *Handler) RestoreGeneration(c *gin.Context) {
	var req models.WorkIDRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "参数错误: " + err.Error()})
		return
	}
	record, err := services.RestoreWork(h.cfg, req.ID)
	if err != nil {
		c.JSON(http.StatusNotFound, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "已恢复", Data: record})
}

// PurgePlanGeneration 预览永久删除会动哪些路径（GET /api/generations/purge-plan?id=）。
// 界面必须先拿这份预览做二次确认，不能直接删。
func (h *Handler) PurgePlanGeneration(c *gin.Context) {
	id := strings.TrimSpace(c.Query("id"))
	plan, err := services.PlanPurge(h.cfg, id)
	if err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: plan})
}

// PurgeGeneration 永久删除（DELETE /api/generations?id=&confirm=true）。
// confirm 缺省或非 true 一律拒绝：永久删除必须二次确认。
func (h *Handler) PurgeGeneration(c *gin.Context) {
	id := strings.TrimSpace(c.Query("id"))
	confirm := strings.EqualFold(strings.TrimSpace(c.Query("confirm")), "true")
	plan, err := services.PurgeWork(h.cfg, id, confirm)
	if err != nil {
		status := http.StatusBadRequest
		if !confirm {
			status = http.StatusPreconditionRequired
		}
		c.JSON(status, models.Response{Success: false, Error: err.Error()})
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Message: "已永久删除", Data: plan})
}

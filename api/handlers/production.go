package handlers

import (
	"errors"
	"log"
	"net/http"
	"path/filepath"
	"strconv"
	"strings"

	"github.com/gin-gonic/gin"
	"live2d-api/models"
	"live2d-api/services"
)

func (h *Handler) RegisterProductionRoutes(api *gin.RouterGroup) {
	queue, err := services.NewProductionQueue(h.cfg, h.pythonBridge.RunProductionStage)
	if err != nil {
		log.Printf("[warn] 生产队列不可用: %v", err)
	} else {
		h.production = queue
	}
	api.GET("/production/jobs", h.listProduction)
	api.POST("/production/jobs", h.createProduction)
	api.GET("/production/jobs/:id", h.getProduction)
	api.POST("/production/jobs/:id/control", h.controlProduction)
	api.POST("/production/jobs/:id/workbench", h.productionWorkbench)
	api.POST("/production/jobs/:id/adopt-layers", h.adoptProductionLayers)
	api.GET("/production/jobs/:id/artifacts/*path", h.productionArtifact)
}

func (h *Handler) adoptProductionLayers(c *gin.Context) {
	if !h.productionAvailable(c) {
		return
	}
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 8192)
	var request struct {
		WorkID    string `json:"work_id"`
		LayersDir string `json:"layers_dir"`
	}
	if err := c.ShouldBindJSON(&request); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "手工版本请求格式无效"})
		return
	}
	job, err := h.production.AdoptManualLayers(c.Param("id"), request.WorkID, request.LayersDir)
	if err != nil {
		h.productionError(c, err)
		return
	}
	c.JSON(http.StatusAccepted, models.Response{Success: true, Data: job})
}

func (h *Handler) productionWorkbench(c *gin.Context) {
	if !h.productionAvailable(c) {
		return
	}
	record, err := h.production.WorkbenchCopy(c.Param("id"))
	if err != nil {
		h.productionError(c, err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: record})
}

func (h *Handler) productionAvailable(c *gin.Context) bool {
	if h.production == nil {
		c.JSON(http.StatusServiceUnavailable, models.Response{Success: false, Error: "生产队列不可用，请检查可写数据目录与日志"})
		return false
	}
	return true
}

func (h *Handler) createProduction(c *gin.Context) {
	if !h.productionAvailable(c) {
		return
	}
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 256<<10)
	var request struct {
		Sources []string                   `json:"sources"`
		Options services.ProductionOptions `json:"options"`
	}
	if err := c.ShouldBindJSON(&request); err != nil || len(request.Sources) == 0 || len(request.Sources) > 100 {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "请提交 1 到 100 个已上传的图片路径"})
		return
	}
	jobs := make([]*services.ProductionJob, 0, len(request.Sources))
	rejected := []map[string]interface{}{}
	for i, source := range request.Sources {
		if !filepath.IsAbs(source) {
			source = filepath.Join(h.cfg.Output.BaseDir, source)
		}
		job, err := h.production.Enqueue(source, request.Options)
		if err != nil {
			rejected = append(rejected, map[string]interface{}{"index": i, "error": err.Error()})
			continue
		}
		jobs = append(jobs, job)
	}
	status := http.StatusAccepted
	if len(jobs) == 0 {
		status = http.StatusUnprocessableEntity
	}
	c.JSON(status, models.Response{Success: len(jobs) > 0, Data: map[string]interface{}{"jobs": jobs, "rejected": rejected}})
}

func (h *Handler) listProduction(c *gin.Context) {
	if !h.productionAvailable(c) {
		return
	}
	jobs, skipped := h.production.List()
	limit, _ := strconv.Atoi(c.DefaultQuery("limit", "100"))
	if limit < 1 || limit > 200 {
		limit = 100
	}
	offset, _ := strconv.Atoi(c.DefaultQuery("offset", "0"))
	if offset < 0 {
		offset = 0
	}
	if offset > len(jobs) {
		offset = len(jobs)
	}
	end := offset + limit
	if end > len(jobs) {
		end = len(jobs)
	}
	items := []map[string]interface{}{}
	measured, cost, qualified, unknown := 0.0, 0.0, 0, 0
	for _, job := range jobs {
		measured += job.MeasuredSeconds
		cost += job.EstimatedComputeCost
		unknown += job.UnmeasuredAttempts
		if job.Qualified {
			qualified++
		}
	}
	for _, job := range jobs[offset:end] {
		items = append(items, map[string]interface{}{"id": job.ID, "name": job.Name, "status": job.Status, "stage": job.Stage, "progress": job.Progress, "options": job.Options, "created_at": job.CreatedAt, "updated_at": job.UpdatedAt, "error": job.Error, "measured_seconds": job.MeasuredSeconds, "estimated_compute_cost": job.EstimatedComputeCost, "qualified": job.Qualified, "attempt_count": len(job.Attempts)})
	}
	var costPerQualified interface{}
	if qualified > 0 {
		costPerQualified = cost / float64(qualified)
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: map[string]interface{}{"jobs": items, "total": len(jobs), "offset": offset, "skipped": skipped, "concurrency": 1, "summary": map[string]interface{}{"measured_seconds": measured, "estimated_compute_cost": cost, "api_cost": 0, "cost_basis": "local_compute_rate_only", "unmeasured_attempts": unknown, "qualified": qualified, "cost_per_qualified": costPerQualified}}})
}

func (h *Handler) productionError(c *gin.Context, err error) {
	status := http.StatusBadRequest
	if errors.Is(err, services.ErrProductionNotFound) {
		status = http.StatusNotFound
	} else if errors.Is(err, services.ErrProductionState) {
		status = http.StatusConflict
	}
	c.JSON(status, models.Response{Success: false, Error: err.Error()})
}

func (h *Handler) getProduction(c *gin.Context) {
	if !h.productionAvailable(c) {
		return
	}
	job, err := h.production.Get(c.Param("id"))
	if err != nil {
		h.productionError(c, err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: job})
}

func (h *Handler) controlProduction(c *gin.Context) {
	if !h.productionAvailable(c) {
		return
	}
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 4096)
	var request struct {
		Action string `json:"action"`
		Value  int    `json:"value"`
	}
	if err := c.ShouldBindJSON(&request); err != nil {
		c.JSON(http.StatusBadRequest, models.Response{Success: false, Error: "任务操作格式不正确"})
		return
	}
	job, err := h.production.Control(c.Param("id"), request.Action, request.Value)
	if err != nil {
		h.productionError(c, err)
		return
	}
	c.JSON(http.StatusOK, models.Response{Success: true, Data: job})
}

func (h *Handler) productionArtifact(c *gin.Context) {
	if !h.productionAvailable(c) {
		return
	}
	relative := strings.TrimPrefix(c.Param("path"), "/")
	path, err := h.production.Artifact(c.Param("id"), relative)
	if err != nil {
		h.productionError(c, err)
		return
	}
	c.Header("Cache-Control", "no-store")
	c.Header("X-Content-Type-Options", "nosniff")
	if strings.HasSuffix(path, ".webm") {
		c.Header("Content-Type", "video/webm")
	}
	if strings.HasSuffix(path, ".zip") || strings.HasSuffix(path, ".psd") {
		c.FileAttachment(path, filepath.Base(path))
	} else {
		c.File(path)
	}
}

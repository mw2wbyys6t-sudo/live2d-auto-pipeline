package handlers

import (
	"errors"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"github.com/gin-gonic/gin"

	"live2d-api/services"
)

// RegisterVoiceRoutes mounts local offline neural TTS, 50-voice catalog, and
// OpenVoice V2 zero-shot voice cloning endpoints under /api/voice.
func (h *Handler) RegisterVoiceRoutes(api *gin.RouterGroup) {
	if h.voiceSvc == nil {
		h.voiceSvc = services.NewVoiceService(h.cfg)
	}
	voice := api.Group("/voice")
	{
		voice.GET("/status", h.VoiceStatus)
		voice.GET("/list", h.VoiceList)
		voice.POST("/synthesize", h.VoiceSynthesize)
		voice.POST("/clone", h.VoiceClone)
		voice.POST("/blend", h.VoiceBlend)
		voice.DELETE("/profiles/:id", h.VoiceDelete)
		voice.GET("/audio/:file", h.VoiceServeAudio)
	}
}

func respondVoiceError(c *gin.Context, err error) {
	switch {
	case errors.Is(err, services.ErrVoiceConsentMissing):
		c.JSON(http.StatusForbidden, gin.H{"success": false, "error": err.Error()})
	case errors.Is(err, services.ErrVoiceInvalidInput):
		c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": err.Error()})
	case errors.Is(err, services.ErrVoiceAudioNotFound):
		c.JSON(http.StatusNotFound, gin.H{"success": false, "error": err.Error()})
	case errors.Is(err, services.ErrPythonTimeout):
		c.JSON(http.StatusGatewayTimeout, gin.H{"success": false, "error": "本地语音合成超时，请缩短文本或稍后重试"})
	default:
		c.JSON(http.StatusUnprocessableEntity, gin.H{"success": false, "error": err.Error()})
	}
}

func (h *Handler) VoiceStatus(c *gin.Context) {
	data, err := h.voiceSvc.Status(c.Request.Context())
	if err != nil {
		respondVoiceError(c, err)
		return
	}
	c.JSON(http.StatusOK, gin.H{"success": true, "data": data})
}

func (h *Handler) VoiceList(c *gin.Context) {
	data, err := h.voiceSvc.ListVoices(c.Request.Context(), c.Query("category"))
	if err != nil {
		respondVoiceError(c, err)
		return
	}
	c.JSON(http.StatusOK, gin.H{"success": true, "data": data})
}

func (h *Handler) VoiceSynthesize(c *gin.Context) {
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 64<<10)
	var req struct {
		Text      string   `json:"text"`
		Voice     string   `json:"voice"`
		Speed     float64  `json:"speed"`
		Tau       *float64 `json:"tau"`
		BaseVoice string   `json:"base_voice"`
	}
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "语音合成请求 JSON 无效"})
		return
	}
	if req.Speed == 0 {
		req.Speed = 1.0
	}
	data, err := h.voiceSvc.Synthesize(c.Request.Context(), req.Text, req.Voice, req.Speed, req.Tau, req.BaseVoice)
	if err != nil {
		respondVoiceError(c, err)
		return
	}
	c.JSON(http.StatusOK, gin.H{"success": true, "data": data})
}

func (h *Handler) VoiceClone(c *gin.Context) {
	consentRaw := strings.ToLower(strings.TrimSpace(c.PostForm("consent_confirmed")))
	consentOK := consentRaw == "true" || consentRaw == "1" || consentRaw == "yes"
	if !consentOK {
		respondVoiceError(c, services.ErrVoiceConsentMissing)
		return
	}
	voiceID := strings.TrimSpace(c.PostForm("voice_id"))
	displayName := strings.TrimSpace(c.PostForm("name"))
	baseVoice := strings.TrimSpace(c.PostForm("base_voice"))
	tau := 0.3
	if rawTau := strings.TrimSpace(c.PostForm("tau")); rawTau != "" {
		if parsed, err := strconv.ParseFloat(rawTau, 64); err == nil {
			tau = parsed
		}
	}

	fh, err := c.FormFile("file")
	if err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "请上传参考音频 WAV 文件（字段名 file）"})
		return
	}
	if fh.Size <= 44 || fh.Size > 25<<20 {
		c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "参考 WAV 文件大小需在 44B–25MB 之间"})
		return
	}
	ext := strings.ToLower(filepath.Ext(fh.Filename))
	if ext != ".wav" {
		c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "当前零样本克隆仅支持本地 WAV 音频文件"})
		return
	}

	src, err := fh.Open()
	if err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "无法读取上传的音频文件"})
		return
	}
	defer src.Close()

	// Verify RIFF/WAVE magic header before saving temp reference audio
	header := make([]byte, 12)
	if _, err := io.ReadFull(src, header); err != nil || string(header[0:4]) != "RIFF" || string(header[8:12]) != "WAVE" {
		c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "上传文件不是有效的 PCM/RIFF WAV 音频"})
		return
	}

	tmpDir, err := os.MkdirTemp("", "pygmalion-voice-ref-*")
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"success": false, "error": "无法创建临时音频目录"})
		return
	}
	defer os.RemoveAll(tmpDir)

	tmpWav := filepath.Join(tmpDir, "reference.wav")
	dst, err := os.Create(tmpWav)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"success": false, "error": "无法写入临时参考音频"})
		return
	}
	if _, err := dst.Write(header); err != nil {
		dst.Close()
		c.JSON(http.StatusInternalServerError, gin.H{"success": false, "error": "写入临时参考音频失败"})
		return
	}
	if _, err := io.Copy(dst, io.LimitReader(src, 25<<20)); err != nil {
		dst.Close()
		c.JSON(http.StatusInternalServerError, gin.H{"success": false, "error": "复制临时参考音频失败"})
		return
	}
	if err := dst.Close(); err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"success": false, "error": "关闭临时参考音频失败"})
		return
	}

	data, err := h.voiceSvc.CloneFromFile(c.Request.Context(), voiceID, displayName, tmpWav, baseVoice, tau, true)
	if err != nil {
		respondVoiceError(c, err)
		return
	}
	c.JSON(http.StatusOK, gin.H{"success": true, "data": data})
}

func (h *Handler) VoiceBlend(c *gin.Context) {
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 32<<10)
	var req struct {
		VoiceID          string  `json:"voice_id"`
		Name             string  `json:"name"`
		SourceA          string  `json:"source_a"`
		SourceB          string  `json:"source_b"`
		Alpha            float64 `json:"alpha"`
		BaseVoice        string  `json:"base_voice"`
		Tau              float64 `json:"tau"`
		ConsentConfirmed bool    `json:"consent_confirmed"`
	}
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"success": false, "error": "音色融合请求 JSON 无效"})
		return
	}
	data, err := h.voiceSvc.BlendVoices(
		c.Request.Context(),
		req.VoiceID,
		req.Name,
		req.SourceA,
		req.SourceB,
		req.Alpha,
		req.BaseVoice,
		req.Tau,
		req.ConsentConfirmed,
	)
	if err != nil {
		respondVoiceError(c, err)
		return
	}
	c.JSON(http.StatusOK, gin.H{"success": true, "data": data})
}

func (h *Handler) VoiceDelete(c *gin.Context) {
	data, err := h.voiceSvc.DeleteVoice(c.Request.Context(), c.Param("id"))
	if err != nil {
		respondVoiceError(c, err)
		return
	}
	c.JSON(http.StatusOK, gin.H{"success": true, "data": data})
}

func (h *Handler) VoiceServeAudio(c *gin.Context) {
	path, err := h.voiceSvc.ResolveAudioFile(c.Param("file"))
	if err != nil {
		respondVoiceError(c, err)
		return
	}
	c.Header("Cache-Control", "no-store")
	c.Header("Content-Type", "audio/wav")
	c.File(path)
}

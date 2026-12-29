package services

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"live2d-api/config"
)

var (
	ErrVoiceInvalidInput   = errors.New("语音请求参数无效")
	ErrVoiceConsentMissing = errors.New("必须显式确认参考音频已获合法授权才能克隆或融合音色")
	ErrVoiceAudioNotFound  = errors.New("语音文件不存在")

	voiceFilePattern = regexp.MustCompile(`^[A-Za-z0-9_-]{1,80}\.wav$`)
)

// VoiceService bridges the Go API server to the local offline Python voice engine
// (scripts/studio_voice.py: Kokoro v1.1 FP32 Apache-2.0 + 50 curated presets +
// OpenVoice V2 ONNX MIT zero-shot voice cloning + 30fps AEIOU lip-sync).
type VoiceService struct {
	cfg    *config.Config
	runner func(ctx context.Context, args []string) (map[string]interface{}, error)
}

func NewVoiceService(cfg *config.Config) *VoiceService {
	svc := &VoiceService{cfg: cfg}
	svc.runner = svc.execVoiceCLI
	return svc
}

// SetRunnerForTest injects a deterministic CLI runner in unit tests.
func (v *VoiceService) SetRunnerForTest(fn func(ctx context.Context, args []string) (map[string]interface{}, error)) {
	v.runner = fn
}

func (v *VoiceService) voicesDir() string {
	root := v.cfg.OptionalDataRoot()
	if strings.TrimSpace(root) == "" {
		root = v.cfg.Output.BaseDir
	}
	return filepath.Join(root, "workspace", "voices")
}

// AudioCacheDir returns the local directory where synthesized PCM-16 WAV files are written.
func (v *VoiceService) AudioCacheDir() string {
	root := v.cfg.OptionalDataRoot()
	if strings.TrimSpace(root) == "" {
		root = v.cfg.Output.BaseDir
	}
	return filepath.Join(root, "workspace", "cache", "voice_out")
}

func (v *VoiceService) resolveScriptPath() (string, string, error) {
	scriptsRoot := strings.TrimSpace(v.cfg.Python.ScriptsDir)
	if scriptsRoot == "" {
		if cwd, err := os.Getwd(); err == nil {
			scriptsRoot = cwd
		}
	}
	candidates := []string{
		filepath.Join(scriptsRoot, "scripts", "studio_voice.py"),
		filepath.Join(filepath.Dir(scriptsRoot), "scripts", "studio_voice.py"),
	}
	for _, cand := range candidates {
		if info, err := os.Stat(cand); err == nil && !info.IsDir() {
			return cand, filepath.Dir(filepath.Dir(cand)), nil
		}
	}
	return "", "", fmt.Errorf("未找到本地语音桥接脚本 scripts/studio_voice.py（搜索根目录：%s）", scriptsRoot)
}

func (v *VoiceService) execVoiceCLI(ctx context.Context, subArgs []string) (map[string]interface{}, error) {
	scriptPath, workDir, err := v.resolveScriptPath()
	if err != nil {
		return nil, err
	}
	voicesDir := v.voicesDir()
	if err := os.MkdirAll(voicesDir, 0o755); err != nil {
		return nil, fmt.Errorf("无法创建音色存储目录: %w", err)
	}

	timeout := 90 * time.Second
	if v.cfg.Python.TimeoutSec > 90 {
		timeout = time.Duration(v.cfg.Python.TimeoutSec) * time.Second
	}
	runCtx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()

	pyPath := strings.TrimSpace(v.cfg.Python.PythonPath)
	if pyPath == "" {
		pyPath = "python3"
	}
	fullArgs := make([]string, 0, len(subArgs)+5)
	fullArgs = append(fullArgs, "-u", scriptPath, "--voices-dir", voicesDir)
	fullArgs = append(fullArgs, subArgs...)

	cmd := exec.CommandContext(runCtx, pyPath, fullArgs...)
	cmd.Dir = workDir
	configurePythonProcess(cmd)
	env := append(os.Environ(), "PYTHONIOENCODING=utf-8", "PYTHONUTF8=1")
	if v.cfg.DataDir != "" {
		env = append(env, "LIVE2D_DATA_DIR="+v.cfg.DataDir)
	}
	if v.cfg.Python.ModelsDir != "" {
		env = append(env, "LIVE2D_MODELS_DIR="+v.cfg.Python.ModelsDir)
	}
	cmd.Env = env

	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr

	runErr := cmd.Run()
	if runCtx.Err() == context.DeadlineExceeded {
		killPythonProcess(cmd)
		return nil, ErrPythonTimeout
	}

	var parsed map[string]interface{}
	lines := strings.Split(strings.TrimSpace(stdout.String()), "\n")
	for i := len(lines) - 1; i >= 0; i-- {
		line := strings.TrimSpace(lines[i])
		if line == "" {
			continue
		}
		if err := json.Unmarshal([]byte(line), &parsed); err == nil {
			break
		}
	}
	if parsed != nil {
		if ok, _ := parsed["ok"].(bool); ok {
			return parsed, nil
		}
		if msg, _ := parsed["error"].(string); strings.TrimSpace(msg) != "" {
			return nil, errors.New(msg)
		}
	}
	if runErr != nil {
		tail := strings.TrimSpace(stderr.String())
		if len(tail) > 400 {
			tail = tail[len(tail)-400:]
		}
		if tail != "" {
			return nil, fmt.Errorf("本地语音引擎执行失败: %s", tail)
		}
		return nil, fmt.Errorf("本地语音引擎执行失败: %w", runErr)
	}
	return nil, errors.New("本地语音引擎未返回有效 JSON")
}

func (v *VoiceService) Status(ctx context.Context) (map[string]interface{}, error) {
	return v.runner(ctx, []string{"status"})
}

func (v *VoiceService) ListVoices(ctx context.Context, category string) (map[string]interface{}, error) {
	args := []string{"list-voices"}
	cat := strings.TrimSpace(strings.ToLower(category))
	if cat != "" && cat != "all" {
		if !strictIDPattern.MatchString(cat) {
			return nil, fmt.Errorf("%w: 非法音色分类", ErrVoiceInvalidInput)
		}
		args = append(args, "--category", cat)
	}
	return v.runner(ctx, args)
}

func (v *VoiceService) CloneFromFile(
	ctx context.Context,
	voiceID, displayName, refAudioPath, baseVoice string,
	tau float64,
	consentConfirmed bool,
) (map[string]interface{}, error) {
	if !consentConfirmed {
		return nil, ErrVoiceConsentMissing
	}
	if err := validateStrictID(strings.TrimSpace(voiceID)); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrVoiceInvalidInput, err)
	}
	if err := validatePath(refAudioPath); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrVoiceInvalidInput, err)
	}
	if baseVoice == "" {
		baseVoice = "auto"
	} else if !strictIDPattern.MatchString(baseVoice) {
		return nil, fmt.Errorf("%w: 非法基底音色 ID", ErrVoiceInvalidInput)
	}
	if tau <= 0 || tau > 1.0 {
		tau = 0.3
	}
	if strings.TrimSpace(displayName) == "" {
		displayName = strings.TrimSpace(voiceID)
	}
	args := []string{
		"clone",
		"--voice-id", strings.TrimSpace(voiceID),
		"--name", strings.TrimSpace(displayName),
		"--ref-audio", refAudioPath,
		"--base-voice", baseVoice,
		"--tau", strconv.FormatFloat(tau, 'f', 2, 64),
		"--consent-confirmed",
	}
	return v.runner(ctx, args)
}

func (v *VoiceService) BlendVoices(
	ctx context.Context,
	voiceID, displayName, sourceA, sourceB string,
	alpha float64,
	baseVoice string,
	tau float64,
	consentConfirmed bool,
) (map[string]interface{}, error) {
	if !consentConfirmed {
		return nil, ErrVoiceConsentMissing
	}
	for _, id := range []string{voiceID, sourceA, sourceB} {
		if err := validateStrictID(strings.TrimSpace(id)); err != nil {
			return nil, fmt.Errorf("%w: %v", ErrVoiceInvalidInput, err)
		}
	}
	if strings.TrimSpace(sourceA) == strings.TrimSpace(sourceB) {
		return nil, fmt.Errorf("%w: 融合音色 A 与 B 不能相同", ErrVoiceInvalidInput)
	}
	if alpha < 0.0 || alpha > 1.0 {
		alpha = 0.5
	}
	if tau <= 0 || tau > 1.0 {
		tau = 0.3
	}
	if baseVoice == "" {
		baseVoice = "auto"
	} else if !strictIDPattern.MatchString(baseVoice) {
		return nil, fmt.Errorf("%w: 非法基底音色 ID", ErrVoiceInvalidInput)
	}
	if strings.TrimSpace(displayName) == "" {
		displayName = strings.TrimSpace(voiceID)
	}
	args := []string{
		"blend",
		"--voice-id", strings.TrimSpace(voiceID),
		"--name", strings.TrimSpace(displayName),
		"--source-a", strings.TrimSpace(sourceA),
		"--source-b", strings.TrimSpace(sourceB),
		"--alpha", strconv.FormatFloat(alpha, 'f', 2, 64),
		"--base-voice", baseVoice,
		"--tau", strconv.FormatFloat(tau, 'f', 2, 64),
		"--consent-confirmed",
	}
	return v.runner(ctx, args)
}

func (v *VoiceService) DeleteVoice(ctx context.Context, voiceID string) (map[string]interface{}, error) {
	if err := validateStrictID(strings.TrimSpace(voiceID)); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrVoiceInvalidInput, err)
	}
	return v.runner(ctx, []string{"delete", "--voice-id", strings.TrimSpace(voiceID)})
}

func (v *VoiceService) Synthesize(
	ctx context.Context,
	text, voice string,
	speed float64,
	tau *float64,
	baseVoice string,
) (map[string]interface{}, error) {
	cleaned := strings.TrimSpace(text)
	if cleaned == "" {
		return nil, fmt.Errorf("%w: 请输入要合成的文本", ErrVoiceInvalidInput)
	}
	if len([]rune(cleaned)) > 800 {
		return nil, fmt.Errorf("%w: 单次合成文本不能超过 800 字", ErrVoiceInvalidInput)
	}
	if strings.TrimSpace(voice) == "" {
		voice = "loli_soft"
	}
	rawVoice := strings.TrimSpace(voice)
	// Allow preset IDs, clone:<id>, or sid:<n>
	checkID := strings.TrimPrefix(strings.TrimPrefix(rawVoice, "clone:"), "sid:")
	if !strictIDPattern.MatchString(checkID) {
		return nil, fmt.Errorf("%w: 非法音色 ID", ErrVoiceInvalidInput)
	}
	if speed < 0.5 || speed > 2.0 {
		speed = 1.0
	}

	cacheDir := v.AudioCacheDir()
	if err := os.MkdirAll(cacheDir, 0o755); err != nil {
		return nil, fmt.Errorf("无法创建语音输出缓存目录: %w", err)
	}
	stamp := time.Now().UnixNano()
	wavName := fmt.Sprintf("speech_%d.wav", stamp)
	wavPath := filepath.Join(cacheDir, wavName)
	lsPath := filepath.Join(cacheDir, fmt.Sprintf("speech_%d_lipsync.json", stamp))

	args := []string{
		"synthesize",
		"--text", cleaned,
		"--voice", rawVoice,
		"--speed", strconv.FormatFloat(speed, 'f', 2, 64),
		"--output", wavPath,
		"--lip-sync-out", lsPath,
	}
	if tau != nil && *tau >= 0.0 && *tau <= 1.0 {
		args = append(args, "--tau", strconv.FormatFloat(*tau, 'f', 2, 64))
	}
	if strings.TrimSpace(baseVoice) != "" && strictIDPattern.MatchString(strings.TrimSpace(baseVoice)) {
		args = append(args, "--base-voice", strings.TrimSpace(baseVoice))
	}

	res, err := v.runner(ctx, args)
	if err != nil {
		return nil, err
	}
	res["audio_file"] = wavName
	res["audio_url"] = "/api/voice/audio/" + wavName
	if rawLS, readErr := os.ReadFile(lsPath); readErr == nil {
		var lsObj map[string]interface{}
		if json.Unmarshal(rawLS, &lsObj) == nil {
			res["lip_sync"] = lsObj
		}
	}
	return res, nil
}

// ResolveAudioFile safely validates and returns the absolute path of a synthesized WAV file.
func (v *VoiceService) ResolveAudioFile(filename string) (string, error) {
	if !voiceFilePattern.MatchString(filename) {
		return "", ErrVoiceAudioNotFound
	}
	base, err := filepath.Abs(v.AudioCacheDir())
	if err != nil {
		return "", ErrVoiceAudioNotFound
	}
	target := filepath.Join(base, filename)
	info, err := os.Lstat(target)
	if err != nil || info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return "", ErrVoiceAudioNotFound
	}
	rel, err := filepath.Rel(base, target)
	if err != nil || strings.HasPrefix(rel, "..") || filepath.IsAbs(rel) {
		return "", ErrVoiceAudioNotFound
	}
	return target, nil
}

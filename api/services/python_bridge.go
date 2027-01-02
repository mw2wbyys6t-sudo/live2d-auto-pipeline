package services

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"live2d-api/config"
	"live2d-api/models"
)

// ErrPythonTimeout 标记「子进程被预算掐掉」，与「Python 真的报错」区分开：
// 前者该回 504 并说明预算，后者该回 500/422。
var ErrPythonTimeout = errors.New("python 子进程超时")

// strictIDPattern 桥接函数内部使用的角色 ID 白名单：这些 ID 会被拼进
// 内联 Python 源码与文件路径，不能依赖调用方校验（纵深防御）。
var strictIDPattern = regexp.MustCompile(`^[A-Za-z0-9_-]{1,64}$`)

func validateStrictID(id string) error {
	if !strictIDPattern.MatchString(id) {
		return fmt.Errorf("非法角色 ID: %.64q", id)
	}
	return nil
}

// modelsSearchPath 把内置模型目录与用户数据目录里按需下载的可选模型目录
// 一起暴露给 Python；可选模型被移出基础安装包后，仍能被 neural / prompted
// / sd15 等模块按标准目录搜索到，而安装目录保持干净。
func (pb *PythonBridge) modelsSearchPath() string {
	var roots []string
	if models := pb.cfg.Python.ModelsDir; models != "" {
		roots = append(roots, models, filepath.Join(models, "rembg"))
	}
	if hf := pb.cfg.Python.HfCache; hf != "" {
		roots = append(roots, hf, filepath.Join(hf, "lama"), filepath.Join(hf, "schp"))
	}
	return strings.Join(roots, string(os.PathListSeparator))
}

type PythonBridge struct {
	cfg *config.Config

	// 环境探测结果缓存。
	//
	// 为什么必须缓存：CheckPythonEnvironment 会真的拉起 Python 子进程
	// （启动解释器 + import PIL/numpy）。实测单次约 0.18s（绝对路径）到
	// 1.6s（走 pyenv shim）。而 /api/health 会被前端连接指示器与桌面壳
	// 按秒级轮询 —— 不缓存等于持续 fork Python，32 并发下实测 RPS 只有 2。
	// 探测结论本身不需要秒级精度，30s 的陈旧度完全可以接受。
	envMu        sync.Mutex
	envCheckedAt time.Time
	envOK        bool
	envIssues    []string

	// GPU 探测结果缓存（见 gpu_probe.go）：一次探测要跑 WMI + 解释器启动，
	// 自检页轮询时不能每次都重跑。失败不缓存，下一次调用即重探。
	gpuMu        sync.Mutex
	gpuCheckedAt time.Time
	gpuReport    map[string]interface{}
	promptMu     sync.Mutex
}

// pythonEnvCheckTTL 是环境探测结果的缓存有效期。
// 比任何轮询间隔都长，又短到「用户装完依赖刷新页面」不会困惑太久；
// 需要立即复测的调用方用 InvalidatePythonEnvironment 显式失效。
const pythonEnvCheckTTL = 30 * time.Second

func NewPythonBridge(cfg *config.Config) *PythonBridge {
	return &PythonBridge{cfg: cfg}
}

// validatePath 校验路径安全性，拦截命令注入与目录穿越。
// Go→Python 桥接的纵深防御层：即便上游放过，这里也要拦住 shell 元字符、
// 控制字符、URL 编码前导符与 Unicode 规范化攻击向量。
func validatePath(path string) error {
	if path == "" {
		return fmt.Errorf("路径不能为空")
	}
	// 防御 Unicode 规范化攻击：全角点 ＂．＂ 在视觉上等同 ".."，但不会命中
	// 「段 == ..」检查。先把全角分隔符规范化为半角，再做后续校验。
	// 这里只覆盖三种分隔符，用标准库 strings.Map 即可，无需引入 x/text。
	path = strings.Map(func(r rune) rune {
		switch r {
		case '\uFF0E': // 全角句号 → 半角点
			return '.'
		case '\uFF0F': // 全角斜杠 → 半角斜杠
			return '/'
		case '\uFF3C': // 全角反斜杠 → 半角反斜杠
			return '\\'
		}
		return r
	}, path)
	// 字符黑名单：shell 元字符 + 控制字符 + URL 编码前导符。
	//   - `;` `&` `|` `*` `$`：原有 shell 元字符（命令拼接/通配/变量展开）
	//   - 反引号：命令替换 `...`
	//   - 换行(LF)/回车(CR)：日志伪造、HTTP 头注入、配置文件污染
	//   - %：%00 截断攻击、双重 URL 编码绕过
	//   - NUL：C 字符串截断、参数注入
	for _, c := range path {
		switch c {
		case ';', '&', '|', '*', '$', '`', '%', '\x00', '\x0a', '\x0d':
			return fmt.Errorf("路径包含非法字符")
		}
	}
	// 拒绝目录穿越：任一 ".." 路径段都不允许。此前只靠后续 os.Stat 的存在性兜底，
	// 已存在的越界文件仍可被读取。两种分隔符都切分，避免跨平台差异。
	for _, seg := range strings.FieldsFunc(path, func(r rune) bool {
		return r == '/' || r == '\\'
	}) {
		if seg == ".." {
			return fmt.Errorf("路径不允许包含 '..' 目录穿越")
		}
	}
	if strings.HasPrefix(filepath.Base(path), "-") {
		return fmt.Errorf("文件名不能以 - 开头")
	}
	return nil
}

// executePythonScript safely executes a Python script with a timeout.
//
// argv 是完整的 Python 参数列表（脚本路径或 -c 代码等），scriptPath 安全
// 校验仅对「非选项开头」的 argv[0] 生效。
//
// parent ctx 通常是 *http.Request 的 context：客户端断连会取消 ctx，
// 此时必须杀掉整个 Python 进程组（configurePythonProcess 建的新进程组，
// 含 workflow 派生的孙子进程），否则孙子进程会带着继承的 stdout 管道
// 继续空跑并让 CombinedOutput/Wait 永不阻塞。
func (pb *PythonBridge) executePythonScript(parent context.Context, argv []string, timeout time.Duration) ([]byte, error) {
	if parent == nil {
		parent = context.Background()
	}
	if len(argv) == 0 {
		return nil, fmt.Errorf("缺少 Python 执行参数")
	}
	// argv[0] 是脚本路径时保留纵深防御校验；-c/-m 等选项开头无可 stat 路径。
	if scriptPath := argv[0]; !strings.HasPrefix(scriptPath, "-") {
		if err := validatePath(scriptPath); err != nil {
			return nil, fmt.Errorf("脚本路径验证失败: %v", err)
		}
		if _, err := os.Stat(scriptPath); os.IsNotExist(err) {
			return nil, fmt.Errorf("脚本不存在: %s", scriptPath)
		}
	}

	ctx, cancel := context.WithTimeout(parent, timeout)
	defer cancel()

	cmd := exec.CommandContext(ctx, pb.cfg.Python.PythonPath, argv...)
	cmd.Dir = pb.cfg.Python.ScriptsDir

	cmd.Env = append(os.Environ(),
		"PYTHONIOENCODING=utf-8",
		"PYTHONPATH="+pb.cfg.Python.ScriptsDir,
		"HOME="+os.Getenv("HOME"),
		"PATH="+os.Getenv("PATH"),
		"LANG="+os.Getenv("LANG"),
		"LIVE2D_PROJECT_ROOT="+pb.cfg.Python.ScriptsDir,
		"LIVE2D_OPTIONAL_DATA_DIR="+pb.cfg.OptionalDataRoot(),
	)
	if pb.cfg.DataDir != "" {
		cmd.Env = append(cmd.Env, "LIVE2D_DATA_DIR="+pb.cfg.DataDir)
	}
	// 设置页保存的非敏感项（本地引擎地址/模型/默认画幅）由 Python 侧读取；
	// 只传路径，不把值塞进命令行，避免日志与其他进程可见。
	if settingsFile := os.Getenv("LIVE2D_SETTINGS_FILE"); settingsFile != "" {
		cmd.Env = append(cmd.Env, "LIVE2D_SETTINGS_FILE="+settingsFile)
	}

	// 便携版（桌面安装包）：把 HF_HOME / HUGGINGFACE_HUB_CACHE 指向打包的
	// 权重目录，让 transformers / huggingface_hub 从 {app}\runtime\hf-cache
	// 读权重，而不是用户目录下的默认缓存。开发模式（HfCache 为空）不注入，
	// 完全沿用系统默认行为。
	if hf := pb.cfg.Python.HfCache; hf != "" {
		cmd.Env = append(cmd.Env,
			"HF_HOME="+hf,
			"HUGGINGFACE_HUB_CACHE="+hf,
			"TRANSFORMERS_CACHE="+filepath.Join(hf, "hub"),
		)
	}

	// 便携版：把内置模型权重目录告诉 Python，让 isnet_onnx 优先从安装包内
	// 读取 ISNet 前景权重。不注入的话 rembg 会尝试联网下载（176MB），
	// 离线/内网环境下必然失败并静默降级成分层质量崩坏的颜色启发式。
	// models/rembg 是前景权重的子目录，一并注入，避免两边各自硬编码布局。
	if models := pb.modelsSearchPath(); models != "" {
		cmd.Env = append(cmd.Env, "LIVE2D_MODELS_DIR="+models)
	}

	configurePythonProcess(cmd)
	// ctx 取消（客户端断连）或超时时杀掉**整个进程组**（含 workflow 派生的
	// 孙子进程）。Go 默认的 CommandContext 只杀直接子进程；孙子进程会继续
	// 攥着继承的 stdout 管道，导致 CombinedOutput 永不返回、GPU/CPU 空转。
	cmd.Cancel = func() error {
		killPythonProcess(cmd)
		return os.ErrProcessDone
	}
	// 兜底：杀组后若仍有野进程占着管道，WaitDelay 到点强制关闭 IO，
	// 保证调用一定能返回、goroutine 不泄漏。
	cmd.WaitDelay = 5 * time.Second

	output, err := cmd.CombinedOutput()
	switch {
	case ctx.Err() == context.DeadlineExceeded:
		// 必须包装 ErrPythonTimeout：handler 层据此返回契约规定的 504，
		// 否则 segment/PSD 导入/embedding 的 504 分支永远走不到（误报 500）。
		return nil, fmt.Errorf("%w（脚本执行超时，限制%d秒）", ErrPythonTimeout, int(timeout.Seconds()))
	case ctx.Err() == context.Canceled:
		// 父 ctx（请求）取消：进程组已被 cmd.Cancel 清掉，返回可识别的取消错误。
		return nil, fmt.Errorf("Python 任务已取消: %w", context.Canceled)
	}
	if err != nil {
		sanitizedOutput := sanitizeOutput(string(output))
		return nil, fmt.Errorf("脚本执行失败: %v\n输出: %s", err, sanitizedOutput)
	}

	return output, nil
}

// sanitizeOutput redacts sensitive information from output
func sanitizeOutput(output string) string {
	patterns := []string{
		`sk-[a-zA-Z0-9]{20,}`,
		`api[_-]?key["\s]*[:=]["\s]*[^\s"]+`,
		`secret["\s]*[:=]["\s]*[^\s"]+`,
		`password["\s]*[:=]["\s]*[^\s"]+`,
		`token["\s]*[:=]["\s]*[^\s"]+`,
	}
	result := output
	for _, pattern := range patterns {
		re := regexp.MustCompile(pattern)
		result = re.ReplaceAllString(result, "[REDACTED]")
	}
	return result
}

// GenerateImageViaPython generates image via Python workflow (v0.10.1: delegates to WorkflowEngine via --json)
// Deprecated: Use ImageGenerator.GenerateWithCharacter() instead, which properly returns structured results.
func (pb *PythonBridge) GenerateImageViaPython(prompt string, width, height, seed int) (string, error) {
	// v0.10.1: Use core/workflow.py --json mode
	scriptPath := filepath.Join(pb.cfg.Python.ScriptsDir, "core", "workflow.py")
	if _, err := os.Stat(scriptPath); os.IsNotExist(err) {
		return "", fmt.Errorf("工作流脚本不存在: %s", scriptPath)
	}

	outputDir := pb.cfg.Output.BaseDir
	os.MkdirAll(outputDir, 0755)

	args := []string{
		"--json",
		"--output", outputDir,
		"--width", fmt.Sprintf("%d", width),
		"--height", fmt.Sprintf("%d", height),
		"--seed", fmt.Sprintf("%d", seed),
		"--no-semantic",
	}
	if prompt != "" {
		if strings.HasPrefix(prompt, "-") {
			prompt = " " + prompt
		}
		args = append(args, prompt)
	}

	timeout := pb.cfg.GetPythonTimeout() * 3
	output, err := pb.executePythonScript(context.Background(),
		append([]string{scriptPath}, args...), timeout)
	if err != nil {
		return "", err
	}

	outputStr := string(output)
	jsonStart := strings.LastIndex(outputStr, "{")
	if jsonStart == -1 {
		return "", fmt.Errorf("工作流未返回有效结果")
	}
	var result struct {
		Success        bool                   `json:"success"`
		CharacterImage string                 `json:"character_image"`
		Error          string                 `json:"error,omitempty"`
		Steps          map[string]interface{} `json:"steps,omitempty"`
	}
	if err := json.Unmarshal([]byte(outputStr[jsonStart:]), &result); err != nil {
		return "", fmt.Errorf("解析结果失败: %v", err)
	}
	if !result.Success {
		return "", fmt.Errorf("生成失败: %s", result.Error)
	}
	imagePath := result.CharacterImage
	if imagePath == "" {
		if genStep, ok := result.Steps["generate"].(map[string]interface{}); ok {
			if p, ok := genStep["path"].(string); ok {
				imagePath = p
			}
		}
	}
	if !filepath.IsAbs(imagePath) {
		imagePath = filepath.Join(pb.cfg.Output.BaseDir, imagePath)
	}
	return imagePath, nil
}

// CreatePSDPlan creates PSD layer plan using the core segment engine
// v0.10.1: Uses the same KMeans/semantic pipeline as workflow, returns PSD path
func (pb *PythonBridge) CreatePSDPlan(ctx context.Context, imagePath string) (*models.PSDLayerResponse, error) {
	if err := validatePath(imagePath); err != nil {
		return nil, fmt.Errorf("路径验证失败: %v", err)
	}
	// 与 SegmentImage 同一信任锚：PSD 规划会原样保存 preview.png，
	// 输出根之外的图片不得进入处理链路（/psd-plan 与 /export/psd 共用本入口）。
	if err := validateWithinBase(imagePath, pb.cfg.Output.BaseDir, "源图片"); err != nil {
		return nil, err
	}
	if _, err := os.Stat(imagePath); os.IsNotExist(err) {
		return nil, fmt.Errorf("图片不存在: %s", imagePath)
	}

	outputDir := filepath.Join(pb.cfg.Output.BaseDir, uniqueOutputName("psd_plan_"))
	os.MkdirAll(outputDir, 0755)

	// Run KMeans layerer + PSD creator inline via Python
	pyCode := fmt.Sprintf(`
import sys, json
sys.path.insert(0, %q)
from PIL import Image
from pathlib import Path
from core.segment_engine.kmeans import KMeansLayerer
from core.psd.creator import PSDCreator

img_path = %q
out_dir = %q
img = Image.open(img_path).convert("RGBA")

layerer = KMeansLayerer(k_clusters=12)
layer_result = layerer.layer(img, output_dir=out_dir)

psd_path = str(Path(out_dir) / "character.psd")
psd_creator = PSDCreator()
psd_result = psd_creator.create_psd(out_dir, psd_path)
if not psd_result.get("success"):
    raise RuntimeError(psd_result.get("error") or "PSD 创建失败")
psd_path = psd_result.get("psd_path")
if not psd_path or not Path(psd_path).is_file() or Path(psd_path).stat().st_size == 0:
    raise RuntimeError("PSD 创建未产生有效文件")

print(json.dumps({
    "output_dir": out_dir,
    "layer_count": layer_result["layer_count"],
    "psd_path": psd_path,
    "layers": [l["name"] for l in layer_result["layers"]],
}, ensure_ascii=False))
`, pb.cfg.Python.ScriptsDir, imagePath, outputDir)

	result, err := pb.runInlinePython(ctx, pyCode)
	if err != nil {
		removeEmptyDir(outputDir)
		return nil, err
	}

	// Extract data from result
	var planDir, psdPath string
	var layerCount int
	var layers []string
	if resData, ok := result["result"].(map[string]interface{}); ok {
		if v, ok := resData["output_dir"].(string); ok {
			planDir = v
		}
		if v, ok := resData["psd_path"].(string); ok {
			psdPath = v
		}
		if v, ok := resData["layer_count"].(float64); ok {
			layerCount = int(v)
		}
		if layerList, ok := resData["layers"].([]interface{}); ok {
			for _, l := range layerList {
				if s, ok := l.(string); ok {
					layers = append(layers, s)
				}
			}
		}
	}

	return &models.PSDLayerResponse{
		PlanDir:    planDir,
		PSDPath:    psdPath,
		LayerCount: layerCount,
		Layers:     layers,
		CreatedAt:  time.Now(),
	}, nil
}

func (pb *PythonBridge) ExportEditedPSD(ctx context.Context, req models.PSDLayerRequest) (*models.PSDLayerResponse, error) {
	index, err := listRawLayers(pb.cfg, req.LayersDir)
	if err != nil {
		return nil, err
	}
	if err := validateLayerEdits(index, req); err != nil {
		return nil, err
	}
	dir, err := filepath.EvalSymlinks(req.LayersDir)
	if err != nil {
		return nil, err
	}
	base, err := filepath.EvalSymlinks(pb.cfg.Output.BaseDir)
	if err != nil {
		return nil, err
	}
	if err := validateWithinBase(dir, base, "分层目录"); err != nil {
		return nil, err
	}
	files := make([]string, 0, len(req.Layers))
	for _, layer := range req.Layers {
		if filepath.Base(layer.Name) != layer.Name || strings.ContainsAny(layer.Name, "/\\") {
			return nil, fmt.Errorf("图层名称无效")
		}
		path, err := filepath.EvalSymlinks(filepath.Join(dir, layer.Name+".png"))
		if err != nil {
			return nil, err
		}
		if err := validateWithinBase(path, dir, "图层文件"); err != nil {
			return nil, err
		}
		files = append(files, path)
	}
	out, err := os.MkdirTemp(pb.cfg.Output.BaseDir, "psd_edited_")
	if err != nil {
		return nil, err
	}
	psdPath := filepath.Join(out, "character.psd")
	_, err = pb.runBridgeTask(ctx, `import sys, json
from pathlib import Path
p = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
sys.path.insert(0, p["scripts_dir"])
from core.psd.creator import PSDCreator
result = PSDCreator().create_psd(p["layers_dir"], p["psd_path"], canvas_size=(p["width"], p["height"]), ordered_names=[s["name"] for s in p["layers"]], layer_states=p["layers"])
if not result.get("success"):
    raise RuntimeError(result.get("error") or "PSD export failed")
print(json.dumps(result))
`, map[string]interface{}{"scripts_dir": pb.cfg.Python.ScriptsDir, "layers_dir": dir, "psd_path": psdPath, "width": req.CanvasWidth, "height": req.CanvasHeight, "layers": req.Layers}, 5*time.Minute)
	if err != nil {
		removeEmptyDir(out)
		return nil, err
	}
	info, err := os.Stat(psdPath)
	if err != nil || info.Size() == 0 {
		removeEmptyDir(out)
		return nil, fmt.Errorf("PSD 导出未产生有效文件")
	}
	return &models.PSDLayerResponse{PlanDir: out, PSDPath: psdPath, LayerCount: len(files), Layers: files, CreatedAt: time.Now()}, nil
}

// RunSeeThroughWorkflow runs See-through workflow
func (pb *PythonBridge) RunSeeThroughWorkflow(imagePath string) (*models.SeeThroughResponse, error) {
	comfyuiDir := pb.cfg.ComfyUI.BaseDir
	if _, err := os.Stat(comfyuiDir); os.IsNotExist(err) {
		return &models.SeeThroughResponse{
			Status: "error",
			Message: "未找到 ComfyUI 目录（当前路径: " + comfyuiDir + "）。" +
				"如需用 See-through 工作流，请先安装 ComfyUI 并在配置文件里把 comfyui.base_dir 指向它；" +
				"仅做本地生图不需要这一步，直接启动 ComfyUI 即可。",
		}, nil
	}
	seeThroughDir := filepath.Join(comfyuiDir, "custom_nodes", "ComfyUI-See-through")
	if _, err := os.Stat(seeThroughDir); os.IsNotExist(err) {
		return &models.SeeThroughResponse{
			Status: "error",
			Message: "未安装 See-through 自定义节点（缺少 " + seeThroughDir + "）。" +
				"可在 ComfyUI 的 custom_nodes 目录下自行安装，或改用分层页的颜色/语义分层。",
		}, nil
	}
	return &models.SeeThroughResponse{
		TaskID:    fmt.Sprintf("st_%d", time.Now().Unix()),
		Status:    "pending",
		Message:   "请启动 ComfyUI 并加载 See-through 工作流",
		CreatedAt: time.Now(),
	}, nil
}

// ======================================================================
// 桥接任务执行：常量脚本 + JSON 参数文件（argv 传参，无代码拼接）
// ======================================================================

// runBridgeTask 把「常量 Python 任务脚本 + JSON 参数文件」交给
// executePythonScript 以 argv 参数列表执行。
//
// 安全设计：任务脚本是**不含任何外部输入的常量**，参数经 JSON 文件
// 从 sys.argv[1] 读取 —— 源码字符串零拼接，从根源上消除注入面。
// 返回 stdout 最后一个可解析的 JSON 对象（与 runInlinePython 同契约）。
func (pb *PythonBridge) runBridgeTask(parent context.Context, script string,
	params map[string]interface{}, timeout time.Duration) (map[string]interface{}, error) {
	if parent == nil {
		parent = context.Background()
	}
	tmpDir, err := os.MkdirTemp("", "live2d_bridge_")
	if err != nil {
		return nil, fmt.Errorf("创建桥接临时目录失败: %v", err)
	}
	defer os.RemoveAll(tmpDir)

	paramsPath := filepath.Join(tmpDir, "params.json")
	b, err := json.Marshal(params)
	if err != nil {
		return nil, fmt.Errorf("序列化桥接参数失败: %v", err)
	}
	if err := os.WriteFile(paramsPath, b, 0o600); err != nil {
		return nil, fmt.Errorf("写入桥接参数失败: %v", err)
	}
	scriptPath := filepath.Join(tmpDir, "task.py")
	if err := os.WriteFile(scriptPath, []byte(script), 0o600); err != nil {
		return nil, fmt.Errorf("写入桥接脚本失败: %v", err)
	}

	output, err := pb.executePythonScript(parent,
		[]string{scriptPath, paramsPath}, timeout)
	if err != nil {
		// 原样透传：ErrPythonTimeout / 取消错误必须保留 errors.Is 可判定性，
		// handler 层据此回 504，M3 要求超时不能在这里被吞成普通 500。
		return nil, err
	}
	lines := strings.Split(strings.TrimSpace(string(output)), "\n")
	for i := len(lines) - 1; i >= 0; i-- {
		var result interface{}
		if json.Unmarshal([]byte(strings.TrimSpace(lines[i])), &result) == nil && result != nil {
			return map[string]interface{}{"result": result}, nil
		}
	}
	return nil, fmt.Errorf("桥接任务未返回 JSON 结果")
}

// ======================================================================
// v0.10.0: 角色管理（通过 Python CharacterManager）
// ======================================================================

// bridgeAddReferenceScript 常量任务脚本：登记参考图并提取 embedding。
// 参数从 argv[1] 指向的 JSON 文件读取，脚本本身不含任何外部输入。
const bridgeAddReferenceScript = `
import sys, json
from core.character.manager import CharacterManager
params = json.loads(open(sys.argv[1], encoding="utf-8").read())
mgr = CharacterManager(storage_dir=params["storage_dir"])
path = mgr.add_reference_image(params["character_id"], params["image_path"], params["view"])
print(json.dumps({"ref_path": path}))
`

// AddReferenceImage 添加参考图并提取 embedding
func (pb *PythonBridge) AddReferenceImage(ctx context.Context, characterID, imagePath, view string) error {
	if err := validateStrictID(characterID); err != nil {
		return err
	}
	if view == "" {
		view = "front"
	}
	_, err := pb.runBridgeTask(ctx, bridgeAddReferenceScript, map[string]interface{}{
		"storage_dir":  pb.cfg.Character.StorageDir,
		"character_id": characterID,
		"image_path":   imagePath,
		"view":         view,
	}, pb.cfg.GetPythonTimeout())
	return err
}

// SegmentImage 对单张立绘运行真实语义/聚类分层并导出 PSD。
// Built-in AI and explicitly selected custom engines have separate methods.
// A requested custom engine still fails explicitly when unavailable.
// bridgeSegmentScript 常量任务脚本：对单张立绘运行真实分层并导出 PSD。
// 策略（用户 2026-12-13 定夺）：自研分层（method == "semantic"）只允许自研统一
// 分层模型；未登记 / 推理失败 / 产出空掩码时经 LIVE2D_CUSTOM_BLOCK:: 标记硬阻断，
// 不再静默回退内置 SemanticSegmenter。kmeans 是独立的用户可选功能，保持旧行为。
const bridgeSegmentScript = `
import sys, json, traceback
from pathlib import Path
from PIL import Image

params = json.loads(open(sys.argv[1], encoding="utf-8").read())
img = Image.open(params["image_path"]).convert("RGBA")
out_dir = Path(params["out_dir"])
out_dir.mkdir(parents=True, exist_ok=True)
method = params["method"]
from core.custom_model import find_task, resolve_roots, run as run_custom

roots = resolve_roots()
custom_root = params.get("custom_root")
if custom_root:
    roots.insert(0, custom_root)

# 硬阻断通道：Go 侧 extractCustomModelBlocked 从输出里提取标记到行尾的
# 用户可读文案（单行），并据此回传前端；标记必须与 Go 常量保持一致。
BLOCK_PREFIX = "LIVE2D_CUSTOM_BLOCK::"

def block_exit(msg):
    print(BLOCK_PREFIX + msg.replace("\n", " | ").replace("\r", " "))
    sys.exit(3)

custom_seg = find_task(roots, "segmentation")
custom_depth = find_task(roots, "depth")
custom_used = []
depth_map = None
if custom_depth is not None:
    try:
        depth_map = run_custom(custom_depth, img)
        custom_used.append(custom_depth.name + ":depth")
    except Exception as exc:
        print("[warn] custom depth model failed:", exc)

result = None
portrait_levels = {"portrait": "high", "portrait_basic": "basic", "portrait_standard": "standard"}
if method in portrait_levels:
    from core.segment_engine.portrait import split_portrait
    result = split_portrait(img, out_dir, detail=portrait_levels[method])
elif method == "kmeans":
    from core.segment_engine.kmeans import KMeansLayerer
    result = KMeansLayerer().layer(img, output_dir=str(out_dir))
elif method == "semantic_auto":
    from core.segment_engine.semantic import SemanticSegmenter
    result = SemanticSegmenter(device="cpu", model_type="isnet").layer(
        img, str(out_dir), portrait_detail="high", studio_source=Path(params["image_path"]), depth_map=depth_map)
    with Image.open(result["preview_path"]) as reference:
        img = reference.convert("RGBA")
else:
    if custom_seg is None:
        block_exit(
            "自研统一分层模型未登记：自动分层已硬阻断（不再回退内置引擎）。"
            "已查找目录: " + ("; ".join(str(r) for r in roots) or "(空)") + "。"
            "修复方法: 设置环境变量 LIVE2D_CUSTOM_MODELS 指向模型目录，"
            "或在 models/custom 下放置 model.json 与权重文件后重试。"
        )
    try:
        custom_masks = run_custom(custom_seg, img)
    except Exception as exc:
        traceback.print_exc()
        block_exit("自研统一分层模型推理失败：" + str(exc))
    if not custom_masks:
        block_exit(
            "自研统一分层模型未产出任何部件掩码（模型: "
            + str(getattr(custom_seg, "name", "")) + "）。请检查权重与 model.json 后重试。"
        )
    from core.segment_engine.composer import LayerComposer
    composer = LayerComposer(device="cpu")
    composed = composer.compose(custom_masks, img, str(out_dir), depth_map=depth_map)
    ordered_custom = composer.reorder_layers(composed)
    custom_layers = [dict(info, name=key) for key, info in ordered_custom.items()]
    result = {
        "success": True,
        "method": "custom_segmentation",
        "layers": custom_layers,
        "output_dir": str(out_dir),
        "preview_path": None,
        "composite_preview": "",
        "layer_count": len(custom_layers),
    }
    custom_used.append(custom_seg.name + ":segmentation")
names = [l.get("name") for l in (result.get("layers") or []) if l.get("name")]
from core.psd.creator import PSDCreator
from core.segment_engine.layer_manifest import (
    build_manifest,
    source_for_method,
    write_manifest,
)
from core.segment_engine.layer_quality import foreground_of
source = source_for_method(result.get("method", method))
manifest = build_manifest(result.get("layers") or [], source=source, canvas=(img.width, img.height), foreground=foreground_of(img),
    warnings=result.get("warnings"), eyebrow_evidence=result.get("eyebrow_evidence"),
    slot_absence_evidence=result.get("slot_absence_evidence"))
manifest_path = write_manifest(str(out_dir), manifest)
if result.get("postprocess"):
    path = Path(manifest_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["postprocess"] = result["postprocess"]
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
psd_result = PSDCreator().create_psd(str(out_dir), str(out_dir / "character.psd"),
    **({"manifest_path": manifest_path} if method in portrait_levels else {"ordered_names": names or None}))
layers = [{"name": l.get("name", ""), "part_name": l.get("part_name", l.get("name", "")), "path": l.get("path", ""), "pixel_count": l.get("pixel_count", 0)} for l in (result.get("layers") or [])]
print(json.dumps({"method": result.get("method", method), "layers_dir": str(out_dir), "layers": layers, "composite_preview": result.get("composite_preview", "") or "", "psd_path": psd_result.get("psd_path", "") or "", "psd_success": bool(psd_result.get("success")), "psd_error": psd_result.get("error", "") or "", "manifest_path": manifest_path, "manifest_version": manifest.schema_version, "source": manifest.source, "rig_ready": manifest.rig_ready, "quality_ready": manifest.quality_ready, "preview_ready": manifest.preview_ready, "manual_required": manifest.manual_required, "derived_parts": manifest.derived_parts, "geometry_quality": manifest.geometry_quality, "missing_required": manifest.missing_required, "warnings": manifest.warnings, "custom_models": custom_used,
    "parsing": (result.get("postprocess") or {}).get("parsing"),
    "learned_fills": sum(1 for l in result.get("layers",[]) if (l.get("completion_info") or {}).get("is_learned"))}))
`

// ErrCustomModelBlocked 标记「自研统一分层模型不可用，已按策略硬阻断」
// （用户 2026-12-13 定夺：缺权重/未登记/推理失败直接报错，不回退内置引擎）。
// handler 层据此保留 Python 脚本给出的用户可读文案回传前端，而不是折叠成
// serverError 的「服务暂不可用，请稍后重试」。
var ErrCustomModelBlocked = errors.New("自研统一分层模型硬阻断")

// customModelBlockPrefix 必须与 bridgeSegmentScript 里的 BLOCK_PREFIX 一致。
// executePythonScript 用 CombinedOutput 把 Python stdout 并入错误文本，
// 桥接层再从标记到行尾提取单行可读文案。
const customModelBlockPrefix = "LIVE2D_CUSTOM_BLOCK::"

// customModelBlockedError 携带脚本给出的原始用户可读文案（Error() 即文案本身），
// 同时 Unwrap 到哨兵错误供 handler 层 errors.Is 判别。
type customModelBlockedError struct{ msg string }

func (e *customModelBlockedError) Error() string { return e.msg }
func (e *customModelBlockedError) Unwrap() error { return ErrCustomModelBlocked }

// extractCustomModelBlocked 从桥接错误文本中提取硬阻断文案；未命中返回 nil。
func extractCustomModelBlocked(err error) error {
	if err == nil {
		return nil
	}
	s := err.Error()
	i := strings.Index(s, customModelBlockPrefix)
	if i < 0 {
		return nil
	}
	rest := s[i+len(customModelBlockPrefix):]
	if j := strings.IndexAny(rest, "\r\n"); j >= 0 {
		rest = rest[:j]
	}
	msg := strings.TrimSpace(rest)
	if msg == "" {
		msg = "自研统一分层模型不可用（脚本未提供更详细信息）"
	}
	return &customModelBlockedError{msg: msg}
}

func (pb *PythonBridge) SegmentImage(ctx context.Context, imagePath, method string) (map[string]interface{}, error) {
	if err := validatePath(imagePath); err != nil {
		return nil, err
	}
	// FF-16-S2 落地：绝对路径白名单。源图只允许来自输出根（上传图在 output/uploads、
	// 生成图在 output/ 与 output/characters/），否则可把磁盘任意可读图片处理后
	// 借 preview.png 复制到 output 再经 /output/ 下载，构成本地文件外传。
	if err := validateWithinBase(imagePath, pb.cfg.Output.BaseDir, "源图片"); err != nil {
		return nil, err
	}
	if _, err := os.Stat(imagePath); err != nil {
		return nil, fmt.Errorf("源图片不存在: %s", imagePath)
	}
	if method != "kmeans" && method != "portrait" && method != "portrait_basic" && method != "portrait_standard" && method != "semantic_auto" {
		method = "semantic"
	}
	outDir := filepath.Join(pb.cfg.Output.BaseDir, uniqueOutputName("layers_"))
	// 语义分割在 CPU 上可能耗时数分钟，预算给足
	res, err := pb.runBridgeTask(ctx, bridgeSegmentScript, map[string]interface{}{
		"image_path":  imagePath,
		"out_dir":     outDir,
		"method":      method,
		"custom_root": filepath.Join(filepath.Dir(pb.cfg.Character.StorageDir), "models", "custom"),
	}, 15*time.Minute)
	if err != nil {
		// 脚本在开工前就 mkdir(out_dir)，失败后留下空壳会让「最近分层」列表
		// 多出一条点开空白的记录；只删空目录，非空一律保留。
		removeEmptyDir(outDir)
		// 自研分层模型硬阻断：把脚本标记文案转成可判别错误，保留给 handler 透传。
		if blocked := extractCustomModelBlocked(err); blocked != nil {
			return nil, blocked
		}
		return nil, err
	}
	inner, ok := res["result"].(map[string]interface{})
	if !ok {
		removeEmptyDir(outDir)
		return nil, fmt.Errorf("分层脚本返回了意外的结果结构")
	}
	return inner, nil
}

// removeEmptyDir 只删除空目录，用于清理失败任务留下的 out_dir 空壳。
//
// 非空目录不动：那说明已经写进了产物（可能是上一次成功的图层），
// 误删会直接把用户的产物清空。
func removeEmptyDir(dir string) {
	if strings.TrimSpace(dir) == "" {
		return
	}
	entries, err := os.ReadDir(dir)
	if err != nil || len(entries) > 0 {
		return
	}
	_ = os.Remove(dir)
}

// bridgeRecomputeEmbeddingScript 常量任务脚本：重算角色视觉 embedding。
const bridgeRecomputeEmbeddingScript = `
import sys, json
from core.character.manager import CharacterManager

params = json.loads(open(sys.argv[1], encoding="utf-8").read())
mgr = CharacterManager(storage_dir=params["storage_dir"])
card = mgr.load_character(params["character_id"])
img_path = None
for attr in ("front_view_path", "side_view_path", "back_view_path"):
    p = getattr(card, attr, None)
    if p:
        img_path = p
        break
if not img_path:
    print(json.dumps({"has_embedding": False, "dim": 0, "reason": "角色没有任何参考图，无法提取视觉 embedding"}))
else:
    from PIL import Image
    emb = mgr.extract_embedding(Image.open(img_path).convert("RGB"))
    card.visual_embedding = emb
    mgr.save_character(card)
    print(json.dumps({"has_embedding": True, "dim": len(emb)}))
`

// RecomputeCharacterEmbedding 为角色重新提取视觉 embedding（CLIP 可用时用
// CLIP，否则退化为直方图 embedding —— 由 core/character/embedding.py 决定）。
// 返回 {has_embedding, dim, reason?}，让前端能如实展示降级情况。
func (pb *PythonBridge) RecomputeCharacterEmbedding(ctx context.Context, characterID string) (map[string]interface{}, error) {
	if err := validateStrictID(characterID); err != nil {
		return nil, err
	}
	res, err := pb.runBridgeTask(ctx, bridgeRecomputeEmbeddingScript, map[string]interface{}{
		"storage_dir":  pb.cfg.Character.StorageDir,
		"character_id": characterID,
	}, 10*time.Minute)
	if err != nil {
		return nil, err
	}
	inner, ok := res["result"].(map[string]interface{})
	if !ok {
		return nil, fmt.Errorf("embedding 脚本返回了意外的结果结构")
	}
	return inner, nil
}

// bridgeListProvidersScript 常量任务脚本：查询上游生成服务状态。
const bridgeListProvidersScript = `
import sys, json
from core.image_gen.router import ProviderRouter
from core.config import config as _cfg
router = ProviderRouter()
info = router.get_provider_info()
print(json.dumps({
    "available": router.get_available_providers(),
    "registered": [i.get("name") for i in info],
    "detail": info,
    # 只有布尔：保险库是否可用，供设置页提示"Key 能否保存"。
    "vault_available": getattr(_cfg, "_encrypted_config", None) is not None,
}))
`

// ListImageProviders 查询 Python ProviderRouter 的上游生成服务状态：
// 哪些已配置可用（含新接入的 openai 兼容端点）、哪些已注册但缺 Key。
func (pb *PythonBridge) ListImageProviders(ctx context.Context) ([]map[string]interface{}, []string, error) {
	res, err := pb.runBridgeTask(ctx, bridgeListProvidersScript, nil, 60*time.Second)
	if err != nil {
		return nil, nil, err
	}
	inner, ok := res["result"].(map[string]interface{})
	if !ok {
		return nil, nil, fmt.Errorf("provider 查询返回了意外的结果结构")
	}
	available, _ := inner["available"].([]interface{})
	registered, _ := inner["registered"].([]interface{})
	registeredNames := make([]string, 0, len(registered))
	for _, r := range registered {
		if s, ok := r.(string); ok {
			registeredNames = append(registeredNames, s)
		}
	}
	outAvailable := make([]map[string]interface{}, 0, len(available))
	for _, a := range available {
		if m, ok := a.(map[string]interface{}); ok {
			outAvailable = append(outAvailable, m)
		}
	}
	return outAvailable, registeredNames, nil
}

// ProviderDetail 返回每个上游的完整运行时状态（含测试尺寸/成本提示），
// 以及加密保险库是否可用。设置页用它渲染「已配 Key / 缺 Key / 离线」。
func (pb *PythonBridge) ProviderDetail(ctx context.Context) ([]map[string]interface{}, bool, error) {
	res, err := pb.runBridgeTask(ctx, bridgeListProvidersScript, nil, 60*time.Second)
	if err != nil {
		return nil, false, err
	}
	inner, ok := res["result"].(map[string]interface{})
	if !ok {
		return nil, false, fmt.Errorf("provider 查询返回了意外的结果结构")
	}
	vault, _ := inner["vault_available"].(bool)
	raw, _ := inner["detail"].([]interface{})
	detail := make([]map[string]interface{}, 0, len(raw))
	for _, item := range raw {
		if m, ok := item.(map[string]interface{}); ok {
			detail = append(detail, m)
		}
	}
	return detail, vault, nil
}

// bridgeProviderKeyScript 常量任务脚本：把 API Key 写入/删除加密保险库。
// Key 只出现在 0600 的临时 JSON 参数文件里，不进命令行、不进源码。
const bridgeProviderKeyScript = `
import sys, json
from core.settings_ops import save_key, delete_key
params = json.loads(open(sys.argv[1], encoding="utf-8").read())
if params.get("delete"):
    delete_key(params["provider"])
else:
    save_key(params["provider"], params["value"])
print(json.dumps({"ok": True}))
`

// SaveProviderKey 把 Key 写入 Python 加密保险库（Go 不保留明文）。
func (pb *PythonBridge) SaveProviderKey(ctx context.Context, provider, value string) error {
	_, err := pb.runBridgeTask(ctx, bridgeProviderKeyScript, map[string]interface{}{
		"provider": provider,
		"value":    value,
	}, 30*time.Second)
	return err
}

// DeleteProviderKey 删除保险库里的 Key（幂等）。
func (pb *PythonBridge) DeleteProviderKey(ctx context.Context, provider string) error {
	_, err := pb.runBridgeTask(ctx, bridgeProviderKeyScript, map[string]interface{}{
		"provider": provider,
		"delete":   true,
	}, 30*time.Second)
	return err
}

// bridgeProbeScript 常量任务脚本：MOSS 默认免费本地检查，confirm_paid=true 或其他上游走真实出图。
const bridgeProbeScript = `
import sys, json
from core.image_gen.probe import probe
params = json.loads(open(sys.argv[1], encoding="utf-8").read())
print(json.dumps(probe(
    params["provider"], params["out_dir"],
    confirm_paid=bool(params.get("confirm_paid", False)),
    base_url=params.get("base_url") or None,
    model=params.get("model") or None,
), ensure_ascii=False))
`

// ProbeProvider 对单个上游做连接测试（MOSS 在 confirmPaid=false 时只做本地配置检查），返回脱敏后的结论。
func (pb *PythonBridge) ProbeProvider(ctx context.Context, provider, outDir string, confirmPaid bool) (map[string]interface{}, error) {
	if err := validateWithinBase(outDir, pb.cfg.Output.BaseDir, "测试输出目录"); err != nil {
		return nil, err
	}
	params := map[string]interface{}{
		"provider":     provider,
		"out_dir":      outDir,
		"confirm_paid": confirmPaid,
	}
	if provider == "moss" {
		// 非敏感自定义接口地址/模型从 settings.json 读取传给探针（缺省为 ""，Python 侧用默认）。
		if loaded, err := config.LoadImageSettings(config.SettingsPath(pb.cfg)); err == nil {
			params["base_url"] = loaded.Providers.Moss.BaseURL
			params["model"] = loaded.Providers.Moss.Model
		}
	}
	res, err := pb.runBridgeTask(ctx, bridgeProbeScript, params, 120*time.Second)
	if err != nil {
		return nil, err
	}
	inner, ok := res["result"].(map[string]interface{})
	if !ok {
		return nil, fmt.Errorf("测试脚本返回了意外的结果结构")
	}
	// 绝对路径不出后端：只给前端可直接加载的 URL。
	if p, _ := inner["image_path"].(string); p != "" {
		inner["image_url"] = OutputURLFor(pb.cfg, p)
		delete(inner, "image_path")
	}
	return inner, nil
}

// ImportPSDLayers 用 psd-tools 把外部 PSD 的每个像素图层按原始坐标
// 合成为整幅画布 RGBA PNG（底层在前、前景在后），供分层工作台直接
// 预览与后续 Live2D 导出使用。
func (pb *PythonBridge) ImportPSDLayers(ctx context.Context, psdPath string, preset string) (map[string]interface{}, error) {
	if err := validatePath(psdPath); err != nil {
		return nil, err
	}
	if _, err := os.Stat(psdPath); err != nil {
		return nil, fmt.Errorf("PSD 文件不存在: %s", psdPath)
	}
	switch preset {
	case "minimal", "default", "full":
	default:
		preset = "default"
	}
	outDir := filepath.Join(pb.cfg.Output.BaseDir, uniqueOutputName("psd_import_"))
	// psd-tools 逐层导出在超大 PSD 上可能较慢，预算给足
	res, err := pb.runBridgeTask(ctx, bridgeImportPSDScript, map[string]interface{}{
		"psd_path": psdPath,
		"out_dir":  outDir,
		"preset":   preset,
	}, 10*time.Minute)
	if err != nil {
		return nil, err
	}
	inner, ok := res["result"].(map[string]interface{})
	if !ok {
		return nil, fmt.Errorf("PSD 导入脚本返回了意外的结果结构")
	}
	if okFlag, _ := inner["ok"].(bool); !okFlag {
		msg, _ := inner["error"].(string)
		return nil, fmt.Errorf("PSD 导入失败: %s", msg)
	}
	return inner, nil
}

// bridgeImportPSDScript 常量任务脚本：外部 PSD 逐层导出为整幅画布 PNG，
// 并按图层名识别语义部件（借鉴 psd2live 的思路）。
const bridgeImportPSDScript = `
import sys, json, re
from pathlib import Path
from psd_tools import PSDImage
from core.psd.part_naming import preset_allows, recognize_part

params = json.loads(open(sys.argv[1], encoding="utf-8").read())
psd_path = params["psd_path"]
preset = (params.get("preset") or "default").lower()
out_dir = Path(params["out_dir"])
out_dir.mkdir(parents=True, exist_ok=True)
psd = PSDImage.open(psd_path)
if psd.width < 64 or psd.height < 64 or psd.width > 8192 or psd.height > 8192:
    print(json.dumps({"ok": False, "error": "画布尺寸异常: %dx%d，需在 64~8192 之间" % (psd.width, psd.height)}))
    raise SystemExit

leaves = []
def walk(group):
    for child in group:
        if child.is_group():
            walk(child)
        else:
            leaves.append(child)
walk(psd)

def group_path(node):
    names = []
    parent = node.parent
    while parent is not None and parent is not psd and getattr(parent, "is_group", lambda: False)():
        if parent.name:
            names.append(parent.name)
        parent = parent.parent
    return "/".join(reversed(names))

layers = []
skipped_layers = []
for idx, child in enumerate(reversed(leaves)):  # 底层在前，前景最后绘制
    if idx >= 500:
        break
    try:
        comp = child.composite(viewport=psd.viewbox)
    except Exception as exc:
        skipped_layers.append({
            "name": getattr(child, "name", "") or "layer",
            "reason": type(exc).__name__,
        })
        continue
    if comp is None:
        continue
    comp = comp.convert("RGBA")
    if not comp.getbbox():
        continue
    raw_name = child.name or "layer"
    safe = re.sub(r"[^0-9A-Za-z_-]+", "_", raw_name)[:40] or "layer"
    out = out_dir / ("%03d_%s.png" % (len(layers), safe))
    comp.save(out)
    alpha_hist = comp.getchannel("A").histogram()
    opaque = sum(alpha_hist[1:])
    # 中/英/日图层名 -> 语义部件 + 左右侧向，为下游参数绑定提供稳定目标
    named = recognize_part(raw_name)
    layers.append({
        "name": raw_name,
        "part_name": named.get("part") or safe,
        "part": named.get("part"),
        "side": named.get("side"),
        "mouth_vowel": named.get("mouth_vowel"),
        "path": str(out),
        "pixel_count": opaque,
        "group": getattr(child.parent, "name", "") or "",
        "group_path": group_path(child),
    })

kept = [l for l in layers if preset_allows(preset, l["part"])]
filtered_count = len(layers) - len(kept)

print(json.dumps({
    "ok": True,
    "canvas": [psd.width, psd.height],
    "layers_dir": str(out_dir),
    "layer_count": len(kept),
    "layers": kept,
    "preset": preset,
    "total_found": len(leaves),
    "filtered_count": filtered_count,
    "skipped_count": len(skipped_layers),
    "skipped_layers": skipped_layers,
    "recognized_count": sum(1 for l in kept if l["part"]),
}))
`

// ExportLive2DModel 导出 Live2D 模型
func (pb *PythonBridge) ExportLive2DModel(ctx context.Context, characterID, layersDir, outputDir string) (map[string]interface{}, error) {
	if err := validateStrictID(characterID); err != nil {
		return nil, err
	}
	if layersDir == "" {
		layersDir = filepath.Join(pb.cfg.Output.BaseDir, "layers_"+characterID[:min(8, len(characterID))])
	}
	if outputDir == "" {
		outputDir = filepath.Join(pb.cfg.Output.BaseDir, "live2d_exports", characterID)
	}
	// 请求体传入的目录可能是绝对路径，必须限定在输出根内，
	// 否则可读取任意目录 PNG 并向任意位置写模型产物。
	if err := validateWithinBase(layersDir, pb.cfg.Output.BaseDir, "图层目录"); err != nil {
		return nil, err
	}
	if err := validateWithinBase(outputDir, pb.cfg.Output.BaseDir, "输出目录"); err != nil {
		return nil, err
	}
	if _, err := os.Stat(layersDir); os.IsNotExist(err) {
		return nil, fmt.Errorf("图层目录不存在: %s", layersDir)
	}
	// 完整导出要走网格生成 + 图集烘焙 + 官方内核验收，用独立预算
	// （实测规模见 tools/measure_export_duration.py 与 config.GetExportTimeout）。
	return pb.runBridgeTask(ctx, bridgeExportLive2DScript, map[string]interface{}{
		"layers_dir":   layersDir,
		"out_dir":      outputDir,
		"character_id": characterID,
	}, pb.cfg.GetExportTimeout())
}

// bridgeExportLive2DScript 常量任务脚本：完整 Live2D 构建（网格 + moc3 + 官方内核验收）。
const bridgeExportLive2DScript = `
import sys, json, os
from pathlib import Path
from PIL import Image
from collections import OrderedDict
from live2d_builder.pipeline import Live2DBuilder

params = json.loads(open(sys.argv[1], encoding="utf-8").read())
layers_dir = params["layers_dir"]
out_dir = params["out_dir"]
character_id = params["character_id"]
Path(out_dir).mkdir(parents=True, exist_ok=True)

# 选层与排序收敛为同一份代码：live2d_builder/layer_loader.py。
# 它同时负责剔除整图预览（preview/composite_preview，满画布不透明，当成图层会
# 把模型压成静止的图）与按 layer_guide.json 的 draw_index 排序（退回字母序会让
# mouth_cavity 排到 mouth 之前，口腔盖住嘴唇）。曾内联复制到 3 个调用点，只有
# 1 处做了这两项 —— 另 2 处（含生产导出走的路）至今仍有缺陷。stage_progress
# 与 api_server 走同一份，不再各自内联。
from live2d_builder.layer_loader import load_export_inputs

try:
    inputs = load_export_inputs(layers_dir)
except FileNotFoundError as exc:
    print(json.dumps({"success": False, "message": str(exc)}, ensure_ascii=False))
    raise SystemExit(0)

layers = OrderedDict((name, Image.open(path).convert("RGBA"))
                     for name, path in inputs.paths.items())

# 分层清单判定"一个必需部件都没认出来"时拒绝构建 —— 与阶段事件桥同一份判据、
# 同一句拒绝理由，不在此处再抄一遍逻辑。
if inputs.parts_hollow:
    from live2d_builder.layer_loader import parts_blocker_message
    print(json.dumps({"success": False, "message":
                      parts_blocker_message(inputs.missing_preview,
                                            inputs.parts_source)}, ensure_ascii=False))
    raise SystemExit(0)

# 必须走完整构建：只有它生成网格、编译 .moc3 并用官方 Cubism Core 验收。
# 早期版本直接调用 Model3Exporter.export(meshes={})，产物里根本没有 moc3。
builder = Live2DBuilder(output_dir=out_dir, character_name=character_id)
result = builder.build(layers, layer_opacity=inputs.layer_opacity, joints=inputs.joints,
                       postprocess=inputs.postprocess)

# FF-2：权威表 vs moc3 渲染层序。这条导出路径不产 PSD，故只比两份来源
# （psd_order=None 表示该来源不可得，不当作通过）。层序错位要落盘，
# 否则下载闸门看不到它 —— 内核接受只说明「能加载」，不说明「层级对」。
# 量的是**构建结果**的网格顺序（= 写进 moc3 的 draw_order），不是喂进去的
# 图层字典：测输入等于测自己的假设，构建环节一旦改序就会量不到。
from core.psd.validator import check_layer_order
from core.segment_engine.composer import LayerComposer
order_issues = check_layer_order(
    LayerComposer.STANDARD_LAYER_ORDER,
    psd_order=None,
    render_order=list((result.get("meshes") or {}).keys()),
)
meta_file = Path(out_dir) / "build_meta.json"
if meta_file.is_file():
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    if isinstance(meta, dict):
        meta["layer_order"] = {
            "issue_count": len(order_issues),
            "issues": order_issues,
            # 分层目录的 draw_index 与权威表冲突、被表纠正过：如实落盘，
            # 别把「已纠正」和「本来就对」混成同一个 issue_count=0。
            "normalized": bool(inputs.normalized),
        }
        # 部件结论同样落盘：runtime_ready=true 只说明内核肯加载，不说明这是
        # 一个有眼有嘴的角色。缺 mouth/neck 这种"不完美"不拒绝出货（实测会
        # 误伤大量正常作品），但必须看得见。
        meta["parts"] = {
            "ready": inputs.parts_ready,
            "hollow": bool(inputs.parts_hollow),
            "missing_preview": list(inputs.missing_preview),
            "source": inputs.parts_source,
            # P0 分层 readiness：rig_ready=false 表示必需部件缺件或需人工复核，
            # 此时即使 moc3 被内核接受，产物也只是准备包而不是可交付模型。
            "rig_ready": inputs.parts_rig_ready,
            "quality_ready": inputs.parts_quality_ready,
            "manual_required": list(inputs.manual_required),
            "derived_parts": list(inputs.derived_parts),
        }
        meta_file.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
for issue in order_issues:
    sys.stderr.write("[warn] 层序错位: " + str(issue.get("message")) + "\n")

# FF-15：产出物必须内含许可证全文（ADR-001 Rev.5）。与 Python 降级服务共用
# core/license_bundle.py 这一份真源，两条导出链路的产出物才会一致。
# 写不进去就**阻断导出**：宁可让用户重试，也不能产出不合规的包。
try:
    from core.license_bundle import install_license_bundle
    written = install_license_bundle(Path(out_dir))
except Exception as exc:
    sys.stderr.write("[error] 许可文件写入失败: " + str(exc) + "\n")
    sys.exit(1)
if not written:
    sys.stderr.write("[error] 仓库根缺少 LICENSE，无法产出合规的导出包\n")
    sys.exit(1)
if (not any(n.startswith(("LICENSE", "COPYING")) for n in written)
        or not any(n.startswith("NOTICE") for n in written)):
    sys.stderr.write("[error] 导出包许可文件不完整: " + str(written) + "\n")
    sys.exit(1)

# 只回传路径与状态；网格 / 骨骼等中间数据可达数 MB，不进 API 响应。
keys = ("output_dir", "model3_json", "moc3_ref", "textures", "texture_files",
        "physics", "expressions", "mesh_data", "guide", "validation",
        "compatibility", "mesh_guide", "build_meta", "elapsed_seconds", "moc3")
summary = {k: result.get(k) for k in keys if k in result}
summary["success"] = True
summary["mesh_count"] = len(result.get("meshes") or {})
# 排障用：这次到底用了哪些层、顺序取自哪，以及 FF-2 层序结论。
summary["layers_used"] = list(layers)
summary["layer_order_source"] = inputs.order_source
summary["layers_unknown"] = inputs.unknown
summary["layer_order_issues"] = order_issues
summary["layer_order_normalized"] = bool(inputs.normalized)
print(json.dumps(summary, ensure_ascii=False, default=str))
`

// runInlinePython 执行内联 Python 代码
func (pb *PythonBridge) runInlinePython(ctx context.Context, code string) (map[string]interface{}, error) {
	return pb.runInlinePythonTimeout(ctx, code, pb.cfg.GetPythonTimeout())
}

// runInlinePythonTimeout 用给定预算执行内联 Python。
// 超时返回包装了 ErrPythonTimeout 的错误，调用方据此区分「慢」与「坏」；
// 父 ctx（请求）取消时杀掉整个进程组并返回取消错误。
func (pb *PythonBridge) runInlinePythonTimeout(parent context.Context, code string,
	timeout time.Duration) (map[string]interface{}, error) {
	if parent == nil {
		parent = context.Background()
	}
	ctx, cancel := context.WithTimeout(parent, timeout)
	defer cancel()

	cmd := exec.CommandContext(ctx, pb.cfg.Python.PythonPath, "-c", code)
	cmd.Dir = pb.cfg.Python.ScriptsDir
	cmd.Env = append(os.Environ(),
		"PYTHONIOENCODING=utf-8",
		"PYTHONPATH="+pb.cfg.Python.ScriptsDir,
		"LIVE2D_PROJECT_ROOT="+pb.cfg.Python.ScriptsDir,
		"LIVE2D_OPTIONAL_DATA_DIR="+pb.cfg.OptionalDataRoot(),
	)
	if pb.cfg.DataDir != "" {
		cmd.Env = append(cmd.Env, "LIVE2D_DATA_DIR="+pb.cfg.DataDir)
	}
	if settingsFile := os.Getenv("LIVE2D_SETTINGS_FILE"); settingsFile != "" {
		cmd.Env = append(cmd.Env, "LIVE2D_SETTINGS_FILE="+settingsFile)
	}
	if hf := pb.cfg.Python.HfCache; hf != "" {
		cmd.Env = append(cmd.Env,
			"HF_HOME="+hf,
			"HUGGINGFACE_HUB_CACHE="+hf,
			"TRANSFORMERS_CACHE="+filepath.Join(hf, "hub"),
		)
	}
	if models := pb.modelsSearchPath(); models != "" {
		cmd.Env = append(cmd.Env, "LIVE2D_MODELS_DIR="+models)
	}

	configurePythonProcess(cmd)
	// 与 executePythonScript 同一套组灭杀语义（H4）。
	cmd.Cancel = func() error {
		killPythonProcess(cmd)
		return os.ErrProcessDone
	}
	cmd.WaitDelay = 5 * time.Second

	output, err := cmd.CombinedOutput()
	switch {
	case ctx.Err() == context.DeadlineExceeded:
		return nil, fmt.Errorf("%w（%s）: Python执行超时",
			ErrPythonTimeout, timeout)
	case ctx.Err() == context.Canceled:
		return nil, fmt.Errorf("Python 任务已取消: %w", context.Canceled)
	}
	if err != nil {
		return nil, fmt.Errorf("Python执行失败: %v\n%s", err, sanitizeOutput(string(output)))
	}

	// Accept both object and array results; missing JSON is an error.
	lines := strings.Split(strings.TrimSpace(string(output)), "\n")
	for i := len(lines) - 1; i >= 0; i-- {
		var result interface{}
		if json.Unmarshal([]byte(strings.TrimSpace(lines[i])), &result) == nil && result != nil {
			return map[string]interface{}{"result": result}, nil
		}
	}
	return nil, fmt.Errorf("Python did not return a valid JSON result")
}

// CheckPythonEnvironment 探测 Python 环境可用性。
//
// 结果按 pythonEnvCheckTTL 缓存：该函数被 /api/health、/api/status 与诊断页
// 共同调用，其中 health 会被秒级轮询。每次调用都真起子进程的话，等于让
// 常驻进程持续 fork Python —— 实测 32 并发下 RPS 只有 2。
//
// 需要立即复测（用户在设置页刚装完依赖）时，调用方先用
// InvalidatePythonEnvironment 失效缓存。
func (pb *PythonBridge) CheckPythonEnvironment() (bool, []string) {
	pb.envMu.Lock()
	defer pb.envMu.Unlock()

	if !pb.envCheckedAt.IsZero() && time.Since(pb.envCheckedAt) < pythonEnvCheckTTL {
		return pb.envOK, append([]string(nil), pb.envIssues...)
	}

	ok, issues := pb.probePythonEnvironment()
	pb.envCheckedAt = time.Now()
	pb.envOK = ok
	pb.envIssues = issues
	return ok, append([]string(nil), issues...)
}

// InvalidatePythonEnvironment 让下一次 CheckPythonEnvironment 立即重跑探测。
func (pb *PythonBridge) InvalidatePythonEnvironment() {
	pb.envMu.Lock()
	pb.envCheckedAt = time.Time{}
	pb.envMu.Unlock()
}

// probePythonEnvironment 真正执行探测，**一次**子进程拿到版本与依赖情况。
//
// 旧实现是 3 次独立 exec（--version / import PIL / import numpy），
// 实测其中 import numpy 最贵（0.14s），三次合计 0.18s（绝对路径）或
// 1.6s（pyenv shim）。合并成一次脚本后只需付一次解释器启动成本。
func (pb *PythonBridge) probePythonEnvironment() (bool, []string) {
	// 超时上限：损坏/挂起的解释器（等待输入、损坏的 venv）不能让健康检查
	// 永久阻塞。合并后只有一次 exec，给 30s 足够宽裕。
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()

	const probe = `import json, sys
missing = []
for m in ("PIL", "numpy"):
    try:
        __import__(m)
    except Exception:
        missing.append(m)
print(json.dumps({"version": "%d.%d.%d" % sys.version_info[:3], "missing": missing}))`

	cmd := exec.CommandContext(ctx, pb.cfg.Python.PythonPath, "-c", probe)
	out, err := cmd.Output()
	if err != nil {
		if ctx.Err() == context.DeadlineExceeded {
			return false, []string{"Python 探测超时（30s）"}
		}
		return false, []string{fmt.Sprintf("Python 不可用: %v", err)}
	}

	var res struct {
		Version string   `json:"version"`
		Missing []string `json:"missing"`
	}
	var issues []string
	if json.Unmarshal(out, &res) == nil {
		for _, m := range res.Missing {
			issues = append(issues, fmt.Sprintf("缺少依赖: %s", m))
		}
	}
	// 输出无法解析成 JSON 时（例如测试注入的假解释器只返回退出码），
	// 退回「退出码 0 即视为可用」—— 与合并前的判据保持一致，
	// 否则会平白把健康状态判成 503。
	return len(issues) == 0, issues
}

// CheckSeeThroughInstalled checks if See-through is installed
func (pb *PythonBridge) CheckSeeThroughInstalled() bool {
	seeThroughDir := filepath.Join(pb.cfg.ComfyUI.BaseDir, "custom_nodes", "ComfyUI-See-through")
	_, err := os.Stat(seeThroughDir)
	return err == nil
}

// GetPythonScripts lists available Python scripts (v0.10.1)
func (pb *PythonBridge) GetPythonScripts() []map[string]string {
	scripts := []map[string]string{}
	scriptFiles := []struct {
		Name string
		Desc string
	}{
		// 描述里不写版本号：这里是纯展示文案，写死过一次就再没人同步
		// （实测装机版仍显示 "v0.10.2"，而产品已是 v0.10.10）。
		// 注意 core/workflow.py 的 source 字段 "workflow_v0.10.2" 是线上契约，
		// 不在此列 —— 见 tests/unit/test_release_version_single_source.py。
		{"core/workflow.py", "完整工作流引擎（图像生成→QA→分割→绑定→PSD→Live2D导出）"},
		{"core/cli.py", "交互式命令行工具"},
		{"install.py", "项目安装脚本（依赖+模型）"},
		{"install.sh", "Linux/macOS 一键安装脚本"},
	}
	for _, sf := range scriptFiles {
		path := filepath.Join(pb.cfg.Python.ScriptsDir, sf.Name)
		available := "true"
		if _, err := os.Stat(path); os.IsNotExist(err) {
			available = "false"
		}
		scripts = append(scripts, map[string]string{
			"name":        sf.Name,
			"description": sf.Desc,
			"path":        path,
			"available":   available,
		})
	}
	return scripts
}

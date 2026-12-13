package services

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"live2d-api/config"
	"live2d-api/models"
)

var (
	ErrInvalidProject      = errors.New("项目参数无效")
	ErrProjectNotFound     = errors.New("项目不存在")
	ErrProjectWorkNotFound = errors.New("作品不存在或产物已缺失")
)

type ProjectService struct {
	cfg *config.Config
	dir string
	mu  sync.Mutex
}

func NewProjectService(cfg *config.Config) (*ProjectService, error) {
	if cfg == nil || strings.TrimSpace(cfg.Output.BaseDir) == "" {
		return nil, fmt.Errorf("项目存储缺少输出目录")
	}
	s := &ProjectService{cfg: cfg, dir: filepath.Join(cfg.Output.BaseDir, "projects")}
	if err := os.MkdirAll(s.dir, 0755); err != nil {
		return nil, err
	}
	return s, nil
}

func (s *ProjectService) read(id string) (*models.Project, error) {
	if !ValidGenerationTaskID(id) {
		return nil, ErrInvalidProject
	}
	b, err := os.ReadFile(filepath.Join(s.dir, id, "project.json"))
	if errors.Is(err, os.ErrNotExist) {
		return nil, ErrProjectNotFound
	}
	if err != nil {
		return nil, err
	}
	var raw map[string]json.RawMessage
	if err = json.Unmarshal(b, &raw); err != nil {
		return nil, err
	}
	if links := strings.TrimSpace(string(raw["links"])); strings.HasPrefix(links, "[") {
		var legacy []struct {
			WorkID       string `json:"work_id"`
			LayersDir    string `json:"layers_dir"`
			PSDPath      string `json:"psd_path"`
			Model3JSON   string `json:"model3_json"`
			ModelDir     string `json:"model_dir"`
			RuntimeReady bool   `json:"runtime_ready"`
		}
		if err = json.Unmarshal(raw["links"], &legacy); err != nil {
			return nil, err
		}
		converted := emptyProjectLinks()
		for _, link := range legacy {
			converted.WorkIDs = appendProjectReference(converted.WorkIDs, link.WorkID)
			converted.LayersDirs = appendProjectReference(converted.LayersDirs, link.LayersDir)
			converted.PSDPaths = appendProjectReference(converted.PSDPaths, link.PSDPath)
			if link.Model3JSON != "" {
				converted.Models = append(converted.Models, models.ProjectModel{WorkID: link.WorkID, Model3JSON: link.Model3JSON, ModelDir: link.ModelDir, RuntimeReady: link.RuntimeReady})
			}
		}
		raw["links"], err = json.Marshal(converted)
		if err != nil {
			return nil, err
		}
		b, err = json.Marshal(raw)
		if err != nil {
			return nil, err
		}
	}
	p := models.Project{Links: emptyProjectLinks()}
	if err = json.Unmarshal(b, &p); err != nil {
		return nil, err
	}
	if p.ProjectID != id || p.SchemaVersion != 1 {
		return nil, fmt.Errorf("项目记录无效")
	}
	return &p, nil
}

func (s *ProjectService) save(p *models.Project) error {
	b, err := json.MarshalIndent(p, "", "  ")
	if err != nil {
		return err
	}
	dir := filepath.Join(s.dir, p.ProjectID)
	if err = os.MkdirAll(dir, 0755); err != nil {
		return err
	}
	f, err := os.CreateTemp(dir, ".project-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	if _, err = f.Write(b); err != nil {
		f.Close()
		return err
	}
	if err = f.Sync(); err != nil {
		f.Close()
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	return os.Rename(f.Name(), filepath.Join(dir, "project.json"))
}

func (s *ProjectService) Get(id string) (*models.Project, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.read(id)
}

func (s *ProjectService) List() ([]models.Project, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.list()
}

func (s *ProjectService) list() ([]models.Project, error) {
	entries, err := os.ReadDir(s.dir)
	if err != nil {
		return nil, err
	}
	projects := make([]models.Project, 0)
	for _, entry := range entries {
		if !entry.IsDir() {
			continue
		}
		p, err := s.read(entry.Name())
		if errors.Is(err, ErrProjectNotFound) {
			continue
		}
		if err != nil {
			return nil, err
		}
		projects = append(projects, *p)
	}
	sort.Slice(projects, func(i, j int) bool { return projects[i].UpdatedAt.After(projects[j].UpdatedAt) })
	return projects, nil
}

func projectModelReady(modelPath string) bool {
	raw, err := os.ReadFile(filepath.Join(filepath.Dir(modelPath), "build_meta.json"))
	if err != nil {
		return false
	}
	var meta struct {
		Moc3 struct {
			RuntimeReady bool `json:"runtime_ready"`
		} `json:"moc3"`
		LayerOrder struct {
			IssueCount int `json:"issue_count"`
		} `json:"layer_order"`
	}
	return json.Unmarshal(raw, &meta) == nil && meta.Moc3.RuntimeReady && meta.LayerOrder.IssueCount == 0
}

func validateProject(p *models.Project) error {
	if strings.TrimSpace(p.Name) == "" {
		return fmt.Errorf("%w: name 不能为空", ErrInvalidProject)
	}
	switch p.Stage {
	case models.ProjectStageCreation, models.ProjectStageLayers, models.ProjectStageModeling, models.ProjectStageAnimation, models.ProjectStageDebug:
	default:
		return fmt.Errorf("%w: stage 无效", ErrInvalidProject)
	}
	switch p.Status {
	case "draft", "in_progress", "blocked", "ready", "archived":
	default:
		return fmt.Errorf("%w: status 无效", ErrInvalidProject)
	}
	if p.Status == "ready" {
		ready := false
		for _, link := range p.Links.Models {
			if link.RuntimeReady && link.Model3JSON != "" {
				info, err := os.Stat(link.Model3JSON)
				ready = ready || (err == nil && !info.IsDir() && projectModelReady(link.Model3JSON))
			}
		}
		if !ready {
			return fmt.Errorf("%w: ready 需要已验证可运行的模型产物", ErrInvalidProject)
		}
	}
	return nil
}

func (s *ProjectService) linkWork(p *models.Project, id string) error {
	if !ValidGenerationTaskID(id) {
		return ErrInvalidProject
	}
	records := readGenerationHistory(s.cfg)
	if latest := readLatestRecord(s.cfg); latest != nil {
		records = append(records, latest)
	}
	trash := generationTrashIndex(s.cfg)
	for _, record := range records {
		if workIDFor(record) != id || trash.containsRecord(record) {
			continue
		}
		if !recordFilesExist(record) {
			return ErrProjectWorkNotFound
		}
		if stringField(record, "image_path") == "" && stringField(record, "model3_json") == "" && stringField(record, "layers_dir") == "" {
			return ErrProjectWorkNotFound
		}
		for _, key := range []string{"image_path", "layers_dir", "psd_path", "model3_json"} {
			if path := stringField(record, key); path != "" {
				if _, err := os.Stat(path); err != nil {
					return ErrProjectWorkNotFound
				}
			}
		}
		ready, _ := record["runtime_ready"].(bool)
		p.Links.WorkIDs = appendProjectReference(p.Links.WorkIDs, id)
		p.Links.LayersDirs = appendProjectReference(p.Links.LayersDirs, stringField(record, "layers_dir"))
		p.Links.PSDPaths = appendProjectReference(p.Links.PSDPaths, stringField(record, "psd_path"))
		p.Links.GenerationTaskIDs = appendProjectReference(p.Links.GenerationTaskIDs, stringField(record, "task_id"))
		if characterID := stringField(record, "character_id"); characterID != "" {
			p.Links.CharacterID = characterID
		}
		if modelPath := stringField(record, "model3_json"); modelPath != "" {
			modelDir := stringField(record, "model_dir")
			if modelDir == "" {
				modelDir = filepath.Dir(modelPath)
			}
			model := models.ProjectModel{WorkID: id, Model3JSON: modelPath, ModelDir: modelDir, RuntimeReady: ready}
			found := false
			for i := range p.Links.Models {
				if p.Links.Models[i].Model3JSON == modelPath {
					p.Links.Models[i] = model
					found = true
					break
				}
			}
			if !found {
				p.Links.Models = append(p.Links.Models, model)
			}
		}
		if p.OriginalArtwork == "" {
			p.OriginalArtwork = stringField(record, "image_path")
		}
		if p.Cover == "" {
			p.Cover = stringField(record, "image_path")
		}
		return nil
	}
	return ErrProjectWorkNotFound
}

func emptyProjectLinks() models.ProjectLinks {
	return models.ProjectLinks{WorkIDs: []string{}, GenerationTaskIDs: []string{}, LayersDirs: []string{}, PSDPaths: []string{}, Models: []models.ProjectModel{}, ExportPaths: []string{}}
}

func appendProjectReference(values []string, value string) []string {
	if value == "" {
		return values
	}
	for _, existing := range values {
		if existing == value {
			return values
		}
	}
	return append(values, value)
}

func (s *ProjectService) Create(req models.CreateProjectRequest) (*models.Project, error) {
	project, _, err := s.CreateOrGet(req)
	return project, err
}

func (s *ProjectService) CreateOrGet(req models.CreateProjectRequest) (*models.Project, bool, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if req.WorkID != "" {
		if !ValidGenerationTaskID(req.WorkID) {
			return nil, false, ErrInvalidProject
		}
		projects, err := s.list()
		if err != nil {
			return nil, false, err
		}
		for _, project := range projects {
			for _, workID := range project.Links.WorkIDs {
				if workID == req.WorkID {
					return &project, false, nil
				}
			}
		}
	}
	project, err := s.create(req)
	return project, err == nil, err
}

func (s *ProjectService) create(req models.CreateProjectRequest) (*models.Project, error) {
	now := time.Now().UTC()
	p := &models.Project{SchemaVersion: 1, ProjectID: "p_" + strings.TrimPrefix(NewGenerationTaskID(), "gen_"), Name: strings.TrimSpace(req.Name), Cover: req.Cover, Profile: req.Profile, ReferenceImages: req.ReferenceImages, OriginalArtwork: req.OriginalArtwork, CharacterVersion: req.CharacterVersion, CreatedAt: now, UpdatedAt: now, Stage: req.Stage, Status: req.Status, Versions: []map[string]interface{}{}, Links: emptyProjectLinks()}
	if p.ReferenceImages == nil {
		p.ReferenceImages = []string{}
	}
	if p.Stage == "" {
		p.Stage = models.ProjectStageCreation
	}
	if p.Status == "" {
		p.Status = "draft"
	}
	if req.WorkID != "" {
		if err := s.linkWork(p, req.WorkID); err != nil {
			return nil, err
		}
	}
	if err := validateProject(p); err != nil {
		return nil, err
	}
	if err := s.save(p); err != nil {
		return nil, err
	}
	return p, nil
}

func (s *ProjectService) Update(id string, req models.UpdateProjectRequest) (*models.Project, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	p, err := s.read(id)
	if err != nil {
		return nil, err
	}
	for _, field := range []struct {
		dst *string
		src *string
	}{{&p.Name, req.Name}, {&p.Cover, req.Cover}, {&p.Profile, req.Profile}, {&p.OriginalArtwork, req.OriginalArtwork}, {&p.CharacterVersion, req.CharacterVersion}, {&p.Status, req.Status}} {
		if field.src != nil {
			*field.dst = *field.src
		}
	}
	if req.ReferenceImages != nil {
		p.ReferenceImages = *req.ReferenceImages
	}
	if req.Stage != nil {
		p.Stage = *req.Stage
	}
	if req.WorkID != nil {
		if err = s.linkWork(p, *req.WorkID); err != nil {
			return nil, err
		}
	}
	if err = validateProject(p); err != nil {
		return nil, err
	}
	p.UpdatedAt = time.Now().UTC()
	if err = s.save(p); err != nil {
		return nil, err
	}
	return p, nil
}

// AppendArtifacts 把导入产生的分层目录 / PSD 路径追加进项目 links（去重）。
// 只做追加，绝不覆盖 links 里已有的引用；空路径直接跳过。
func (s *ProjectService) AppendArtifacts(id, layersDir, psdPath string) (*models.Project, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	p, err := s.read(id)
	if err != nil {
		return nil, err
	}
	p.Links.LayersDirs = appendProjectReference(p.Links.LayersDirs, strings.TrimSpace(layersDir))
	p.Links.PSDPaths = appendProjectReference(p.Links.PSDPaths, strings.TrimSpace(psdPath))
	p.UpdatedAt = time.Now().UTC()
	if err = s.save(p); err != nil {
		return nil, err
	}
	return p, nil
}

func (s *ProjectService) Delete(id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, err := s.read(id); err != nil {
		return err
	}
	return os.Remove(filepath.Join(s.dir, id, "project.json"))
}

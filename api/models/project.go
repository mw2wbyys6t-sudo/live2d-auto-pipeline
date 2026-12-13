package models

import "time"

type ProjectStage string

const (
	ProjectStageCreation  ProjectStage = "creation"
	ProjectStageLayers    ProjectStage = "layers"
	ProjectStageModeling  ProjectStage = "modeling"
	ProjectStageAnimation ProjectStage = "animation"
	ProjectStageDebug     ProjectStage = "debug"
)

type Project struct {
	SchemaVersion    int                      `json:"schema_version"`
	ProjectID        string                   `json:"project_id"`
	Name             string                   `json:"name"`
	Cover            string                   `json:"cover"`
	Profile          string                   `json:"profile"`
	ReferenceImages  []string                 `json:"reference_images"`
	OriginalArtwork  string                   `json:"original_artwork"`
	CharacterVersion string                   `json:"character_version"`
	CreatedAt        time.Time                `json:"created_at"`
	UpdatedAt        time.Time                `json:"updated_at"`
	Stage            ProjectStage             `json:"stage"`
	Status           string                   `json:"status"`
	Versions         []map[string]interface{} `json:"versions"`
	Links            ProjectLinks             `json:"links"`
}

type ProjectLinks struct {
	CharacterID       string         `json:"character_id,omitempty"`
	WorkIDs           []string       `json:"work_ids"`
	GenerationTaskIDs []string       `json:"generation_task_ids"`
	LayersDirs        []string       `json:"layers_dirs"`
	PSDPaths          []string       `json:"psd_paths"`
	Models            []ProjectModel `json:"models"`
	ExportPaths       []string       `json:"export_paths"`
}

type ProjectModel struct {
	WorkID       string `json:"work_id,omitempty"`
	Model3JSON   string `json:"model3_json"`
	ModelDir     string `json:"model_dir"`
	RuntimeReady bool   `json:"runtime_ready,omitempty"`
}

type CreateProjectRequest struct {
	Name             string       `json:"name"`
	Cover            string       `json:"cover"`
	Profile          string       `json:"profile"`
	ReferenceImages  []string     `json:"reference_images"`
	OriginalArtwork  string       `json:"original_artwork"`
	CharacterVersion string       `json:"character_version"`
	Stage            ProjectStage `json:"stage"`
	Status           string       `json:"status"`
	WorkID           string       `json:"work_id,omitempty"`
}

type UpdateProjectRequest struct {
	Name             *string       `json:"name"`
	Cover            *string       `json:"cover"`
	Profile          *string       `json:"profile"`
	ReferenceImages  *[]string     `json:"reference_images"`
	OriginalArtwork  *string       `json:"original_artwork"`
	CharacterVersion *string       `json:"character_version"`
	Stage            *ProjectStage `json:"stage"`
	Status           *string       `json:"status"`
	WorkID           *string       `json:"work_id"`
}

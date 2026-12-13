package services

import (
	"fmt"
	"strings"
	"time"
)

// AppendManualArtwork uses the project lock and atomic writer shared with other project edits.
func (s *ProjectService) AppendManualArtwork(id, source, path, note string) (map[string]interface{}, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	p, err := s.read(id)
	if err != nil {
		return nil, err
	}
	if strings.TrimSpace(source) == "" || strings.TrimSpace(path) == "" || len(source) > 4096 || len(note) > 2000 {
		return nil, fmt.Errorf("%w: 手动版本的来源或说明无效", ErrInvalidProject)
	}
	version := map[string]interface{}{
		"id":   "manual_" + strings.TrimPrefix(NewGenerationTaskID(), "gen_"),
		"kind": "manual_artwork", "source": source, "path": path,
		"note": strings.TrimSpace(note), "created_at": time.Now().UTC().Format(time.RFC3339Nano),
	}
	p.Versions = append(p.Versions, version)
	p.UpdatedAt = time.Now().UTC()
	if err := s.save(p); err != nil {
		return nil, err
	}
	return version, nil
}

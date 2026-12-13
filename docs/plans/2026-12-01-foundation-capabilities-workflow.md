---
intent: Incrementally improve project foundation capabilities for safe artwork lifecycle management, recoverable task execution, trustworthy segmentation quality reporting, and reliable PSD export.
success_criteria: Users can safely trash, restore, and permanently delete only owned artwork outputs; task state and errors are consistent; segmentation quality is distinct from PSD file validity; regression tests protect all safety boundaries.
risk_level: high
auto_approve: false
---

## Steps

- [ ] **Step 1: Map artwork records and owned assets**
action: Inspect the existing artwork list, persistence model, output directory conventions, manifest fields, and API/UI entry points. Record which files are provably owned by one artwork and which are source/shared assets. Do not modify or delete files.
loop: false
verify:
  type: shell
  command: git status --short

- [ ] **Step 2: Define lifecycle contract and fixtures**
action: Based on Step 1, document the project-local lifecycle states and asset ownership rules in tests/fixtures. If ownership cannot be proven for a legacy asset, specify that it is skipped and reported. Include source image, shared asset, model weight, another artwork, and artwork-owned output cases.
loop: false
verify:
  type: shell
  command: python -m pytest tests/unit -q -p no:cacheprovider

- [ ] **Step 3: Implement artwork listing and rename coverage**
action: Add or complete list/search/filter/rename behavior using the existing persistence and UI conventions. Keep identifiers stable and verify the display name never changes ownership paths implicitly.
loop: until artwork list/search/filter/rename tests pass
max_iterations: 3
verify: python -m pytest tests/unit -q -p no:cacheprovider

- [ ] **Step 4: Add trash and restore behavior**
action: Implement moving one artwork into a recoverable trash state and restoring it. Preserve its owned output paths and metadata; do not delete source images or shared assets. Add API/service and UI tests for success, missing artwork, duplicate requests, and restore conflicts.
loop: until trash and restore tests pass
max_iterations: 3
verify: python -m pytest tests/unit -q -p no:cacheprovider

- [ ] **Step 5: Add guarded permanent deletion**
action: Implement single-artwork permanent deletion behind an explicit second confirmation. Resolve deletable paths only from validated artwork ownership records; skip and report unknown or shared paths. Add tests asserting source images, shared assets, model weights, and other artworks remain unchanged.
loop: until deletion-boundary tests pass
max_iterations: 3
verify: python -m pytest tests/unit -q -p no:cacheprovider
gate: human

- [ ] **Step 6: Inspect task lifecycle and retry behavior**
action: Map current generation, segmentation, and export task states, persistence, progress events, duplicate submission handling, and error reporting. Do not claim stage-level progress unless the backend exposes it.
loop: false
verify: git status --short

- [ ] **Step 7: Add consistent task state and safe retry tests**
action: Define and implement the smallest compatible task state/error contract supported by the current backend. Ensure UI, API, manifest, and output paths agree for success and failure; prevent duplicate retries from creating unsafe duplicate outputs.
loop: until task lifecycle tests pass
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/unit -q -p no:cacheprovider
  - type: shell
    command: go test ./...

- [ ] **Step 8: Separate segmentation quality from PSD validity**
action: Add structured quality findings for missing required parts, split degradation, occlusion completion evidence, and preview readiness, while keeping PSD write/readback status independent. Represent unsupported or unverified checks as unknown rather than pass.
loop: until quality and export contract tests pass
max_iterations: 3
verify: python -m pytest tests/unit -q -p no:cacheprovider

- [ ] **Step 9: Harden PSD write/readback contract**
action: Verify successful write, file readability, canvas, layer order, group structure, and visibility against the manifest. Cover write failures, malformed files, readback failures, and quality-failed-but-file-valid outputs without conflating their states.
loop: until PSD export contract tests pass
max_iterations: 3
verify:
  - type: shell
    command: python -m pytest tests/unit -q -p no:cacheprovider
  - type: shell
    command: go test ./...

- [ ] **Step 10: Complete interface states and recovery feedback**
action: Add or align empty, loading, running, failed, trashed, restored, export-valid, and quality-warning states with the verified API contract. Ensure destructive actions display the exact artwork name and deletion boundary before second confirmation.
loop: until UI tests cover all lifecycle states and destructive confirmation
max_iterations: 3
verify:
  type: shell
  command: npm run lint

- [ ] **Step 11: Run cross-layer regressions and inspect real output**
action: Run relevant Python, Go, and frontend suites; generate or use a local test artwork; inspect its manifest, PSD readback report, and composite preview. Report structural validation and visual acceptance separately. Do not upload user assets or overwrite prior outputs.
loop: false
verify:
  - type: shell
    command: python -m pytest tests/unit -q -p no:cacheprovider
  - type: shell
    command: go test ./...
  - type: shell
    command: npm run lint
  - type: human-review
    check: Confirm no user source image, shared asset, model weight, unrelated artwork, or sensitive file was modified or uploaded; review visual result and status semantics.
gate: human

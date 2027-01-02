# Native completion evidence completed

The assigned native metadata task is implemented. Product changes are in native/studio/src/inference.rs. Focused tests are native/studio/src/inference_evidence_tests.rs. The only edit outside these two Rust files is the required evidence default in a Segmentation constructor in the retouch.rs test. No UI, live_preview, mesh, Python, model weights, GUI, installer or dependency changes were made by this task.

Layer now carries one Evidence map alongside its stable ID. Segmentation carries one aggregate Evidence map. This keeps the existing immutable merge_visible_pair signature and the UI undo/redo layer snapshots unchanged. Serde flattened fields persist evidence using the existing manifest shape, filtered again during import and export. Stable IDs survive rename, reorder, project save/open and native model-pack export/open.

The whitelist retains aggregate parsing, standard_profile, completion_strategy_requested, completion_method_counts, generated_part_count, review_required and completion_* fields. Layers retain completion_* fields plus completed, completed_pixels, filled_pixels, filled_count, synthesized, status, provenance, split_limited, split_warnings and review_required. Unknown fields are discarded, so evidence cannot overwrite actual id, name, file, groups, opacity, visibility, model, canvas or layers. Existing relative PNG file rules remain unchanged. Export also validates stable IDs before writing.

Unchanged imported evidence is qualified as source_pixels per layer and source_manifest for aggregate evidence. Per-layer completion_source_layer_id and aggregate completion_source_layer_ids preserve identity. A pixel replacement that actually changes pixels records source_pixels_changed and review_required=true while retaining historical measurements. No-op or rejected replacements leave evidence unchanged. New layers record added and unassessed_pixels without AI success fields. Merges get a new ID, derived status, source_layers scope, immediate source IDs and a flat source-evidence catalogue containing original measurements and intermediate derived provenance. Repeated merges retain original measurements without recursive nesting. The bounded merge API returns None when the resulting metadata exceeds its budget, leaving the current document unchanged.

On export, additions, removals or copies mark aggregate evidence layer_set_changed, and edited/derived/new pixels mark source_pixels_changed. Source counts remain historical with explicit source_manifest scope. They are not recomputed into current pixel-quality claims. Existing aggregate source provenance persists across further project and model-pack reloads.

Metadata is bounded by maximum depth 12, 8192 JSON nodes per map, strings at most 16384 bytes, arrays at most 2048 items, objects at most 256 entries, 128 metadata fields, 64 KiB per layer, 256 KiB aggregate, and the existing 1 MiB complete manifest budget. These are structural limits, not recalibrated quality scores. Oversize import/export fails without success artifacts. Plain old files with no evidence remain plain and retain old defaults.

Validation completed locally with exit code 0
- 13/13 inference tests passed, comprising 10 new evidence tests and 3 existing inference regressions.
- 5/5 existing PSD regressions passed.
- 1/1 retouch stale-pixel/stable-ID target regression passed.
- Total 19 targeted tests passed.
- The file-readback test writes two 40×60 RGBA PNGs, imports their evidence manifest, renames/reorders/changes visibility and opacity, exports and reopens, saves and opens a real project, exports a real native model pack, removes the original input directory, then reopens the packaged project and checks stable IDs, exact pixel buffers and evidence.
- Additional tests cover edits, no-op edits, rejected dimensions, derived and repeated merges, new layers, removed/copied layers, legacy missing IDs and evidence, reserved-field injection, invalid/duplicate IDs, bounded JSON and failed-export cleanup.
- One development test assertion initially borrowed a moved layer. That test-only assertion was corrected before the final successful run.

Commands and logs
- cargo test --offline --locked --manifest-path native/studio/Cargo.toml -j 2 inference:: -- --nocapture
  acceptance/native-completion-evidence-final-tests.log, 13 passed in 0.58s after compilation.
- Same command with psd:: filter
  acceptance/native-completion-psd-regression.log, 5 passed in 0.05s.
- Same command with repair_follows_layer_identity_and_rejects_stale_pixels filter
  acceptance/native-completion-retouch-regression.log, 1 passed.
- git diff --check for the owned files passed.
- New focused test file was rustfmt formatted.

The metadata fixture uses controlled values. This task does not validate the truth or visual quality of external model claims and does not perform a new learned GPU inference. Actual GPU SD15/LaMa quality, GUI presentation, final full native suite, final build and installation remain with root. PSD metadata is still represented in the native JSON/project path. This task does not embed AI provenance inside a standalone PSD.

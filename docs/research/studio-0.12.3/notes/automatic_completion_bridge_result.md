# Completion bridge completed

Owned product change is scripts/studio_segment_52.py. Focused regressions are in scripts/test_studio_segment_52_completion.py. No amodal/composer, model weights, Rust, or GUI changes made in this task.

run_segment_52 now accepts optional completion='auto' after the existing mode argument. Supported choices are auto, lama, classical, sd15. It passes completion_strategy=completion into composer.compose. CLI --completion has the same choices and auto default. Unknown API choices raise before input/output access. Explicit model exceptions propagate, and the CLI returns nonzero JSON error without writing a success manifest.

Both layers.json and summary.json now contain completion_strategy_requested, completion_method_counts, generated_part_count, review_required. Per-layer completion_* keys and completed/method/info/evidence are preserved, alongside completed_pixels and synthesized/degradation metadata.

generated_part_count counts accepted completed sd15_inpaint parts or parts explicitly marked is_generative in completion_info. It excludes LaMa/classical fills and procedural geometry. review_required is informational and true for completed inference, generated geometry, rejected completion, source split limitations, explicit review flags, or semantic evidence flags. It does not block export.

The bridge preserves a full completion_evidence dictionary if composer provides one. Current composer returns flattened content/boundary/hole/support/texture/semantic fields, so the bridge also collects those existing values into completion_evidence. Missing evidence stays null, it is not reported as verified. Root can add the full completion_evidence key to composer to retain additional axes.

Final validation passed 68/68 in 14.83 seconds, exit 0. It includes 21 bridge cases and 47 existing amodal pixel cases. The additional bridge integration case calls the real CPU classical LayerComposer, verifies completed hidden pixels, actual method and evidence, and JSON roundtrip. Controlled pipeline and CLI tests cover all four choices, omitted auto defaults, legacy positional arguments, unknown choices, explicit model errors, accepted generation counts, review flags and manifests. Diffusion and LaMa model results in the controlled cases are fixtures, no real learned model inference was run by this subagent. Root owns the real GPU run.

The final log is acceptance/automatic-completion-bridge-final-tests.log. Initial collection/fixture failures were environment paths for logging, Numba cache and pytest temp directories. The successful run uses LIVE2D_DATA_DIR and NUMBA_CACHE_DIR under acceptance and a fresh --basetemp under acceptance. No model downloads or weight modifications.

Actual script CLI help exited 0 and exposes --completion {auto,lama,classical,sd15}. An actual invalid-choice invocation exited 2. Logs are automatic-completion-cli-help.log and automatic-completion-cli-invalid.log. Both edited Python files pass py_compile and git diff --check. Audit is studio-main/docs/audit/020_AUTOMATIC_COMPLETION_BRIDGE.md.

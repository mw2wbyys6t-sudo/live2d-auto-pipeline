# Packaging provenance and staging completed

The plaintext task file was read. Ownership is limited to scripts/build_desktop_bundle.py, its new provenance test file and audit notes. No Rust, UI, inpainting, installer or other agents' source files were edited.

The builder now includes native_source with the exact selected Rust/Cargo/Inno files, an aggregate SHA256 over the sorted relative-path/hash map and expected native version. It separately records the actual staged native_shell bytes with build_source_verified false. Git fields remain available. No binary/source build equivalence is claimed.

Focused packaging regressions passed 60/60 in acceptance/packaging-provenance-tests-final.log. The first run had one fixture newline expectation failure on Windows and 58 passes, retained in packaging-provenance-tests.log. The fixture was corrected to compare actual on-disk bytes and an explicit line-ending sensitivity test was added.

Incremental staging completed with exit code 0. Log is acceptance/packaging-provenance-stage.log. The supported builder command used --skip-python --skip-wheels --skip-native --skip-download, dest acceptance/final-bundle, a local evidence cache and the validated queue-fix Go binary. Direct staging directories were checked for links before refreshing generated outputs. No dependencies or models were downloaded. Old metadata snapshots and new metadata snapshots are saved as packaging-provenance-stage-build-info-before.json / after.json and the corresponding manifest files.

All 20 mandatory imports passed using the actual embedded CPython 3.12.10 interpreter. Actual ORT providers are DmlExecutionProvider and CPUExecutionProvider. Optional sherpa_onnx remains missing and its warning is preserved. The release gate validated 29,970 files and 41 approved model resource files. Inventory total bytes are 5,845,021,861, excluding the manifest itself. torch/_inductor/test_operators.py remains present, 890 bytes.

Independent readback passed in acceptance/packaging-provenance-readback.json and .log. The standalone helper acceptance/verify_packaging_provenance.py recomputed the native map aggregate and independently rehashed 210 application/critical root files against the new release manifest. NOTICE matches the current source. The staged Go SHA256 is exactly 3a13eb35786aac28757861e4e126b51c300d6d131e2d3a4dfd33763c2fcb3915.

Native source snapshot has 52 files, expected version 0.10.13 and digest 0d0d44ebb6ee5a492d617240f8dc0a979d00cc0dd33b740d8d412f6b6f4a71fa. The actual staged native shell is still the old binary, SHA256 5361dd28a8439717244b69ab7dbf6101634578b71633ecf64c90eaf2a781b262, 15,872,512 bytes, with build_source_verified false.

IMPORTANT FINAL HANDOFF. Other agents continued source development during this staging run. Readback detected current native changes in live_preview.rs, main.rs, project.rs, ui_workspace.rs, and app changes in core/segment_engine/composer.py and scripts/studio_segment_52.py. Thus this is an intermediate validated snapshot, NOT the final candidate. Root must copy the final native release executable to final-bundle/pygmalion-studio.exe, then rerun the same builder refresh after source stabilizes. This will update app/, source metadata, actual shell hash and the release manifest together. Do not build an installer from the present stale snapshot.

Audit is studio-main/docs/audit/022_RELEASE_PROVENANCE.md. No installer, Rust edits, UI operations, Git commit or external upload was performed by this helper. No other agent's product files were overwritten.

# Folded arm 024 completed

Final real CPU output is acceptance/folded-024/Lucy-final/layers.json. SHA256 509eea25ace5e237053df7008501ed2532dd32fec07bf62eb7642f4a38ba082a. All 38 layer PNGs and the manifest are identical to the Lucy-cpu candidate already rendered with the updated hair owner. The separately issued hierarchy fix followed these outputs and is described in acceptance/hierarchy_024_result.md.

## Scope and implementation

Changed core/segment_engine/part_split.py and composer.py, added folded_arm.py and test_folded_arm.py. No changes to Rust, segmentation script, installer, model weights, user source or installed runtime. No GUI, GPU, network, release build or git operations. The CPU source run used the current repository code, with verified installed models read locally.

The parser requires a raised hand above an independent shoulder, a sustained direct downward cuff contact and an image-supported separation between two materials. A smooth row-wise RGB edge path follows the sleeve from the true hand contact toward the elbow. The calculation normalizes horizontal orientation, so the mirrored case uses the same logic. It has no character identifiers or fixed source coordinates.

A shared opaque elbow disk uses source pixels only. An existing foreground sleeve overlap is preserved to avoid pushing the elbow behind completed torso artwork. Upper-arm samples remain on the shoulder. Unsupported, hanging, separated, low-contrast, missing-hand and insufficient-contact cases retain the old path. The original seven-angle straight-arm scan uses the top of a forearm as its interface. For a raised forearm this is the wrist. Folded geometry now checks both materials across the full shared elbow disk at 13 rotations from -135 through +135 degrees. The scan requires at least 90% shared support and retains the existing gap limits. It remains a local geometry test. Altered ownership carries a provenance tag, review requirement, split warning and numerical folded material evidence.

## Real evidence

The source is validation-013/licensed-art/Lucy.png, SHA256 9d738709490d6555eae7b1172c76c5ea1dd2b34da2c7052dd52a584325151e77. Plain source and installed pre-fix manifests each have SHA256 2bb8962256d05dd6b809956eb43003123c9281350c780d53b5f73a462767fedf.

The final 1024-pixel professional CPU run exited 0 in 78.368 seconds. It emitted 38 layers, 2 lama_onnx fills and 3 laplace_harmonic fills, with no SD15 generation. The input model revision is 0b0608310fb7a89e32ecd7397147a249540cf1e7.

At the 717 by 1024 output resolution, all 56 directly adjacent downward cuff contacts belong only to arm_lower_R. The hand pixel [243,414] and forearm pixel [243,415] therefore use the child role. The measured shoulder sample near [270,396] remains on the upper arm. The elbow disk is centered at [252,551] with radius 27. Reflected full-resolution masks are pixel-exact mirror images. Nova and Kenney controls on both sides keep the original branch.

All 14,928 raw arm pixels were read back from the final arm pair with exact source RGBA values and no missing samples. All 36 non-target layer RGBA buffers, including the hand, match the installed baseline. The whole rest composite has zero changed RGB samples. Exactly 47 alpha samples differ from the old 0.10.13 stack. Each of those 47 values now equals the original source alpha. Every previous value was independently confirmed as the result of blending the same source edge twice. For example, source alpha 160 was formerly 220 and is now 160.

Two separately generated 0.10.13 diagnostic derivatives preserve the old stacked edge alpha as well and therefore have zero full-composite RGBA differences, while transferring cuff ownership. Both are retained at folded-024/Lucy-isolated and Lucy-installed-isolated. The first isolated attempt changed 624 RGB samples by moving a sleeve behind an intervening shirt. The final implementation preserves the existing foreground overlap, resolving those 624 differences.

Raw and emitted folded-cap scans both pass all 13 rotations, with zero measured gap95, gap_max and crack pixels at the cap. A deliberately removed lower cap is correctly rejected, with measured gap95 23 and gap_max 28 pixels. See folded-024/geometry.json.

The independent hair owner rendered the exact Lucy-cpu PNGs and motion through its new attachment candidate. Their before/after readback is acceptance/hair-024/Lucy-cpu-2-qa.json. All 42 candidate frames have zero detached thresholded area, zero inverted triangles and zero edge frames with unchanged sampled parameters. The previous hair-only correction left a detached hand in 22 frames on the old source. With this ownership correction the combined result has no detached thresholded pixels in any of the 42 samples.

This is a bounded material ownership result. Visual inspection of the combined contact sheet still shows a narrow, sharply bent sleeve in large rotations, occluded upper-arm texture is not reconstructed here, and Lucy remains cropped at the lower legs. Connected alpha alone cannot prove natural movement. No full naturalness or installation claim is made.

## Commands and logs

All paths below are under acceptance/folded-024. The environment used CUDA_VISIBLE_DEVICES=-1, HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1, LIVE2D_MODELS_DIR pointing to acceptance/installed-0.10.13/models, and local workspace data/cache paths.

- capture.py and capture.log verify current source module paths and save the real CPU raw/split masks as raw-lucy.npz and split-lucy.npz.
- partition_readback.py and partition-readback.json verify isolated rest geometry and historical-composite equality.
- python -X utf8 scripts/studio_segment_52.py --mode professional --max-side 1024 --completion auto --image ../validation-013/licensed-art/Lucy.png --output ../acceptance/folded-024/Lucy-final
- Lucy-final.log, Lucy-final/summary.json, Lucy-final/layer_provenance.json, full_readback.py and Lucy-final-readback.json provide actual pixel proof.
- verify_geometry.py, verify-geometry.log and geometry.json contain all 13-angle cap checks plus damaged negative control.
- pytest-c.log records 65/65 tests passing in 7.55 seconds for the folded, elbow, garment, limb, custom segmentation, body boundary and standard hierarchy suites. The later side-label follow-up log pytest-d.log records 41/41 passing for the updated hierarchy and folded arm tests. Counts overlap.
- The full readback diagnostic initially expected unchanged legacy alpha and then revealed the 47 duplicated edge samples. A diagnostic-script variable shadowing issue was corrected before the final successful raw RGBA check.

Source-level material and hierarchy work is ready for the next bundle. The earlier 0.10.13 installation remains unchanged.

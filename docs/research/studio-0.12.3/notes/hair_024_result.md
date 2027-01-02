# Hair attachment 024 implementation and validation

## Scope

The bounded hair attachment fix is implemented and verified for the three requested native software-render fixtures. It preserves the original back and side material groups and the current project/mesh document format. Only the three layer draw/measurement call sites in native/studio/src/live_preview.rs and its new live_preview/hair_attachment.rs child were edited for this task. Root-owned enum, bind_limbs, layer fields, metrics fields and mesh_document changes were retained.

The old 0.10.13 installation has not been changed by this work. No release build, installer, GUI action, network operation, source image edit or audio output was performed.

## Implemented behavior

- Detect actual front/back alpha contact in rest canvas space. A second optional contact lets side braids follow the back attachment, then the crown. Parent groups are selected from active visible material roles on each drawing pass, so stored native overrides and hidden layers are respected.
- Compute the parent pose at the same canvas point with the parent's own local crop height. This includes the original requested head transform, editable warp and XPBD motion. Parent and child therefore agree at the bound root even when their crop sizes differ.
- Smoothly return to the child strand's own projection, depth and XPBD behavior toward the tip. No global head-angle attenuation, relabeling, alpha growth, island filtering, sprite replacement or motion edits were made.
- The GUI draw path, software draw path and camera-envelope calculation use the same attachment helper. No persistent rig schema change is required because the root is derived from the original material alpha at runtime.

## Explicit implementation choices

Visible source alpha of at least 64, three contact scan rows and initial contact within the first third of a strand are the current acceptance criteria. Per-axis sampling is bounded to 128 probes for broad intersections. The first 65% of a front/back contact band or the side/back contact band is attached up to 48% of the strand height. The original tip motion is fully recovered by 95% of the crop height. These source-shape heuristics preserve normal fallbacks for nonoverlapping, hidden or tip-only contacts. They are not a general solution for arbitrary hair topology.

## Native tests

The focused hair suite passes 4 tests. It verifies different parent crop heights and distinct moving XPBD chains, exact shared crown coordinates at the nine extreme head-pose combinations, independently animated free tips, side-to-back-to-crown chaining, neutral geometry identity and rejection of hidden, empty, rebound or tip-only intersections.

The full normal offline native suite passed 141 tests with 1 existing explicit local diagnostic ignored. Test logs are acceptance/hair-024/tests-2.log and native-all-tests.log. Production code was built using cargo build --manifest-path native/studio/Cargo.toml --offline. The debug verification executable is acceptance/hair-024/hair-2.exe. Its SHA256 is 3a568568cff2e389ac226b09bac5b877104c2b954b960e1f452f311ff8289f89.

## Native renders and independent PNG readback

Each requested sample used the same 42-frame real dance, 27 input tracks, unchanged input frame times and values, and unchanged resolved parameters. The canonical input-frame SHA256 is 8a70bbe6a531481473d71a908df0f95ceafe23558fb310a7c71ef5944cc65577. The raw motion SHA256 is 1856e269f06ae21789e0b172b51cfe5e8f60ad70e5a230a1afd7407f46ee1ac4.

| Fixture | Substantial separated frames before | After hair only | Average detached alpha area after | Inversions | Frames touching output edge |
|---|---:|---:|---:|---:|---:|
| Lucy-auto-waist | 37 | 22 | 1.18939% | 0 | 0 |
| Nova | 0 | 0 | 0% | 0 | 0 |
| Kenney-female | 30 | 30 | 0.17610% | 0 | 0 |

The readback uses alpha >=64 and 8-connectivity, with 20 pixels as the threshold for a substantial component. Average detached area includes every detached thresholded pixel. The raw PNGs and native reports remain available under acceptance/hair-024/Lucy-2, Nova-2 and Kenney-2. Results are in report-2.json and each *-2-checked.json. Native renders, labels and source-coordinate derivative runs exited 0.

## Direct proof of material identity and attachment

The same native executable rendered two RGB-only diagnostic derivatives with all original alpha bytes preserved. The output array alpha for the normal, label and source-coordinate renders matches exactly on all 42 frames. The viewport, input values, resolved values and native material bindings are unchanged. Original input PNG hashes were checked against the existing private attribution manifest.

- hair_back had 23 disconnected frames in the previous frozen analysis. It is now visible in all 42 frames, with 17,515 confidently attributed connected pixels and zero detached attributed pixels.
- hair_back_right remains visible in all 42 frames, with 29,594 confidently attributed connected pixels and zero detached attributed pixels.
- hand_R remains disconnected in exactly 22 frames with 28,890 confidently attributed detached pixels in the unmodified original Lucy-auto-waist segmentation. This is the same isolated hand count measured before the hair fix.

The contact sheet acceptance/hair-024/comparison-2-checked.png shows five before/after head details. The full readback is attribution-2-checked.json. The reproducible private helper is acceptance/validate_hair_024.py, invoked as python -B ../acceptance/validate_hair_024.py 2 from the studio-main directory.

## Additional cross-owner integration smoke

The segmentation owner subsequently made folded-024/Lucy-cpu/layers.json and Lucy-isolated/layers.json available. Both were rendered with the same hair-2.exe without altering the segmentation owner's artifacts. Both full 42-frame runs have zero detached alpha area, zero inverted triangles, zero output-edge frames and the unchanged input frame hash. This verifies the material-ownership and hair changes work together on this sample. The isolated hand remains independently reproducible with the old Lucy-auto-waist input.

The combined reports are acceptance/hair-024/Lucy-cpu-2-qa.json and Lucy-isolated-2-qa.json. The combined actual source render contact sheet is Lucy-cpu-2-qa-candidate.png. The updated source material split belongs to the segmentation owner, not this hair change.

## Limits

Visual inspection confirms crown connectivity and improved braid attachment. The combined Lucy source still exhibits narrowed or sharply bent sleeve contours on large elbow rotations. Some segmentation boundaries and face/eye details remain visible. Kenney retains small isolated components, and Lucy is cropped at the lower legs. A one-component alpha image cannot establish natural animation quality.

Custom hand-sculpted parent mesh keyform offsets are not sampled barycentrically across material charts by this attachment helper. The shared anatomical pose, depth, warp and physics are evaluated at the current canvas point. The helper is bounded to two parent links and one selected parent per layer. Materials containing multiple independent locks in a single image, sparse alpha and unusual overlaps require separate review. Full back/side topology editing is outside this correction.

The source is ready for root-owned integration and release verification. This report must not be used to claim that all character production or dancing quality requirements have passed.

# Independent dance image diagnostics

No product source edits were made by this helper. A concurrent edit to the same anatomical functions was detected before this helper could apply its first patch. The failed patch was not applied. Details are in dance_seams_parallel_notice.md.

## Actual local baseline runs

All inputs use the newest boundary-015 segmentation and the unchanged dance-live.motion3.json. Three styles were rendered by the copied baseline binary dance-seams/before.exe, with 42 PNG frames per character. Motion parameter sample hashes are identical for all three.

A separate Python/NumPy/SciPy PNG readback checks actual dimensions, nonempty alpha, frame counts and edge-alpha pixels. It also reports connected components at alpha >=64 using 8-connectivity. Components smaller than 20 pixels are omitted from the component count. These values are diagnostics and must not be treated as proof of naturalness because source gaps, hair ornaments and intentional separation also contribute.

| Character | Frames with multiple substantial components | Maximum components | Average alpha area outside largest component | Reported inverted triangles | Actual PNG frame-edge pixels |
|---|---:|---:|---:|---:|---:|
| Nova | 1 / 42 | 2 | 0.00094% | 0 | 0 |
| Lucy | 32 / 42 | 4 | 23.18223% | 0 | 0 |
| Kenney | 31 / 42 | 2 | 0.18056% | 0 | 0 |

Visual baseline review confirms severe Lucy arm and torso disconnection. Its arm_upper_R contains part of the folded forearm in addition to the upper arm. Independent per-layer rigid transforms therefore tear a single visible forearm. Nova remains substantially more connected, though elbow and shoulder contours deform visibly. The source Lucy canvas is cropped at the lower legs, so this fixture cannot validate complete feet.

## Evidence

- dance-seams/Nova-before-contact.png
- dance-seams/Lucy-before-contact.png
- dance-seams/Lucy-limb-crops.png
- dance-seams/Nova-qa.json and Nova-qa-baseline.png
- dance-seams/Lucy-qa.json and Lucy-qa-baseline.png
- dance-seams/Kenney-qa.json and Kenney-qa-baseline.png
- validate_dance_seams.py

The validator can compare an improved render against the baseline and asserts exact preservation of all frame sample times, frame indices and input parameter values. Example command from studio-main is `python ../acceptance/validate_dance_seams.py ../acceptance/dance-seams/Lucy-before --candidate ../acceptance/dance/NEW_LUCY_RENDER --out ../acceptance/dance-seams/Lucy-compare.json`.

No installation, final binary or improved-render quality claim is made by this helper.

## Current candidate after2 readback

The after2 output in dance/seams-after2-Nova has 30 reported inverted triangle incidences. Lucy-final has 467. Both preserve all input parameter frames exactly. All PNG dimensions/frame counts/edge-alpha checks pass. Nova's component disconnection disappears at the measured threshold. Lucy still has multiple substantial components in 23 of 42 frames, versus 32 before. Its average alpha area outside the largest component changes from 23.18% to 20.29%. This is partial improvement with a geometric regression, pending visual review and continued fixes. Independent reports and sheets are in dance-seams/Nova-after2-qa* and Lucy-after2-qa*.

## Rest-pose control

A further control composites all visible PNG layers at their original canvas positions. Nova, Lucy and Kenney all form one alpha-connected substantial component, with detached alpha fraction 0. Source-assembled controls are dance-seams/Nova-rest-composite.png, Lucy-rest-composite.png and Kenney-rest-composite.png, and measurements are in rest-connectivity.json.

Lucy has a crossed forearm obscuring the waist. The clothes_top layer contains a missing strip beneath that forearm. When the arm moves away, the formerly occluded waist becomes a visible gap. The existing neutral composite hides this hole behind the arm. This requires actual hidden-clothing completion in addition to joint deformation. Current dance after2 still exposes it. A fixed zero-inversion renderer alone cannot satisfy this case.

## Separately copied candidate build

An offline cargo build succeeded. This helper copied a distinct candidate executable with SHA256 3EE374256F35D1C462B815789536B39577FF6A1781C2EAA10FE5A92F12B44867, at live_preview.rs hash E7632D17712F262F43C949971EDD6BDC0D4336DCD9BFC6EF65A9AAEAAAAD771A. Its renders are dance-seams/Nova-candidate, Lucy-candidate and Kenney-candidate, each42frames. Exact input parameter frame hashes match baseline. No clipping-edge pixels occur. However reported inverted triangle incidence counts are Nova3018, Lucy992, Kenney1486, so this captured intermediate binary is unsuitable as a final verified release. The separately produced later after2 renders have fewer inversions as described above. Do not mistake the copied intermediate executable for the final source state.

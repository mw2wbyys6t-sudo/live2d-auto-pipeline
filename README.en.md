<p align="center">
  <img src="docs/assets/branding/banner.png" alt="Pygmalion Studio — From Image to Living Character" width="100%">
</p>

<h1 align="center">Pygmalion Studio</h1>
<h3 align="center">One Illustration In, a Living Character Out: Open-Source Pure-Native Live2D Production &amp; Real-Time 2.5D Driving</h3>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.12.4-ff5a8a?style=flat-square" alt="version 0.12.4">
  <a href="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/ci.yml"><img src="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI/CD Pipeline"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--only-42e3d4?style=flat-square" alt="license AGPL-3.0-only"></a>
  <img src="https://img.shields.io/badge/Desktop-Rust%20%2F%20egui%200.33%20Pure--Native-a78bfa?style=flat-square" alt="Rust egui 0.33 Pure-Native">
  <img src="https://img.shields.io/badge/Core-Python%203.12%20%2B%20Go%201.26%20%2B%20C%2B%2B17-38bdf8?style=flat-square" alt="Python 3.12 + Go 1.26 + C++17">
  <img src="https://img.shields.io/badge/Release%20Platform-Windows%2010%20%2F%2011%20x64-0078D4?style=flat-square" alt="Windows 10/11 x64">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong>
  <br>
  <a href="#1-what-is-pygmalion-studio">Positioning</a> ·
  <a href="#2-core-features-and-status">Features</a> ·
  <a href="#3-results-and-reproducible-experiments">Real Results</a> ·
  <a href="#4-core-algorithms-and-mathematics">Algorithms</a> ·
  <a href="#5-automated-workflow-and-data-flow">Workflow</a> ·
  <a href="#6-architecture-and-trade-offs">Architecture</a> ·
  <a href="#7-user-guide">User Guide</a> ·
  <a href="#8-limitations-roadmap-and-contributing">Roadmap &amp; Contributing</a> ·
  <a href="#9-licenses-and-third-party-notices">Licenses</a>
</p>

---

## 1. What Is Pygmalion Studio?

**Pygmalion Studio** is an open-source **automated Live2D production and local real-time driving workbench**. Given a text prompt, a flat character illustration (PNG/JPG), or a vector SVG, it runs the structural pipeline from start to finish: **image generation → part recognition and semantic layering → occlusion (amodal) completion → vector boundary governance → adaptive triangle meshing → anatomical skinning and deformer rigging → expressions, motion and physics → real-time 2.5D preview and desktop-pet deployment**. It also exports a layered PSD for refinement in Live2D Cubism Editor.

**Why it exists**
Building a Live2D model by hand typically means splitting dozens of parts in Photoshop, repainting skin and clothing hidden behind bangs or sleeves, then placing triangle meshes and Warp/Rotation deformers by hand in Cubism Editor — days to weeks even for experienced riggers. Most AI image or cutout tools stop at a single flat PNG that cannot move. Pygmalion Studio automates the structured middle of that pipeline and hands you either a rig-ready starting point for Cubism Editor or a model our native Rust 2.5D engine can drive right away.

| Dimension | Manual PS + Cubism Workflow | Typical AI Image / Cutout Tool | **Pygmalion Studio** |
|---|---|---|---|
| Core deliverable | Layered PSD + `.cmo3` + `.moc3` | Flat character PNG or single foreground mask | Layered PSD + native 2.5D model pack (mesh, rig, physics, motions, expressions) |
| Occlusion completion | Artist repaints back hair, torso, joints by hand | None, or whole-image inpainting without part ownership | Motion-aware Amodal fill + eyelid/mouth-cavity synthesis + expansion & connectivity guards |
| Mesh and rigging | Hand-placed vertices, manual Warp/Rotation | Not supported | 8-stage auto-meshing, 4 anatomical weight rules, automatic Warp+Rotation deformer tree |
| Ready-to-animate? | Only after full Cubism Editor work | Cannot be driven as a model | **Runs immediately in the built-in Rust 2.5D engine**, including floating desktop pet, physics and lip sync |
| Official Cubism workflow | Native official editor path | Not supported | PSD + `layers.json` into Cubism Editor (Editor saves `.cmo3`); plus an **experimental, default-off** `.moc3` container compiler |
| Architecture and privacy | Commercial desktop software | Usually cloud web services | **100% pure-native desktop (no WebView, Tauri, or local web UI)**; encrypted local key vault; camera/mic/network TTS off by default |
| License | Proprietary commercial license | Closed service | **AGPL-3.0-only**, with an in-tree C++17 kernel and Clipper2 (BSL-1.0) you can audit |

**Who is it for?**
- **Creators and streamers with little modeling experience**: turn an illustration you own into a character that turns its head, blinks, smiles, lip-syncs to speech, sways with physics, and sits on your desktop.
- **Indie game / VTuber developers**: prototype characters and desktop companions fast, batch-test candidates, or generate clean initial PSDs and bindings for a human rigger to polish.
- **Graphics researchers and open-source contributors**: study occlusion completion, pixel–vector hybrid topology repair, adaptive meshing, and 2.5D projection with reproducible benchmarks and a clean C ABI boundary.

**Who should look elsewhere?** Anyone expecting "zero human review and production-grade commercial Live2D quality on every image out of the box." Complex layered costumes, dramatic perspective, extreme raised-arm poses, ultra-thin strands, and elbow seams still require review or Cubism Editor polish. We state this plainly in code, tests, and [Limitations](#81-honest-limitations).

### Three Delivery Paths and Our Evidence Labels (Read This First)

| Path | Deliverable | Maturity | What it means |
|---|---|---|---|
| **A. Layered PSD to Cubism Editor** (recommended official path) | RLE `.psd` + `layers.json` + `cdi3.json` | **A (verified)** | Every PSD layer matches its exported PNG pixel-for-pixel. Import into Cubism Editor, refine, and let **Cubism Editor** save `.cmo3` and official exports. **Pygmalion does not generate `.cmo3`.** |
| **B. Native Rust 2.5D Direct Driving** (no Cubism runtime) | Layered model pack + Rust `LivePreview` 2.5D engine + XPBD physics + floating pet | **A (render & physics verified)** | Self-contained CPU software rasterizer and parameter solver. Drives head turns, blinks, expressions, lip sync, and hair physics locally without Cubism Core. |
| **C. Experimental `.moc3` Compilation** | `.moc3` / `model3.json` written by our own container compiler | **C (experimental, off by default)** | Produces a container that passes the official Cubism Core consistency check, but is **not an official exporter**. Hidden in the UI by default (`allow_experimental_moc3=false`); GL rendering/playback checks require a separate verified environment. |

> **Evidence grading (follows `AGENTS.md`):**
> **A** = implemented and verified within the stated scope; **B** = implemented, full verification still pending; **C** = partial or with known gaps; **D** = not implemented.
> All "measured" numbers in this document were produced on the current `main` (`0.12.4`) in a Linux 2-vCPU container without a GPU. Static code reading, unit tests, and real host verification are always reported separately.

## 2. Core Features and Status

All entries below reflect `main` (`0.12.4`). **Layer counts, deformer counts, and vertex counts are data-dependent, never fixed constants.**

| Capability | Implementation and entry points | Evidence | Prerequisites and honest limits |
|---|---|---|---|
| **Character image generation** | Multi-provider router (`core/image_gen/router.py`) + Live2D prompt template and layerability scorer (`portrait_spec.py`). Default cloud provider is **MOSS** (`moss-image-sft-1.0`); also ComfyUI / SD WebUI / Seedream / SenseNova / OpenAI-compatible endpoints | **A** (MOSS key vault and free probe path verified; billed image generation depends on your own API key) | Paid providers need API keys. `auto_fallback` moves to the next provider on failure and cleans temp files. `LIVE2D_LOCAL_ONLY` forces local-only. `local_placeholder` is an offline test fallback only. Pollinations has been fully removed. |
| **Person detection & foreground gating** | Bundled **ISNet anime foreground** ONNX (`isnet-anime.onnx`), **YuNet** face detector, `pose_landmarker.task`, `face_landmarker.task`; `VisualUnderstandingEngine` extracts framing, proportions, facial anchors, occlusion and clipped-edge flags | **A** (understanding anchors and `layer_qa` verified) | Weight-free `SelfSplitSegmenter` additionally uses Canny edge barriers, connected components, and facial feature splitting. Chibis, furries, or multi-character canvases reduce accuracy. |
| **Automatic layering** | Two paths: (1) production `SemanticSegmenter(model_type="isnet")` + `LayerComposer`; (2) local weight-free 52-slot `SelfSplitSegmenter` (`scripts/studio_segment_52.py`); plus direct vector SVG intake (`core/segment_engine/svg_source.py`, mapping SVG labels to rig slots) | **A** (53-layer SVG split and 39-layer full build both executed) | Output layer count varies (we measured 37, 39, 53, etc.), not a fixed "52" or "43". `--mode` options: `auto / fast / standard / professional / professional_lined / universal`. |
| **Occlusion completion (Amodal)** | `LayerComposer` motion-aware completion: round joint caps (`synthesize_limb_joint_caps`), synthesized eyelids (`_synthesize_eyelid`), mouth cavity (`_synthesize_mouth_cavity`, `rest_opacity=0`); optional LaMa / SD1.5 Inpainting | **A** (rule/classical fill and eyelid/mouth synthesis verified in output PSD and `layers.json`) | **LaMa and SD1.5 weights are not bundled** — download them after accepting their licenses in Optional Models. `pix2gestalt` is a placeholder/historical stub, not a working foundation model. |
| **Pixel + vector boundary refinement** | In-house C++17 kernel (`core/cpp_core`) with **Clipper2 1.5.4**: dedup + RDP simplification, safe offsets, boolean union/intersection/difference, overlap arbitration, `EvenOdd` hole triangle filtering, Schneider cubic Bézier fitting | **A** (`cpp_clipper2` verified in synthetic benchmarks and 53-layer arbitration) | CLI `--boundary-refine {pixel,pixel_only,opencv,opencv_approx,clipper,clipper_hybrid}`; **defaults to `pixel` (legacy behavior) when omitted**. Not yet exposed as a toggle in the desktop Go/Rust settings panel — use CLI or Python API `run_segment_52(..., boundary_refine=...)`. |
| **Auto point placement & meshing** | `live2d_builder/mesh/generator.py` 8-stage pipeline: curvature contour points, anatomical seeds, hexagonal staggered lattice, Delaunay, cross-component filtering, half-weight Laplacian relaxation, 4 coverage passes, aspect-ratio red-green bisection | **A** (39 meshes, 5,259 vertices, 6,989 triangles, 0 uncovered pixels verified) | Density scales with part size and canvas parameters; tiny fragments fall back to compact patches. |
| **Deformers & auto rigging** | Parent-first **Warp + Rotation deformer tree** (`RootTravel → BodyRotationZ / BodySway → NeckBand / HeadRig / hair Swing / EyeBlink / Brow / Mouth / Shoulder-Arm / Skirt / Leg`); 4 anatomical weight rules + 4 diffusion passes | **A** (25 deformers and 51 parameters in this build; dynamic fold audit `passed=true`) | Forearm delivery uses local `ElbowBend` warps driving `ParamArmLB/RB`. **Extreme raised-arm poses can still show local elbow seam gaps** (`wave` peak, scope C). Deformer count varies with parts (25 here; older samples had 32). |
| **Motion & expression generation** | 28 standard `.exp3.json` expressions + 9 built-in `.motion3.json` motions (`idle, look, nod, talk, wave, walk, cheer, dance, tracking_lost`) synthesized from parameter keyframe curves | **A** (`motion3_audit` 9/9 valid; 708 native-rendered frames with 0 inverted triangles) | **Procedural keyframe templates, not learned text-to-motion AI.** Only parameters with keyform/axis responses are driven. Editable in Tab `3 动画与曲线` (Animation & Curves). |
| **Physics simulation** | Offline 60 fps `.physics3.json` (`PhysicsBuilder`: decoupled hair swing/pitch, skirt, breathing, accessories); runtime **Rust XPBD** solver (`physics_engine.rs`) + C++ parameter fusion | **A** (9 chains × 3,600 frames with `dt` spikes produced 0 NaN nodes) | Chain attachments rely on semantic part recognition; unconfirmed chains are labeled as semantic suggestions in `studio-graph.json`. |
| **Facial motion capture (camera)** | Standalone Rust process (`native/face_tracker` → `face_tracker.exe`): MediaPipe **478 landmarks (468 + 10 iris) → 52 ARKit BlendShapes → Live2D parameters**, One-Euro filtering plus 5-point fallback; Tab `4 实时面捕` (Face Capture) | **B** (mapping, filter, IPC code and unit tests present, consent gate verified; long real-person live streams not hardware-tested here) | **Camera is OFF by default** (`camera_local_consent=false`). Accuracy depends on lighting, webcam FPS, and character art style. |
| **Voice TTS & lip sync** | **50 offline neural voice presets** (7 categories) on **Kokoro-82M v1.1 FP32 ONNX + `sherpa-onnx`** (**zero PyTorch**, Piper fallback); `llm_bridge/tts/lip_sync.py` frame-exact RMS + 5-band vowel timeline; Rust `param_mixer.rs` mouth ownership | **A** (lip-sync math and TTS unit tests pass) / **B** (Kokoro weights not downloaded here; synthesized speech not auditioned this round) | **Offline TTS weights are NOT bundled.** Run `python scripts/download_models.py --model tts` (or `tts-piper`) to download into `assets/models/tts/`. Also supports VOICEVOX and online Edge-TTS (`allow_network_tts=false` by default). |
| **Voice cloning** | **OpenVoice V2 ONNX** (`tone_encoder.onnx` + `tone_converter.onnx`, local ONNX Runtime, MIT, zero PyTorch) | **B** (code and contract tests in repo; cloning weights not downloaded this round) | Download via `python scripts/download_models.py --model voice-clone`. Requires explicit voice-ownership consent (UI `voice_cloning_ownership_consent` default `false` AND API `consent_confirmed=True`). Reference audio stays local. Only clone voices you own or have permission to use. |
| **Model export** | RLE layered `.psd` (Python `psd-tools` and Rust `psd.rs`), `model3.json`, `physics3.json`, `cdi3.json`, `exp3`, `motion3`, `.vtube.json` (VTube Studio mapping), experimental `.moc3` | **A** (53/53 PSD layers byte-identical; model3/physics3/vtube/exp3/motion3 generated and validated) / **C** (experimental `.moc3`) | **Official Cubism projects must be saved as `.cmo3` from Live2D Cubism Editor.** Passing unit checks does not guarantee final VTube Studio readiness without host verification. |
| **Desktop pet deployment** | (1) Native in-app floating pet window (`floating_pet.rs`, Tab `5 桌宠中心`, driven by native 2.5D); (2) `core.workflow --deploy-desktop` preparation bundle (`pet_packages/live2d_pet/` with `pet_config.json`, `run_pet.py` / `.bat` / `.sh`) | **A** (native floating window code and CI package job; CLI packaging exit 0 verified) / **C** (external-host standalone readiness) | Floating window: borderless transparent, always-on-top, click-through toggle, drag, gravity drop/soft landing, double-click jump, head-pats, speech bubbles. The CLI bundle explicitly outputs `artifact_type: "preparation_bundle"`, `deployment_ready: false`, and `deployment_blockers` when `rig_ready` or official motion playback checks fail (what we observed on this machine). |

### Native Workbench: Six Primary Tabs

The desktop app has exactly one UI process: the **Rust eframe/egui 0.33 native window** (`pygmalion-studio.exe`). There is no browser page, WebView, or Tauri shell.

<p align="center">
  <img src="docs/assets/screenshots/workbench.png" alt="Pygmalion Studio Rust egui native workbench screenshot" width="100%">
</p>

<p align="center"><sub>Real screenshot of the Rust egui workbench (UI labels in Chinese, switchable in Settings to English/Japanese). The local Go service and some models were offline when captured, and the status bar honestly shows them as offline.</sub></p>

| Real UI tab name | Purpose | What you do there |
|---|---|---|
| **`1 创作与分层`** (Create & Layer) | Image generation and part layers | Prompt MOSS/local engines (or import image/SVG/PSD), inspect the layer tree, z-order and visibility, run layering, export PSD |
| **`2 绑定与网格`** (Rig & Mesh) | Meshes, pivots, deformers | Inspect triangulations and densities, check deformer hierarchy and binding coverage |
| **`3 动画与曲线`** (Motion & Curves) | Keyframes and parameter curves | Edit timeline keyframes, load motions, inspect curves, preview playback |
| **`4 实时面捕`** (Live Face Capture) | Webcam face tracking | Grant camera consent, connect `face_tracker.exe`, tune One-Euro smoothing, drive the 2.5D preview |
| **`5 桌宠中心`** (Desktop Pet Center) | Floating companion window | Toggle the on-desktop transparent pet, configure topmost/click-through, physics, and interactions |
| **`6 批量生产`** (Batch Production) | Candidate & batch queues | Generate multiple candidate illustrations and run batch layering/build pipelines |
| Top bar **`项目`** (Project), **`设置`** (`Ctrl+,`) (Settings), **`Ctrl+K`** command palette | Project & app settings | Chinese/English/Japanese UI languages, dark/light themes, optional model downloads with license consent, key vault, consent switches, signed update checks |

## 3. Results and Reproducible Experiments

All newly added figures below were generated by running current `main` locally, using the project's **own original vector character "Atelier Courier" (苍穹邮差)** ([`docs/assets/demos/atelier-courier.svg`](docs/assets/demos/atelier-courier.svg)) and purely synthetic geometry — zero third-party character IP. In-figure captions are in Chinese; the numbers and underlying renders are exact. One historical asset, [`nona_live_motion.gif`](docs/assets/demos/nona_live_motion.gif), is also shown for reference.

### 3.1 Layering and PSD Delivery (Evidence A)

We fed `atelier-courier.svg` (512×768 RGBA) into the 52-slot bridge with C++ Clipper2 boundary refinement and PSD export:

```bash
PYTHONPATH=. python scripts/studio_segment_52.py \
  --image docs/assets/demos/atelier-courier.svg \
  --output ./out/clipper_svg \
  --mode auto --boundary-refine clipper --export-psd
```

**Measured on this machine (exit code 0, 13.80 s total):**

| Metric | Measured value | Notes |
|---|---|---|
| Layers / default visible | **53 layers / 47 visible** | `summary.json` reports `hidden_part_count: 5` (a specific subset counter); PSD `is_visible()` and `layers.json` `visible` both agree on **47 visible** |
| Boundary engine | `cpp_clipper2` on 28/30 geometric parts | Two tiny remnants (2 px hand fragment, 6 px arm fragment) used Python OpenCV fallback, honestly reported as `engine: mixed` |
| Overlap arbitration | `349 px → 0 px` (100% resolved) | Contested overlaps eliminated; additionally filled `891 px` of unclaimed interior gaps |
| Boundary refinement time | `747.39 ms` | Includes boolean ops, offsets, and topology queries |
| **PSD round-trip pixel check** | **53/53 layers byte-identical to exported PNGs (maxdiff = 0)** | Verified with `psd-tools 1.29.0` (satisfies `requirements.txt` `>=1.26.0`) via `topil(apply_icc=False)` placed at layer `bbox`; names and order match 53/53 |
| Recomposition fidelity | Composite vs. source RGB MAE = **0.119** on visible pixels | RGB is always cut from source soft alpha, never replaced by flat vector fills |
| Companion artifacts | `atelier-courier.psd` (3.28 MB), `layers.json`, `hierarchy.json`, `character_graph.json`, `cdi3` / `physics3` / `vtube.json` | Ready to open in Cubism Editor as an initial layered draft |

> **Honest warnings**: `review_required` was `true` in this run. The local weight-free `self_split` heuristic explicitly flagged **elbow `gap95` clearance, single-side arm/hand detection, and one-sided back-hair splitting** for human review. It produces a useful structural draft, not a promise of hands-off perfection.

<p align="center">
  <img src="docs/assets/readme/atelier_layering_showcase.png" alt="Atelier layering and PSD readback benchmark (labels in Chinese)" width="100%">
</p>

A 12-part visual card sheet is also in the repo: [`docs/assets/demos/atelier-courier-layers.png`](docs/assets/demos/atelier-courier-layers.png).

### 3.2 Auto-Meshing and Quality Audit (Evidence A)

The integrated model builder runs a mesh-oriented layering pipeline (hence a different layer count from the PSD-only export above):

```bash
python scripts/studio_build_deploy.py preflight --help
PYTHONPATH=. python scripts/studio_build_deploy.py build \
  --input ./atelier_input.png \
  --out ./out/build_full \
  --name Atelier --check-motion --quiet
```

**Measured on this machine (exit code 0, `elapsed_seconds` = 10.01 s in `build_deploy_report.json`):**

| Stage / check | Measured value | Conclusion |
|---|---|---|
| Layers / triangle meshes | **39 layers / 39 meshes** | 33 visible by default + 6 hidden (`hair_back`, `hair_back_right`, `neck`, `neck_shadow`, `mouth_cavity`, `skirt_inner`) |
| Mesh size | **5,259 vertices / 6,989 triangles** | Skirt `clothes_bottom`: 885 v / 1,129 t; face `face`: 305 v / 424 t |
| Topology & coverage | Uncovered pixels **0**, degenerate triangles **0**, non-manifold edges **0** | `mesh_issues: []` |
| Triangle shape quality | Max aspect ratio `12.16` (threshold `12.5`) | `peel_test` shift 10 px → max exposed-hole ratio `2.26%` (pass); `layer_qa.contract_passed: true`; `recompose_psnr_db: 26.56 dB` |
| Deformers / parameters / physics | **25 deformers, 51 parameters, 11 `physics3` settings** (24 inputs / 12 outputs) | `validation_valid: true`, `native_25d_ready: true` |
| Dynamic fold audit | 40 meshes / 349 keyforms / 18 warps / 9 rotation chains | **`flipped_before: 5 → flipped_after: 0`** (auto-fixed 5 `NeckBand` warp keyform flips); `degenerate_rest: 0`, `passed: true` |
| Motion & atlas checks | All 9 `motion3` files pass `motion3_audit` (`all_valid: true`); 28 `exp3` files written | `uv_mask_probe`: out-of-bounds UVs = **0** |

<p align="center">
  <img src="docs/assets/readme/atelier_mesh_overlay.png" alt="Atelier real triangle mesh overlay and zoomed insets (labels in Chinese)" width="100%">
</p>

### 3.3 Native Rust 2.5D Driving and Motion Rendering (Evidence A)

No Cubism Core and no OpenGL window required: we drove the workbench's built-in `LivePreview` CPU software rasterizer headlessly on the exported PSD.

```bash
cargo build --release --locked --manifest-path native/studio/Cargo.toml
BIN=./native/studio/target/release/pygmalion-studio   # Windows: pygmalion-studio.exe

# 1) Import the exported PSD into a native Segmentation document (layers.json + 53 PNGs)
"$BIN" --import-psd ./out/clipper_svg/atelier-courier.psd ./out/native_doc

# 2) 2.5D audit: rest + 9-direction head turns + 8 expression/lip poses + 24-frame sequence + 3,600-frame XPBD stress
"$BIN" --audit-25d ./out/native_doc/<exported_dir>/layers.json ./out/audit25d

# 3) Render a real exported motion3.json through the native 2.5D timeline + XPBD solver
"$BIN" --render-motion ./out/native_doc/<exported_dir>/layers.json \
  ./out/build_full/model/motions/Atelier_talk_00.motion3.json ./out/motion_talk
```

**Measured results (all exit code 0):**

- **`--audit-25d` geometry**: The native real-time mesh builder `build_adaptive_mesh` produced **4,472 vertices / 6,984 triangles** for 53 imported layers (its parameters differ from offline `MeshGenerator`, which is expected).
- **Deformation stability**: `0` inverted triangles at rest, and **`0` cumulative inverted triangles across all 42 rendered frames** (9-direction turns + expression/lip poses + 24 showcase frames). Peak 512×512 CPU software raster time: **6.21 ms/frame** (individual poses 6.13–8.39 ms).
- **XPBD stress test**: 9 chains ran **3,600 frames** with a `dt=5.0 s` spike injected every 600 frames — **`0` NaN nodes**.
- **`--render-motion` playback**: `idle` (240 frames), `wave` (228), `talk` (240) all rendered with `total_inverted_triangles: 0`, `frames_touching_edge: 0`, `frames_with_mesh_outside_source: 0`, and non-static frame-to-frame changes on `239/239`, `227/227`, and `239/239` transitions respectively. The GIF on the left below is assembled from genuine `talk` render frames.

<table align="center">
  <tr>
    <td align="center" width="38%">
      <img src="docs/assets/readme/atelier_talk_motion.gif" alt="Native Rust 2.5D talk motion rendered from motion3.json" width="256"><br>
      <sub><b>This session's render: Atelier talk motion</b><br>Rust LivePreview · 48-frame loop · 0 inverted tris</sub>
    </td>
    <td align="center" width="32%">
      <img src="docs/assets/demos/nona_live_motion.gif" alt="Historical Nona 2.5D showcase GIF" width="230"><br>
      <sub><b>Historical repo asset: Nona 2.5D loop</b><br>24-frame loop (showcase asset only)</sub>
    </td>
    <td valign="top" width="30%">
      <b>What the parameter mixer drives</b><br><br>
      • Perspective head turns (<code>AngleX/Y/Z</code>) and gaze parallax<br>
      • Eyelid openness and independent iris/pupil shifts<br>
      • Brows, mouth openness and <code>MouthForm</code><br>
      • Body sway, shoulder and local arm motion<br>
      • Hair and skirt XPBD chains<br><br>
      <sub>Known gap: large raised-arm peaks (e.g. <code>wave</code>) can still show local elbow seam misalignment. See Limitations.</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/assets/readme/atelier_rig_poses.png" alt="Native Rust 2.5D nine-direction head turn and expression/lip renders (labels in Chinese)" width="100%">
</p>

### 3.4 Pixel and Vector Hybrid Boundary Benchmark (Evidence A)

Clean part boundaries decide whether deformed meshes develop jagged edges, cracks, or stretched artifacts. We re-ran [`scripts/benchmark_hybrid_layering.py`](scripts/benchmark_hybrid_layering.py) on current `main` with the **C++ kernel actually loaded (`cpp_core_available: true`)**, **Potrace / VTracer research backends excluded and 0 imports in `sys.modules`**. Total runtime was 2.42 s; all 15 production combinations returned `ok`.

```bash
# Requires the C++ kernel built first (see 7.2); research backends are off by default
PYTHONPATH=. python scripts/benchmark_hybrid_layering.py --output ./out/hybrid_bench
```

<p align="center">
  <img src="docs/assets/readme/boundary_hybrid_benchmark.png" alt="Hybrid boundary benchmark with ground-truth contours overlaid (labels in Chinese)" width="100%">
</p>

**Four synthetic cases with clean ground truth (GT). Chamfer / Hausdorff distances are in pixels, lower is better:**

| Synthetic case (fixed seed) | Metric | `pixel` baseline (default) | `opencv` approximation | **`clipper` C++ Clipper2 fusion** |
|---|---|---|---|---|
| Two interior holes + 44 thin burrs + 18 tiny islands (s2027) | Chamfer / Hausdorff | 2.804 / 58.60 | 1.097 / 7.07 | **0.910 / 7.00** |
| Four 2–3 px curved tapered strands/limbs (s2028) | Chamfer / Hausdorff | 2.222 / 70.01 | **0.656** / 7.00 | 0.676 / **7.00** |
| Three overlapping parts: back hair / torso / front arm (s2029) | Chamfer / Hausdorff | 3.454 / 89.35 | 1.012 / 10.37 | **1.003 / 10.27** |
| Seven-point deep concave star + 48 sawtooth teeth (s2030) | Chamfer / Hausdorff | 2.441 / 50.61 | 0.982 / 7.00 | **0.930 / 7.00** |
| **Mean across 4 cases** | **Mean Chamfer** | **2.730** | **0.937** | **0.880 (67.7% lower than `pixel`)** |

- **Quality invariants**: across all 15 runs, non-completed source pixels had **0 RGB mismatches**, solid interior RGB MAE was **0.0**, and final inter-layer overlap after arbitration was **0 pixels**. Outlier burrs (Hausdorff 50–89 px) were brought down to 7.0–10.3 px.
- **Honest trade-offs (where fusion costs you)**:
  - **2–3 px ultra-thin strand recall** is *not* highest in `clipper`: `pixel 0.86017` / `opencv 0.86473` / `clipper 0.85311` (IoU(GT) is also slightly higher for OpenCV: 0.9293 vs. 0.9240). Smoothing and morphological closing clean the contour while slightly narrowing the finest strands.
  - **Extra compute time**: per-part boundary time was `pixel 2.54–6.12 ms`, `opencv 1.85–4.55 ms`, `clipper 34.08–61.65 ms`. Use `opencv` when speed matters most; omitting `--boundary-refine` preserves legacy `pixel` behavior exactly.
- **Real illustration comparison (no human GT, so we do not invent GT accuracy)**: on the repo's real-illustration 8-part benchmark, IoU with the input segmentation mask is `pixel 0.9867 / opencv 0.9703 / clipper 0.9687`. However, `clipper` trims more burr-induced perimeter redundancy (output/input perimeter ratio `0.9798`, a net shrink of ~2.02%, vs. `0.9857` / ~1.43% for `pixel`), achieves lower source alpha MAE (`2.52` vs. `2.59`), and also has 0 px source RGB mismatch.
- **Why Potrace, VTracer, and CGAL are not in production**:
  - **Potrace**: the Python port `potracer` declares **GPL-2.0-or-later** in its package metadata (strong copyleft), conflicting with our license/dual-licensing boundary, and its pure-Python implementation is not faster. It is **only runnable in isolated research mode via `--include-research-backends`** — zero references in production code, `requirements*.txt`, or installers.
  - **VTracer**: licensed `MIT OR Apache-2.0`, but it traces whole images without a part-level occlusion topology contract; with default `filter_speckle` in historical runs, thin-strand recall dropped to ~0.571. Kept for research comparison only.
  - **CGAL**: heavy template/build chain and complex license matrix. Clipper2 (**BSL-1.0**) plus our C++17 kernel covers our polygon needs without adding CGAL.
- **External image-model comparisons (e.g., Google banana3)**: we do **not** claim to match or beat banana3 (evidence **D** / unverified) because we have not obtained publicly reproducible, same-input controlled outputs. See [`docs/audit/HYBRID_LAYERING_EXPERIMENT.md`](docs/audit/HYBRID_LAYERING_EXPERIMENT.md) for the protocol and research-isolation record.

### 3.5 Performance and Test Baselines (Measured Locally)

**Environment**: Linux x86_64 container (2 vCPUs, ~3.9 GB RAM, no GPU, no swap), Python 3.12.16, NumPy 2.5.3, OpenCV 4.13.0, C++17 Release (C-ABI v2).

| Item | Input / scale | Measured result | Notes |
|---|---|---|---|
| Layering + C++ fusion refinement + PSD | 512×768 SVG, 53 layers | **13.80 s** (refinement itself 0.75 s) | `studio_segment_52.py --boundary-refine clipper --export-psd`, exit 0 |
| End-to-end layer→mesh→rig→physics→motion→export | 512×768 PNG | **10.01 s** | `studio_build_deploy.py build`, exit 0 |
| Native 2.5D software rasterization | 53 layers / 4,472 vertices / 512×512 output | **Peak 6.21 ms/frame** | Peak over 42 pose frames in `--audit-25d` on CPU only |
| Native motion sequence rendering | 228–240 frames written as 512×768 RGBA PNGs | **~3.63–3.73 s/clip** (includes per-frame PNG encoding and JSON report) | `--render-motion`, exit 0 |
| **Interior mesh relaxation (C++ vs. Python fallback)** | 5,320 vertices / 10,610 triangles / 60 iterations | C++ **40.2 ms** vs. Python **78.3 ms** (~**1.95×**, identical sampled coordinates) | `MeshGenerator._relax_interior` run in separate subprocesses with `PYGMALION_CPP_CORE=1` vs. `0` |
| Bulk Delaunay triangulation | 20,000 random points | C++ `pg_delaunay_triangulate` **0.702 s** vs. SciPy Qhull **0.056 s** | **Reported honestly: SciPy Qhull is faster for pure batch triangulation.** Our C++ entry point exists for zero SciPy hard dependency, deterministic CCW output, and a unified ctypes ABI — we do not claim a speedup here. |
| C++17 kernel self-test | `core/cpp_core/build/test_cpp_core` | **ALL C++17 CORE TESTS PASSED (ABI v2, Release CHECK active)**, exit 0 | Covers boolean, relaxation, audit, MLS, FFD, and vector ABI exports |
| Python non-GPU tests (exact CI list) | CI's 15 test targets (`live2d_builder/` etc.) | **367 passed, 3 skipped, 12 subtests passed (18.12 s), exit 0** | Skips are explicit environment prerequisites: Kokoro model not downloaded (2 tests), Windows DPAPI on Linux (1 test) |
| Full Go test suite (CI-equivalent env) | `cd api && LIVE2D_TEST_PYTHON=... go test ./...` | **All packages `ok` (`services` 5.17 s), exit 0** | Verified after adding missing `requests cryptography` to `ci.yml` (see §6.3 / audit log) |
| Pure-native compliance red-line gate | `python3 scripts/check_native_redlines.py` | **Exit 0**: 57 Rust + 60 Go files scanned, 0 local web/WebView/non-loopback violations, 5/5 consent gates intact | Blocking CI gate |

<details>
<summary>Expand for reproducible commands (tests and C++ kernel)</summary>

```bash
# 1. Build and self-test the C++17 kernel
cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release
cmake --build core/cpp_core/build --parallel 2
./core/cpp_core/build/test_cpp_core

# 2. Exact non-GPU Python test list from CI (dependencies in §7.2)
python -B -m pytest -q \
  live2d_builder/ \
  core/psd/test_edited_psd.py \
  core/custom_model/test_custom_model_contract.py \
  core/segment_engine/test_segment_custom.py \
  core/segment_engine/test_api_segment_gate.py \
  core/cpp_core/test_cpp_core.py \
  llm_bridge/tts/test_voice_clone_and_tts.py \
  tests/unit/test_system_voice_delivery.py \
  tests/unit/test_studio_moss.py \
  tests/unit/test_moss_custom_key.py \
  tests/unit/test_hybrid_vector.py \
  tests/unit/test_signing_contract.py \
  scripts/test_native_delivery.py \
  scripts/test_release_policy.py \
  scripts/test_build_desktop_bundle_prune.py

# 3. Go tests (point LIVE2D_TEST_PYTHON to a Python with Pillow, numpy, requests, cryptography)
cd api && GOTOOLCHAIN=auto LIVE2D_TEST_PYTHON="$(command -v python3)" go test ./...

# 4. Pure-native red lines and consent defaults gate
python3 scripts/check_native_redlines.py
```

</details>

### 3.6 Experimental `.moc3` and Third-Party Host Boundaries

This is the most commonly misunderstood part of the project, so here is the exact contract:

1. **`.moc3` compilation is an in-house experimental compiler, not an official exporter.** Code lives in `live2d_builder/exporter/moc3_*.py` (container and segment layout V3_03 / moc3 v5). It is **hidden in the UI by default** (`ConsentState.allow_experimental_moc3 = false`); the UI text explicitly says it is unofficial and local-debugging only. **It never produces `.cmo3`** — `.cmo3` project files must be created and saved by Live2D Cubism Editor.
2. **Measured Cubism Core results on `Atelier.moc3` in this session (A and B kept separate)**:
   - **Consistency check passed (A)**: with the pinned `live2d-py==0.8.1` (bundling CubismNativeSDK `5-r.5`), calling `verify_moc3_consistency("Atelier.moc3")` returned **`ok: True`, exit code `0`** on the `366,720`-byte file.
   - **GL rendering checks blocked by this headless container (environment-blocked, neither marked passed nor misreported as model corruption)**: `verify_moc3_load`, `verify_motion_playback`, and `verify_physics_playback` create an OpenGL context through `pygame`. This Linux container has no X11 server and no EGL library; under `default`, `offscreen`, and `dummy` `SDL_VIDEODRIVER` settings they returned `windows not available` / `Could not load EGL library` / `OpenGL support is either not configured...`. Those three items remain **pending verification** on a desktop Windows machine or a properly configured EGL/Xvfb host.
3. **Why `live2d-py==0.8.1` is pinned**: `requirements.desktop.txt` pins `0.8.1` per ADR-007 because **`live2d-py` 1.0.0+ removed `live2d.v3`**. Running an unversioned `pip install live2d-py` (installing 1.1.x) breaks `import live2d.v3`, which the wrapper catches and reports as a misleading "live2d-py not installed" message.
4. **Deployment readiness gates are fail-closed**: `cubism_runtime_ready=true` is only written when `lint_document`, official Core consistency (`verify_moc3_consistency`), and real motion playback verification (`verify_motion_playback`) all pass. Because this environment lacked the full official Core GL setup, the report honestly recorded `cubism_runtime_ready: false` and a specific `cubism_blocker` — while the native 2.5D path `native_25d_ready: true` was unaffected.
5. **CI does not install official Cubism Core by default**: green CI means structure lint, native 2.5D, contracts, geometry, and security gates passed. **It does not mean every generated model has passed pixel-level acceptance inside Cubism Editor or VTube Studio.** `docs/LIMITATIONS.md` mentions a standalone `moc3-acceptance` workflow that no longer exists under `.github/workflows/` — trust the workflow files currently in the repo.

<details>
<summary>View early third-party host loading screenshots (historical record only, not current quality sign-off)</summary>

The two screenshots below show an **older grey-haired pink-dress chibi character** (not Nona and not Atelier Courier) loaded by `Live2D Cubism Viewer (for OW) 5.3.02` and `VTube Studio` in an early build. They prove that early experimental `.moc3` files were recognized by third-party Cubism hosts, but **visible texture seams and eye-socket/whitish artifacts are present**. They are kept as historical compatibility and defect-evolution evidence, **not a quality promise for the current version**.

<table>
  <tr>
    <td align="center" width="50%"><img src="docs/assets/screenshots/cubism-5.3.png" alt="Historical Cubism 5.3 loading screenshot with visible artifacts"><br><sub>Historical: Cubism Viewer 5.3.02 loading an early experimental .moc3 (seams and gaps visible)</sub></td>
    <td align="center" width="50%"><img src="docs/assets/screenshots/vtube-studio.png" alt="Historical VTube Studio loading screenshot with visible artifacts"><br><sub>Historical: VTube Studio loading an early experimental .moc3 (not current model quality)</sub></td>
  </tr>
</table>

</details>

## 4. Core Algorithms and Mathematics

### 4.0 Core Innovations in One Minute

If we had to distill the technical contribution into five points, they would be these:

1. **A two-layer contract: pixels own texture fidelity, vectors own geometric topology.** Every layer's RGB is cut from the source soft alpha (0 RGB mismatches on non-completed source pixels). C++ Clipper2 only decides **contour ownership, boolean relations, and mesh boundaries** — flat vector colors never overwrite your original art.
2. **Motion-aware asymmetric Amodal completion.** The goal of occlusion fill is not "what looks like the full picture at rest," it is "no holes appear when the part moves." So expansion is applied along motion directions with connectivity guards, and eyelids plus mouth cavities are explicitly synthesized with `rest_opacity = 0` (invisible at rest).
3. **Anatomical priors inside an 8-stage mesh pipeline.** Instead of uniform point scattering, face ellipses, limb joint fans, strand centerlines, neck collar hinges, and curvature corners seed the vertices, followed by half-weight Laplacian relaxation and aspect-ratio red-green bisection without T-junctions.
4. **Ownership arbitration for multi-source parameter conflicts (not naive sum or `max`).** Timeline keyframes, webcam face tracking, TTS lip sync, physics, and manual sliders all write to the same parameters. Explicit channel-ownership interpolation prevents the classic bug where a smile preset keeps the mouth open during silent gaps in speech.
5. **Decoupling model production from runtimes.** The geometry and binding contracts produced by Python/C++ can be exported as a layered PSD for Cubism Editor **or** driven directly by our Rust 2.5D + XPBD engine. When the C++ library is missing or its ABI mismatches, Python/OpenCV fallbacks take over instead of crashing.

```mermaid
flowchart LR
    A["Input: Prompt / PNG / JPG / SVG"] --> B["Image router & layerability score<br/>ImageGenRouter + portrait_spec"]
    B --> C["Foreground gating & semantic split<br/>ISNet ONNX / SelfSplit 52-slot / SVG"]
    C --> D["Amodal fill & edge governance<br/>Amodal + eyelid/cavity synth + Clipper2"]
    D --> E["Adaptive triangle meshing<br/>Curvature + anatomical seeds + Laplacian + AR"]
    E --> F["Skinning & deformer tree<br/>4 anatomical weight rules + Warp/Rotation"]
    F --> G["Motion / Expression / Physics / Lip sync<br/>28 exp3 · 9 motion3 · physics3 · lip_sync"]
    G --> H{"Readiness & deployment gates"}
    H -->|"Official refinement path"| I["Layered PSD + layers.json<br/>Into Cubism Editor"]
    H -->|"No external runtime"| J["Native Rust 2.5D + XPBD<br/>Live preview & floating pet"]
    H -->|"Experimental, off by default"| K["In-house .moc3 container<br/>Needs separate Core checks"]
```

### 4.1 Layer Representation, Occlusion Completion, and Edge Decontamination

**1) Layer data contract**
Each semantic part $i$ is represented by an RGBA texture and a 2D mask:

$$L\_i(x,y) = \bigl(C\_i(x,y),\thinspace M\_i(x,y)\bigr), \qquad C\_i(x,y) = I\_{\text{src}}(x,y)\ \text{(non-completed visible pixels come straight from source)}$$

After occlusion-ownership arbitration, visible masks satisfy **mutually exclusive coverage** $\sum\_i M\_i^{\text{vis}}(x,y) \le 1$. Completed backing layers sit *behind* foreground layers in z-order, so when a part moves, what gets revealed underneath is completed pixels of the same character, not transparent holes.

**2) Semi-transparent edge decontamination (un-premultiplying white fringes)**
Illustration exports and cutouts often blend foreground edges with a white background in feathered pixels ($8 < \alpha < 245$). Composited directly, a character shows a white halo once it moves. We recover the foreground color from alpha (`a = α / 255`):

$$\hat{C}\_{fg}(x,y) = \operatorname{clip}\negthinspace\left(\frac{C\_{\text{obs}}(x,y) - (1-a)\thinspace C\_{\text{bg}}(x,y)}{\max(a,\thinspace0.22)},\ 0,\ 255\right)$$

The denominator floor `0.22` prevents noise amplification on near-transparent pixels. Layer RGB is cut from source **soft alpha**, while discrete geometric booleans operate only on binary masks $M\_i$.

**3) Chromatic separation of iris vs. eyelashes**
Dark irises and black eyelashes often merge under a brightness threshold. `_chromatic_iris` prefers **chromaticity (hue/saturation contrast)** to separate blue/green/brown irises from low-saturation dark lashes, falling back to a grayscale Otsu-style threshold $(P\_{20}+P\_{80})/2$ when saturation is insufficient — so eyelashes do not travel with the iris when the eyes move.

**4) Motion-aware Amodal completion and three guards**
Occluded regions (forehead behind bangs, clothing behind forearms, inner mouth cavity) are filled by backend: the default tier uses classical texture/diffusion fill plus explicit geometric synthesis (joint round caps, eyelid curvature interpolation, dark mouth cavity `_synthesize_mouth_cavity` with resting opacity `0.0`); optional weights enable LaMa or SD1.5 Inpainting. Every completed pixel must pass three guards before entering the package:

1. **Expansion-ratio guard**: added completion area cannot exceed `AMODAL_MAX_EXPANSION`, preventing small fragments from ballooning into large blobs.
2. **Spill trimming (`_trim_visible_spill`)**: completed pixels that spill into a foreground part's visible area are clipped back by neighborhood foreground ownership.
3. **Connectivity guard**: completed pixels must remain **connected to the part's original visible region**. Detached floating patches (e.g., a hand floating in mid-air) are rejected.

### 4.2 Pixel + Vector Fusion: Clipper2 Topology Governance and the C++17 Kernel

Burrs on pixel masks are high-frequency boundary noise. Plain `cv2.approxPolyDP` flattens concave corners and erases holes; pure morphological dilation/erosion blurs narrow gaps. `--boundary-refine clipper` instead does:

1. **Mask to polygon rings**: extract outer contours and inner hole rings (`evenodd` fill rule) and integerize on a ClipperD grid (precision levels 0–8) to eliminate floating-point self-intersections and degenerate contacts.
2. **C-ABI v2 vector geometry pipeline** (`core/cpp_core/include/pygmalion_core.h`):
   - `pg_polygon_simplify`: deduplication + `TrimCollinear` + closed Douglas-Peucker (RDP) simplification;
   - `pg_polygons_boolean` / `pg_polygons_offset`: boolean difference to resolve overlapping ownership, safe outward offsets to close narrow slits (Round / Miter / Square / Bevel joins);
   - `pg_polygon_topology`: exact area, intersection area, and relation codes (disjoint / contains / contained / partial overlap / adjacent / self-intersecting) driving occlusion arbitration;
   - `pg_fit_bezier`: **Schneider's algorithm** (tangent-constrained least squares + Newton-Raphson reparameterization, validated by true point-to-curve distance), keeping closed contours **C1-continuous**;
   - `pg_filter_mesh_triangles`: filters out triangles inside **interior holes** under `EvenOdd` (`mode=0`: keep if centroid is inside; `mode=1`: stricter, centroid plus all three vertices inside), so mesh triangulation does not seal shut holes in hair loops or cuffs.

**All 16 exported functions of C-ABI v2** (`core/cpp_core/` — `pygmalion_core.dll` built with MSVC `/MT` static CRT on Windows, `libpygmalion_core.so` on Linux):

| Group | Exported symbol | Algorithm and responsibility |
|---|---|---|
| Mesh & deformation (9) | `pg_abi_version` | Returns ABI major version (currently 2); mismatch refuses loading and falls back to Python |
| | `pg_relax_interior` | Half-weight Laplacian interior relaxation pinning `fixed_mask` and staying inside `inside_mask` |
| | `pg_audit_mesh_batch` | Batch signed-area and aspect-ratio fold audit across keyforms; outputs `PgAuditSummary` and failing triangle list |
| | `pg_resample_contour_adaptive` | Curvature-adaptive contour resampling (dense at corners, sparse on straight runs) |
| | `pg_poisson_disk_sample` | Deterministic Bridson Poisson-disk minimum-distance sampling |
| | `pg_delaunay_triangulate` | Incremental Bowyer-Watson Delaunay producing counter-clockwise (CCW) triangle indices |
| | `pg_mls_rigid_deform` | Schaefer et al. (SIGGRAPH 2006) **Rigid Moving Least Squares (MLS)** deformation with `alpha` falloff |
| | `pg_eval_ffd_grid` | Bilinear evaluation of Free-Form Deformation (FFD) warp control lattices |
| | `pg_fuse_params` | Multi-channel parameter fusion with `is_mouth_mask` mouth ownership |
| Vector geometry (7, new in ABI v2) | `pg_polygon_simplify` | Dedup + collinear cleanup + closed RDP simplification |
| | `pg_polygons_boolean` | Intersection / union / difference / XOR booleans, 4 fill rules, count-only query mode |
| | `pg_polygons_offset` | Positive/negative offsets (Round / Miter / Square / Bevel) |
| | `pg_polygon_topology` | Area, intersection area, overlap ratio, and 6 topology relation codes |
| | `pg_fit_bezier` | Schneider tangent least squares + Newton-Raphson Bézier fitting |
| | `pg_points_in_rings` | Point-in-rings membership for batches of points and rings |
| | `pg_filter_mesh_triangles` | Hole-aware mesh triangle filtering |

Engineering notes: Clipper2 **1.5.4** (**BSL-1.0**) is vendored in `core/cpp_core/third_party/clipper2/` with its full `LICENSE.txt` and attribution preserved in `NOTICE`. All C++ exceptions are caught inside `extern "C"` boundaries (error codes `-1/-2/-3/-4/-99` for argument/null/memory/std::exception/unknown) so no exception ever crosses FFI. If the shared library is missing, `pg_abi_version()` mismatches, or `PYGMALION_CPP_CORE=0` is set, `core/cpp_core/bridge.py` returns `None` and callers fall back seamlessly to Python/NumPy/OpenCV.

### 4.3 Eight-Stage Adaptive Meshing and Half-Weight Relaxation

Offline model meshing lives in `generate_combined_mesh` (`live2d_builder/mesh/generator.py`). Let the base spacing parameter be $s$. The eight stages are:

1. **Active mask extraction**: soft alpha $\alpha > 8$ defines the part's geometric coverage region.
2. **Curvature-aware contour placement**: for adjacent contour edge angle $\theta$, when $\cos\theta < 0.74$ (sharp corners, $\theta \gtrsim 42^\circ$), step size tightens to $\max(4.0,\ 0.58\thinspace s)$ so ear tips, hair tips, and collar folds are not chord-cut.
3. **Anatomical feature seed injection** (what separates this from generic triangulation):
   - **Face**: a **6-point ring** of anchors on the face ellipse (density factor `0.56`);
   - **Limb joints**: a **9-point fan ring** around shoulder/elbow/hip/knee pivots so triangles fan naturally around the rotation center;
   - **Hair strands / skirt / palms**: centerline **ridge** seeds; when part width $\ge 2.2s$, bilateral rail points at 22% / 78% of width prevent mid-strip collapse under stretch;
   - **Neck / collar hinge band**: a three-point hinge band at 20% / 50% / 80% of height;
   - **Texture features**: OpenCV `goodFeaturesToTrack` (`qualityLevel=0.035`) adds high-contrast corners so printed motifs move with the mesh.
4. **Hexagonal staggered lattice fill**: interior points on a hexagonal lattice with row spacing $\frac{\sqrt{3}}{2}s$, rejecting points closer than $0.25s$ to the outer contour or closer than $0.76s$ to existing feature seeds.
5. **Triangulation and legality filtering**: Delaunay triangulation, removal of bridge triangles spanning disconnected components and false bridge faces with concavity fill ratio below `0.30`, plus `pg_filter_mesh_triangles` to protect interior holes.
6. **Special patches and half-weight Laplacian relaxation**:
   - Small parts with area $\le 400\text{ px}$ use a **5×3 curved patch** (15 vertices / 16 triangles) for smooth curvature at minimal vertex cost.
   - All other meshes run up to 100 iterations of **half-weight Laplacian relaxation** (`pg_relax_interior`). At iteration $k$, interior vertex $i$ updates by:

$$p\_i^{(k+1)} = p\_i^{(k)} + w \left( \frac{1}{\lvert \mathcal{N}(i) \rvert} \sum\_{j \in \mathcal{N}(i)} p\_j^{(k)} - p\_i^{(k)} \right), \quad w = 0.5$$

A batch update is accepted only if every moved vertex (1) stays inside `inside_mask` (allowing `FILTER_PAD_PX` slight padding) and (2) preserves the **signed orientation** of all incident triangles with absolute area $> \varepsilon$ (no inversions or collapses). Boundary vertices stay pinned.

7. **Four coverage-completeness passes (`complete_coverage`)**:
   - Needle-degenerate triangles with normalized minimum height $h = 2A / L\_{\max} < 0.5\text{ px}$ are removed and replaced with micro-patches;
   - Triangles exceeding the **aspect ratio** limit with sufficiently long edges undergo **Red-Green Refinement** — conformal bisection that introduces no hanging nodes (T-junctions). Aspect ratio is defined as:

$$\mathrm{AR} = \frac{L\_{\max}^2}{4\sqrt{3}\thinspace A}$$

where $L\_{\max}$ is the longest edge and $A$ is triangle area ($\mathrm{AR}=1$ for an equilateral triangle). The trigger here is $\mathrm{AR} > 12.5$ and $L\_{\max} > 6\text{ px}$ (our measured max was `12.16`).
8. **Anatomical weights and `topology_report`**: skinning weights are computed and a per-mesh quality report is emitted (vertex/triangle counts, uncovered pixels, non-manifold edges, max AR, UV overflow).

> **The other real-time path**: `build_adaptive_mesh` in the Rust workbench (`native/studio/src/live_preview.rs`) is optimized for millisecond rebuilds: filter active cells ($\alpha > 3$) → find boundary edges with `edge_count == 1` → snap outward to the contour (`1.5 px` outer margin guarded by an area retention floor of `55%`) → 2 relaxation passes with weight `0.35`. That is why live preview has 4,472 vertices while offline build has 5,259: **they are two different optimizers for two different budgets, not the same algorithm pretending to be identical.**

### 4.4 Anatomical Skinning, Deformer Trees, and 2.5D Head Projection

**1) Four anatomical weight rules (cubic Hermite basis)**
Normalized axial coordinate $t \in [0,1]$ relative to the bone pivot is first mapped through $s(t) = 3t^2 - 2t^3$ (zero slope at both ends, avoiding kinks at joints). Rule-specific primary weights $w\_0$ are then smoothed by **4 passes of graph-adjacency diffusion**:

| Rule | Applies to | Primary weight curve / formula | Why |
|---|---|---|---|
| `owned_rigid` | Rigid small parts (pupils, hair ornaments) | Primary bone weight fixed at `1` | Keeps rigid small parts from being stretched by neighboring meshes |
| `proximal_ring` | Proximal shoulder / elbow rings | $w\_0 = 0.52 + 0.48\thinspace s(t)$ (active within ~31% transition band from joint) | Gives the joint root enough weight to rotate skin immediately — no detached spinning |
| `neck_hinge` | Neck / head hinge | $w\_0 = 0.20 + 0.80\thinspace s(t)$ | Upper neck follows the head, lower neck stays anchored to the torso |
| `root_tip` | Hair tips, skirt hems, terminal parts | $w\_0 = 0.12 + 0.88\thinspace s(t)$ | Stable root, responsive tip — matching chain amplitude increasing along length |

**2) Parent-first Warp + Rotation deformer tree**
Deformers evaluate **parent-first**: parent rotation and translation update the child local frame first, then the child's own Warp grid deforms vertices, matching Live2D binding semantics. Typical hierarchy (nodes appear/disappear dynamically with parts — **25 deformers** in our build):

```mermaid
flowchart TD
    R["RootTravel"] --> BZ["BodyRotationZ"] --> BS["BodySway"]
    BS --> NB["NeckBand"]
    NB --> HZ["HeadRotationZ / HeadRig"]
    HZ --> HF["Front / Mid / Back hair Swing"]
    HZ --> EB["EyeBlink L / R"]
    HZ --> BR["Brow L / R"]
    HZ --> MT["Mouth Open & Form"]
    BS --> SL["Shoulder / UpperArm L,R"]
    SL --> EL["Local ElbowBend warp driving ParamArmLB/RB"]
    BS --> SK["Skirt / hem sway"]
    BS --> LG["Leg L / R"]
```

> Forearm engineering note: legacy hard-split `ForearmRotation` experiment code still exists in the repository, but **it did not pass elbow seam scanning and is not the delivery path**. Production exports drive `ParamArmLB` / `ParamArmRB` via local `ElbowBend_L/R` warps. That is why we do not claim "large-angle raised arms are solved."

**3) In-house 2.5D head projection (`_head_transform`)**
To give head turns depth parallax instead of flat sticker sliding, the head transform projects 2D offsets $(dx, dy)$ with depth parallax $z$ and perspective scale $p$ (where $\theta\_x$ is rotation about the horizontal axis, $\theta\_y$ the pitch angle, $\theta\_z$ the in-plane rotation angle, $D$ the focal scale, $S\_x, S\_y$ the perspective shift scales, and $w$ the vertex's head-binding skinning weight):

$$z = -(dx \sin\theta\_x - dy \sin\theta\_y), \qquad p = 1 + \frac{z}{D}$$

$$t\_x = c\_x + dx\thinspace(0.55 + 0.45\cos\theta\_x)\thinspace p + S\_x\sin\theta\_x$$

$$t\_y = c\_y + dy\thinspace(0.65 + 0.35\cos\theta\_y)\thinspace p - S\_y\sin\theta\_y$$

$$q = (t\_x,\ t\_y), \qquad v' = v + w\bigl(R\_z(\theta\_z)(q - c) + c - v\bigr)$$

Here $c = (c\_x, c\_y)$ is the head pivot, $p$ is the perspective scale factor above, $R\_z(\theta\_z)$ is the 2D rotation matrix, and $v'$ is the final vertex position blended by skinning weight $w$. On head turns, the **far-side eye also undergoes perspective narrowing** to mimic orbital foreshortening (unit tests in `tests/unit/test_head_projection.py`).

### 4.5 Multi-Channel Parameter Fusion, Mouth Ownership, and Lip-Sync Math

**1) Mouth ownership: interpolation instead of `max`**
During a live session, timeline keyframes, webcam face tracking, TTS speech, and physics all write mouth parameters at once. Plain summation or `max` causes two classic failures: out-of-range values, and "when speech has a silent pause, face-tracking or a smile preset holds the mouth open so it cannot close."

Our solution, shared by C++ `pg_fuse_params` and Rust `param_mixer.rs`, is **speech-active ownership interpolation**: given current openness $\text{open}\_{\text{cur}}$, target TTS jaw $\text{jaw}\_{\text{tts}}$, and speech-active weight $w \in [0,1]$:

$$\text{open}\_{\text{next}} = \text{open}\_{\text{cur}} + (\text{jaw}\_{\text{tts}} - \text{open}\_{\text{cur}})\cdot w$$

When TTS is active ($w \to 1$) and audio goes silent ($\text{jaw}\_{\text{tts}} \to 0$), the mouth is **pulled toward 0 and actually closes**. When not speaking ($w \to 0$), control returns to face tracking and expressions. The 5 vowel weights also interpolate by `slot += (target - slot) * w`, while `mouth_form` follows `param_mixer.rs`'s soft-vowel coloring formula (let $m\_{\text{form}}$ denote the `mouth_form` output and $c\_{\text{vowel}}$ the vowel target computed from formant band soft weights `i, e, u, o`):

$$c\_{\text{vowel}} = \operatorname{clamp}(0.72\thinspace i + 0.5\thinspace e - 0.7\thinspace u - 0.54\thinspace o, \ -1, \ 1)$$

$$m\_{\text{form}} \leftarrow m\_{\text{form}}\cdot(1 - 0.34\cdot w \cdot \text{jaw}) + c\_{\text{vowel}}\cdot w$$

The source comment states this explicitly: *"soft cues, not phoneme labels."* Continuous speech is never hard-quantized into five discrete visemes, and `mouth_form` naturally relaxes during silent pauses through the $w\cdot\text{jaw}$ damping term.

**2) From audio waveform to lip-sync timeline (`extract_lip_sync_timeline` in `lip_sync.py`)**
To run locally without a heavy end-to-end phoneme neural network, lip extraction takes four steps:

1. **Absolute sample-index windowing (zero accumulated drift)**: frame $k$ boundaries are $e\_k = \left\lfloor \frac{k \cdot f\_s}{\text{fps}} \right\rfloor$ sliced directly on the PCM array, avoiding millisecond-per-second drift from summing float seconds.
2. **AC RMS energy**: for window samples $x$, subtract DC offset via

$$r = \sqrt{\max\bigl(\mathbb{E}[x^2] - (\mathbb{E}[x])^2,\ 0\bigr)}$$

The reference level uses the robust **92nd percentile** (resisting click outliers) with a floor: $r\_{\text{ref}} = \max(0.004,\ P\_{92}(r))$, and noise floor $n\_0 = \max(0.001,\ 0.06 \cdot r\_{\text{ref}})$.
3. **Nonlinear mouth-open mapping** (exponent `0.72` boosts quiet-consonant sensitivity, clamped to 1):

$$u\_k = \min\negthinspace\left(1,\ \left(\max\negthinspace\left(0,\ \frac{r\_k - n\_0}{r\_{\text{ref}} - n\_0}\right)\right)^{0.72}\right)$$

4. **Asymmetric first-order envelope smoothing** (jaw opens faster than it closes: attack `14 ms`, release `32 ms`):

$$\alpha\_{\text{atk}} = 1 - e^{-\frac{1}{0.014\cdot\text{fps}}}, \qquad \alpha\_{\text{rel}} = 1 - e^{-\frac{1}{0.032\cdot\text{fps}}}$$

Using $\alpha\_{\text{atk}}$ when $u\_k > y\_{k-1}$ and $\alpha\_{\text{rel}}$ otherwise, $y\_k = y\_{k-1} + \alpha (u\_k - y\_{k-1})$.

Meanwhile, short-time Fourier magnitude spectra are aggregated over **5 non-overlapping F1/F2 formant bands** into soft vowel weights mapped to `ParamMouthForm` / vowel parameters:

| Band (Hz) | 180–430 | 430–650 | 650–1050 | 1050–1750 | 1750–3200 |
|---|---|---|---|---|---|
| Vowel tendency | O / U low-frequency cavity resonance | A primary formant transition | E / A mid-frequency resonance | I / E front-cavity high-mid | I alveolar high-frequency cue |

(Band energies are normalized into non-exclusive soft weights rather than hard five-way phoneme labels — so vowel transitions are continuous.)

### 4.6 XPBD Physics and Facial Motion Capture Mapping

**1) XPBD position-level constraints (`native/studio/src/physics_engine.rs`)**
Hair locks, side locks, skirts, and accessories use Extended Position-Based Dynamics (XPBD) mass-spring chains. Unlike explicit springs that blow up at large timesteps, XPBD encodes material stiffness in Lagrange multipliers. With substep $h$, stretch compliance $\alpha\_{\text{stretch}} = 0.0002$ by default, and dimensionless compliance $\tilde{\alpha} = \frac{\alpha\_{\text{stretch}}}{\max(h^2,\ 10^{-8})}$. Each substep runs 2 Gauss-Seidel projections on adjacent nodes $i, i+1$ (inverse masses $w\_i = 1/m\_i$, rest length $L\_{\text{rest}}$):

$$C = \lVert p\_{i+1} - p\_i \rVert - L\_{\text{rest}}, \qquad n = \frac{p\_{i+1} - p\_i}{\lVert p\_{i+1} - p\_i \rVert}$$

$$\Delta\lambda = \frac{-C}{w\_i + w\_{i+1} + \tilde{\alpha}}, \qquad p\_i \leftarrow p\_i - w\_i\thinspace\Delta\lambda\thinspace n, \quad p\_{i+1} \leftarrow p\_{i+1} + w\_{i+1}\thinspace\Delta\lambda\thinspace n$$

Stability hardening (all enabled in source):
- **Velocity damping and step clamp**: per-step displacement/velocity increment is clamped to `2.5`, preventing whip-like hair explosions on sudden head snaps.
- **Progressive deflection envelope**: let $d\_{\max}$ denote the code parameter `max_deflection`; node $i$ (of $n$ nodes) is capped at $d\_{\max}\cdot\max\negthinspace\left(\frac{i}{n-1}, \thinspace 0.25\right)$ — roots barely move, tips swing freely.
- **Elliptical head collider**: chain nodes are pushed out of a head ellipse so hair does not sink into the face when turning.
- **`dt` spike guard**: large frame gaps from tab-switching or stalls are not fed raw into integration (verified by 3,600 frames with `dt=5 s` injections and 0 NaNs).

**2) Facial motion capture pipeline (`native/face_tracker` Rust process)**
- **Landmarks & BlendShapes**: MediaPipe Face Landmarker outputs 468 facial landmarks + 10 iris points (**478 total**). `blendshapes.rs` computes **52 ARKit BlendShape coefficients** from geometric ratios (eye aspect ratio, mouth corner distance / jaw ratio, brow-eye distance, head pose).
- **Live2D parameter mapping**: `blendshapes_to_live2d` maps BlendShape combinations to `ParamAngleX/Y/Z`, `ParamEyeLOpen`/`ParamEyeROpen`, `ParamEyeBallX`/`ParamEyeBallY`, `ParamMouthOpenY`/`ParamMouthForm`, `ParamBrowLY`/`ParamBrowRY`, etc., falling back to a **5-point simplified mapping** when landmark confidence is low.
- **One-Euro filtering**: cutoff frequency adapts to signal speed, $f\_c = f\_{\min} + \beta \lvert \dot{\hat{x}} \rvert$: low cutoff when still (rejects micro-jitter), high cutoff during fast turns (minimizes lag). Smoothing is tunable in the UI. The face-tracker process is supervised by the workbench, and **the camera stays off by default** (`camera_local_consent=false`).

### 4.7 Live2D Layerability Scoring (Bridging Image Generation and Layering)

Off-the-shelf text-to-image models love drawing pretty portraits with tilted faces, hair covering eyes, cropped feet, or complex gradient backgrounds — great to look at, **impossible to layer cleanly**. `core/image_gen/portrait_spec.py` addresses this in two ways:

1. **Prompt anatomical constraints (`build_live2d_moss_prompt`)**: appends Live2D-specific framing instructions to the character prompt — front-facing eye-level view, explicit full/half/bust framing, **arms slightly spread with clear armpit gaps**, separated front/mid/back hair layers not covering facial features, clean neckline/collar/cuff boundaries, solid background, single character, no text/watermarks. `--candidates N` generates multiple candidates to choose from.
2. **Objective layerability scoring (`evaluate_live2d_layerability`)**: computes a weighted 5-term score on generated or imported images:

$$S = w\_{\text{bg}} + w\_{\text{face}} + w\_{\text{head}} + w\_{\text{margin}} + 0.14\cdot\min\negthinspace\left(1,\ \frac{\mathrm{sym}}{0.78}\right)$$

| Term | Max score | Exact source-code branch values |
|---|---|---|
| Background cleanliness $w\_{\text{bg}}$ | 0.28 | Transparent or solid background: `0.28`; else foreground confidence $\ge 0.72$: `0.18`; else complex background: `0.08` |
| Face detectability $w\_{\text{face}}$ | 0.24 | Facial anchor confidence $\ge 0.65$: `0.24`; else `0.10` |
| Headroom $w\_{\text{head}}$ (hard gate) | 0.20 | `top_margin >= 0.025` AND top edge not clipped (`head_ok=True`): `0.20`; else `0.05` |
| Left/right margins $w\_{\text{margin}}$ | 0.14 | Both margins $\ge 0.02$ (safe room for head turns / arm motion): `0.14`; else `0.06` |
| Contour symmetry term | 0.14 | Foreground mirror IoU `sym` left/right of facial centerline `mid_x` (`0.5` when `half <= 16px`); higher symmetry means closer to frontal |

Final pass condition is **`passed = (S >= 0.68 and head_ok)`**. Note that `head_ok` is a **second hard gate**: even if $S \ge 0.68$, a cropped or touching top of the head fails, with concrete suggestions ("head too close to top edge; add headroom"). `scripts/studio_build_deploy.py preflight` exposes this check before running a build.

## 5. Automated Workflow and Data Flow

### 5.1 End-to-End Chain from One Illustration to a Drivable Model

Every box below is a real code stage in this repository. The edge labels are **the actual data contracts passed on disk and between processes**, not slogans:

```mermaid
flowchart TD
    P["Character text description<br/>prompt"] -->|"Optional: call image API"| G["ImageGenRouter<br/>comfyui / sd_webui / moss / seedream / ..."]
    U["Existing image PNG / JPG<br/>or vector SVG"] --> V["Canvas normalization & layerability score<br/>normalize_canvas + layerability"]
    G --> V
    V -->|"Candidate RGBA portraits<br/>(best of N candidates)"| S["Semantic layering entry<br/>ISNet / SelfSplit / SVG slot mapping"]
    S -->|"Per-part binary/soft masks<br/>part_masks + semantic anchors"| L["LayerComposer + Amodal<br/>Fill · eyelid/cavity synth · joint caps"]
    L --> R["Boundary refinement & vector arbitration<br/>boundary_refine: pixel / opencv / clipper"]
    R -->|"layers/*.png + layers.json<br/>Mutually exclusive masks + z_index"| M["MeshGenerator<br/>8-stage mesh + relaxation + AR bisection"]
    M -->|"Atelier.meshes.json<br/>Vertices / triangles / UVs / initial weights"| B["RigBuilder + deformer tree<br/>Pivots + skinning weights + Warp/Rotation"]
    B -->|"Bone bindings + keyform parameter axes"| X["Expression / Motion / Physics builders<br/>28 exp3 · 9 motion3 · physics3"]
    B --> Q["Readiness verification gates<br/>lint + coverage/peel test + dynamic fold audit<br/>Optional official Cubism Core verify_*"]
    X --> Q
    R --> PSD["Export RLE .psd + layers.json<br/>Refine in Cubism Editor"]
    Q -->|"native_25d_ready = true"| N["Native Rust 2.5D real-time driving<br/>Workbench preview / floating pet"]
    Q -->|"All official Core checks pass<br/>cubism_runtime_ready = true"| C["Mark model folder runtime-ready<br/>Otherwise write cubism_blocker"]
    Q -->|"Experimental toggle on + manual trigger"| MC["Experimental .moc3 + model3.json<br/>Never labeled official export"]
```

### 5.2 How Stages Cooperate: Data Contracts, State, and Failure Handling

**1) How data moves between processes and modules**
- **Rust workbench (only UI process) ↔ Go loopback bridge service (`api/`)**: Go compiles to a headless `live2d-api.exe` (`-tags nomsgpack -H windowsgui`), spawned and supervised by the Rust host. Rust calls REST endpoints on `http://127.0.0.1:<port>`. With `-desktopManaged`, Go binds strictly to loopback and checks `Origin`, `Sec-Fetch-Site`, and a Bearer token (`api/desktop_managed.go`) so external web pages cannot call your local engine.
- **Go ↔ Python algorithm runtime**: Go's `python_bridge` writes parameters to temporary JSON files (such as `params.json`), invokes the bundled Python 3.12 (`python/` folder in installers) as a child process with timeout cleanup, and parses JSON from stdout. Heavy inference runs directly in Python via ONNX Runtime on `.onnx` weights.
- **Python ↔ C++17 geometry kernel**: Python passes pointers to contiguous NumPy arrays (`float64` coordinates, `int32` indices, `uint8` masks) over `ctypes` to `pygmalion_core` C-ABI functions. Results are written into preallocated buffers — no per-point Python loops.

**2) What the key intermediate files hold**
- **`layers.json` (layering contract)**: canvas size, model ID, and the layer array (`name`, relative `file` path, `visible` default state, `opacity`, `z_index`, `group_path`, `completion_*` method/confidence, and `review_required` flags). Both the Rust native workbench and the Python builders exchange layers through this contract.
- **`character_graph.json` and `studio-graph.json` (character structure graph)**: cross-part structural relations inferred from pixels and segmentation:
  - `landmarks`: `face_center`, `eye_l_center` / `eye_r_center`, `mouth_center`, `neck_pivot`, and their provenance (measured from layers vs. estimated);
  - `overlaps`: overlapping pixel pairs between adjacent RGBA layers under source stacking order (in this run `hair_back` vs. `hair_back_right` overlapped by `8752 px`), informing binding weights and draw order;
  - `parts`: per-layer `bbox`, `z_index`, `category`, `side`, `opacity`;
  - `review`: `missing` slots (e.g., undetected `hand_L`) and `flags` for human review — explicitly passing uncertainty downstream instead of silently guessing bindings.
- **Texture atlas `texture_00.png` and `Atelier.model3.json`**: packs part textures into one atlas with UV mappings (checked by `uv_mask_probe`), declares expression groups, motion groups under `Motions` (`idle`, `talk`, etc.), `physics3.json`, and parameter display metadata `cdi3.json`.

**3) Where "automation" is real — and where we refuse to fake it**
1. **Automatic failover and fallback**: `ImageGenRouter` tries `comfyui > sd_webui > moss > seedream > sensenova > openai` (filtered by availability); on failure it cleans temp files and switches to the next provider (`auto_fallback`). Missing C++ kernel falls back to Python. Ambiguous edge-color splits fall back between chroma and grayscale branches.
2. **Closed-loop geometry and topology self-checks**: right after meshing, the pipeline runs coverage accounting, a peel-displacement test (`peel_test`), and a **cross-pose dynamic fold audit** (`dynamic_mesh_audit`, which automatically repaired 5 initial `NeckBand` flips down to 0 in this run) rather than handing broken meshes to you.
3. **Honest refusal over fake success (fail-closed)**: when official Core GL conditions were not met in this environment, the pipeline did **not** mark the model deployable to Cubism hosts. `build_deploy_report.json` recorded:
   - `native_25d_ready: true` (our native 2.5D path passed);
   - `cubism_runtime_ready: false`;
   - `cubism_blocker: "..."` (the concrete blocking reason from the official Core environment check).

### 5.3 Layering Modes, Completion Backends, and Optional Models

**1) Mode and backend quick reference (verified against `scripts/studio_segment_52.py --help`)**

| Flag | Accepted values | When to choose what |
|---|---|---|
| `--mode` | `auto` (default) / `fast` / `standard` / `professional` / `professional_lined` / `universal` (`legacy` normalizes to `auto`) | `auto` adapts to framing; try `professional_lined` for clean line art or cel shading |
| `--completion` | `auto` (default) / `lama` / `classical` / `sd15` / `sd15_materials` | `lama` / `sd15*` require downloading the corresponding optional weights first; `classical` is local and weight-free |
| `--boundary-refine` | Default `pixel`; options `pixel_only` / `opencv` / `opencv_approx` / `clipper` / `clipper_hybrid` | Choose `clipper` for clean smooth contours and PSD edges (needs C++ kernel; auto-fallback if absent); omit to keep the fastest legacy behavior |
| `--vlm-backend` | `auto` / `local` (default local multi-cue understanding) / `ollama` / `openai_compat` | Point `--vlm-url` / `--vlm-model` at a local Ollama vision model if desired; `--vlm-backend local` needs no external model |

**2) Three different ways model weights are obtained (frequently confused — listed separately)**

| Channel | Which weights | License and safety mechanism | Where they live |
|---|---|---|---|
| **Bundled in the base installer** (SHA-256 locked in `MODEL_HASHES`) | ISNet anime foreground `isnet-anime.onnx`, face detector `face_detection_yunet_2023mar.onnx`, `pose_landmarker.task`, `face_landmarker.task`; plus embedded Python 3.12, Go bridge, Rust workbench & face tracker, C++ kernel, and ONNX Runtime | Ready out of the box; no network download needed for base weights | Inside the installation directory |
| **In-app Settings → Optional Models** | `schp.onnx` (human parsing), `lama.onnx` (inpainting), quantized SAM2 bundle, `anime-head.onnx`, `face_landmark_478.onnx`, SD1.5 Inpainting (`sd15_manifest.json`), anime-body | API `/api/models/optional` **requires `accepted_license` to match** before downloading, verifies SHA-256 after download, and bundles `LICENSE-SAM2.txt` with SAM2 | Managed app model directory |
| **CLI `scripts/download_models.py`** | `--model` choices: `rembg, isnet, face, clip, tts, tts-piper, voice-clone, all`. **Offline neural TTS (Kokoro / Piper) and voice cloning (OpenVoice V2) download here**, not from the Optional Models UI button | Zip Slip path-traversal protection on archives; SHA-256 verification on Kokoro / OpenVoice shards | Under `assets/models/` (e.g., TTS in `assets/models/tts/`, face weights in `assets/models/face/`) |

**3) Offline TTS weights and voices**
- **Kokoro-82M v1.1** (`kokoro-multi-lang-v1_1` FP32 ONNX, Apache-2.0) + `sherpa-onnx` (Apache-2.0) is the default offline neural backend: `python scripts/download_models.py --model tts`.
- **50 built-in voice presets** (7 categories: 46 Chinese voices and 4 English/bilingual voices) are implemented through 46 distinct Kokoro speaker IDs plus optional phase-vocoder pitch/formant adjustments. For a lightweight Chinese reader, Piper (MIT) is available via `python scripts/download_models.py --model tts-piper`.
- Voice cloning weights: `python scripts/download_models.py --model voice-clone` (OpenVoice V2, MIT, local ONNX inference).

## 6. Architecture and Trade-offs

### 6.1 System Layers and Module Call Graph

This project has moved to a **100% pure-native desktop architecture**: **no local web UI, no WebView, no Tauri**. `scripts/check_native_redlines.py` is a blocking CI gate that scans Rust and Go source to keep web shells from sneaking back in.

```mermaid
flowchart TB
    subgraph UI["Desktop host: Rust + eframe / egui 0.33 (native/studio)"]
        W["6 primary tabs workbench<br/>Layers / Mesh / Curves / Settings / Batch"]
        LP["LivePreview 2.5D engine<br/>Adaptive mesh + deformers + software raster"]
        XP["XPBD physics + parameter mixer<br/>physics_engine.rs / param_mixer.rs"]
        PET["Floating pet window (floating_pet.rs)<br/>Transparent topmost / click-through / drag"]
        FT["Face-capture client (face_capture.rs)<br/>Spawns & supervises face_tracker.exe"]
        SEC["Key vault / consent gates / signed updates<br/>compliance.rs / updates.rs"]
    end

    subgraph TRACK["Standalone face-capture subprocess: native/face_tracker (Rust)"]
        MP["MediaPipe landmarks (478 pts)<br/>→ 52 ARKit BlendShapes + One-Euro"]
    end

    subgraph BRIDGE["Local compute bridge: Go (api/)"]
        HTTP["Headless loopback HTTP server<br/>-tags nomsgpack -desktopManaged"]
        PYB["PythonBridge child-process runner<br/>Timeout / params JSON / result parsing"]
        VAULT["Local encrypted key vault bridge<br/>No plaintext keys in settings.json"]
    end

    subgraph CORE["Algorithms and geometry kernel"]
        PY["Python 3.12 runtime<br/>Layering / Amodal / mesh / rig / PSD / lip sync"]
        ORT["ONNX Runtime<br/>ISNet / YuNet / Kokoro / OpenVoice / optional models"]
        CPP["In-house C++17 pygmalion_core<br/>C-ABI v2 (16 exports) + Clipper2 1.5.4"]
        EXP["Moc3 / PSD / Motion / Exp3 / Physics3 exporters"]
    end

    CLOUD["External image-generation providers (optional)<br/>ComfyUI · SD WebUI · MOSS · Seedream · OpenAI-compatible"]

    W --> LP --> XP
    W --> PET
    FT --> TRACK
    W -->|"Loopback HTTP + Bearer token<br/>127.0.0.1 only"| HTTP
    HTTP --> PYB --> PY
    HTTP --> VAULT
    PY --> ORT
    PY --> EXP
    PY -->|"HTTPS (auto-fallback or block)"| CLOUD
    PY -->|"ctypes C-ABI v2"| CPP
    EXP --> LP
```

### 6.2 Technology Stack per Layer and Why It Was Chosen

| Layer | Directory | Stack (actual pinned ranges) | Core responsibility | Value of the key choice |
|---|---|---|---|---|
| Desktop workbench | `native/studio/` | Rust (edition 2024) + **eframe / egui `0.33`** (locked at `0.33.3` in Cargo.lock), `ort 2.0.0-rc.15` | Six primary tabs, 2.5D live rendering, XPBD physics, floating pet, key vault, child-process supervision, signed updates | Direct in-memory access to mesh and texture pixels with no Web/JS serialization; zero browser compatibility surface; self-contained single installer |
| Face-capture subprocess | `native/face_tracker/` | Rust + camera capture + MediaPipe model inference interface | Isolates webcam hardware and landmark math from the main workbench | Isolates driver and FFI crash risk in its own process; streams BlendShapes over local IPC |
| Local bridge & orchestration | `api/` | **Go** (`go.mod` declares `go 1.26.10`), Gin with `-tags nomsgpack` (strips unused msgpack codec) | Headless loopback REST API, task orchestration, Python child-process execution, config/key bridge | Static single binary, clean concurrency and timeouts; `-H windowsgui` prevents a console window popping up on Windows |
| Vision algorithms & rigging | `core/`, `live2d_builder/`, `scripts/`, `llm_bridge/` | **Python 3.12** (CI tests 3.11 / 3.12; `requirements.txt` declares `>=` security floors) + NumPy / SciPy / OpenCV / `psd-tools` / ONNX Runtime | Image provider adapters, semantic layering and completion, 8-stage meshing, deformers & 2.5D projection, motion/exp3/physics exports, PSD and lip sync | Reuses mature CV/ONNX numerical ecosystems; embedded Python ships inside the installer so **end users never install Python themselves** |
| Geometry & deformation kernel | `core/cpp_core/` | **C++17 + CMake + Clipper2 1.5.4** (BSL-1.0), C-ABI v2 shared library | Relaxation, fold audits, Poisson sampling, MLS/FFD, boolean/offset/Bézier fitting, parameter fusion | Integer-grid Clipper2 booleans resist self-intersections; C++ inner loops stay low-latency; C ABI decouples compilers so both Python and Rust can call it |
| Optional official runtime | `drivers/live2d_runtime/` | `live2d-py==0.8.1` + `pygame` (Python < 3.14) / `pygame-ce` (Python ≥ 3.14) | **Verification and preview probes only**: official Core consistency, parameter loading, motion and physics playback checks | Makes "has official Core checked this model?" an independent pluggable probe. Not installed in default CI so proprietary Core binaries never enter default build artifacts |

> **Honest note on the eframe version**: `native/studio/Cargo.toml` currently depends on `eframe = "0.33"` (locked to `0.33.3`). Dependabot PR #85 for eframe 0.38 only merged historical ancestor commit `a0d3637` into `main` — it did **not** upgrade the dependency because 0.33 → 0.38 contains breaking API changes. Migrating to 0.38 requires dedicated adaptation and regression testing (tracked in the roadmap).
>
> **Honest note on the `.github/workflows/tauri-build.yml` filename**: this workflow kept its historical filename, but its `name` is `Native Desktop Build` and its content has long since been replaced by **pure-native Rust + Go + Inno Setup Windows installer builds**. It has nothing to do with Tauri.

### 6.3 Security, Privacy, and Fail-Closed Consent Defaults

Desktop tools touch your webcam, microphone, voice samples, and API keys. "Off by default, explicit consent required" is enforced in code (`native/studio/src/compliance.rs`):

| Consent switch (`ConsentState`) | Default | What it protects |
|---|---|---|
| `camera_local_consent` | **`false`** | Camera face capture cannot start without explicit user consent |
| `mic_local_consent` | **`false`** | Microphone capture requires explicit consent |
| `voice_cloning_ownership_consent` | **`false`** | Voice cloning requires voice-ownership confirmation (and Python additionally requires `consent_confirmed=True`) |
| `allow_network_tts` | **`false`** | Online Edge-TTS is disabled by default so text/speech content never leaves the machine silently |
| `allow_experimental_moc3` | **`false`** | Experimental `.moc3` rebuild buttons stay hidden by default |

The unit test `consent_defaults_fail_closed` asserts these defaults never silently flip to `true` (the red-line script also checks all 5 consent gates).

Other security measures:
- **Encrypted key storage**: API keys are written to a local `.env.encrypted` file (Fernet symmetric encryption via `cryptography`; vault key file path managed separately via `LIVE2D_VAULT_KEY_FILE`, no weak plaintext fallback). `settings.json` stores only non-sensitive settings such as `base_url` and `model`. Go test `TestMossVaultSaveAndFreeProbeEndToEnd` explicitly asserts the API key appears in neither `settings.json` nor the plaintext of the encrypted blob, and that probe responses never echo the key.
- **Loopback and SSRF protections**: in desktop-managed mode Go listens only on `127.0.0.1` and verifies `Origin` / `Sec-Fetch-Site` / Bearer token. Public-facing custom MOSS `base_url` values must use `https://` and reject `userinfo` (`user:pass@`). Local SVG parsing uses `defusedxml` with DTDs, external entities, scripts, and external URL references disabled.
- **Clean install / upgrade boundaries**: the installer uses a dedicated `AppId` and installs per-user into `%LOCALAPPDATA%\Programs\Pygmalion Studio` (no admin rights needed). Upgrades replace program files only and **do not delete your `profile/` data folder**.

## 7. User Guide

### 7.1 Download and Installation (Three Paths — Version Freshness Stated Plainly)

First, an important reality check: **the code on `main` is `0.12.4` (the new pure-native architecture), while the newest public installer on GitHub Releases is still `v0.10.13`** (published 2026-12-29). The signed manifest `pygmalion-stable.json` required by auto-update was added to the release pipeline *after* `v0.10.13`, so that Release does not contain it. Pick the path that fits you:

| Path | What version you get | Best for | Caveats |
|---|---|---|---|
| **Path 1: GitHub Release installer** | `v0.10.13` (older than current `main`) | Users who want a ready-made `.exe` from Releases right away | UI and features match `0.10.13`; **does not include most of the 0.12.x pure-native features described in this README**; will not auto-update to versions without a tag |
| **Path 2: CI build artifact from current `main`** (recommended to try latest pure-native Windows build) | `0.12.4` matching latest `main` | Users who want the pure-native workbench described here today | Requires being signed in to GitHub to download Actions artifacts; 30-day retention; unsigned builds may trigger SmartScreen |
| **Path 3: Build from source yourself** | Latest source you fully control | Developers / users who audit code before building | Requires Windows + MSVC/CMake/Go/Rust/Python + Inno Setup (steps below) |

**Path 1: Download from Releases and verify SHA-256**
1. Open [GitHub Releases](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases) and select `v0.10.13`.
2. Download `Pygmalion-Studio-0.10.13-x64.exe` and `SHA256SUMS.txt` (those are the only two assets actually attached to that Release).
3. Verify the hash in Windows PowerShell before running the installer:
   ```powershell
   Get-FileHash .\Pygmalion-Studio-0.10.13-x64.exe -Algorithm SHA256
   # Compare the printed hash with SHA256SUMS.txt
   ```
4. By default it installs to `%LOCALAPPDATA%\Programs\Pygmalion Studio` (per-user directory, no administrator privileges required).

**Path 2: Download the current `main` native installer CI Artifact**
1. Open the [Native Desktop Build workflow](https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/actions/workflows/tauri-build.yml) (historical filename contains `tauri`; content is pure native).
2. Click the newest successful (green check) run on the `main` branch.
3. Under **Artifacts** at the bottom of the page, download **`native-studio-installer`** (~362 MB when verified this session, containing the full runtime, models, and Inno Setup installer). Unzip it and run the `.exe` inside.
4. **Do not download `native-standalone-exe` for normal use.** It is only the `pygmalion-studio.exe` shell (~9.5 MB) without embedded Python, the Go service, or C++/ONNX DLLs — it cannot run the full pipeline outside the assembled bundle.
5. For unsigned CI builds that trigger Windows SmartScreen, confirm the run comes from a repository you trust, then click **More info → Run anyway**.

**Path 3: Build the Windows installer from source**
Install: Visual Studio 2022 ("Desktop development with C++" and MSVC x64) + CMake, Go (≥ 1.26; `go.mod` specifies `1.26.10`), stable Rust (`rustup`, supporting edition 2024), Python 3.12, and Inno Setup 6. These PowerShell commands mirror CI's build steps (run from the repository root):

```powershell
# 0) Compliance red-line gate (signing steps skip cleanly when no cert is configured)
python scripts/check_native_redlines.py

# 1) Build C++17 geometry kernel (MSVC x64 Release)
cmake -S core/cpp_core -B core/cpp_core/build -A x64
cmake --build core/cpp_core/build --config Release --parallel 2
& core/cpp_core/build/Release/test_cpp_core.exe

# 2) Build Go headless compute service and Rust face tracker / workbench
Push-Location api
go build -trimpath -tags nomsgpack -ldflags "-s -w -H windowsgui" -o live2d-api.exe .
Pop-Location
cargo build --release --manifest-path native/face_tracker/Cargo.toml
cargo build --release --locked --manifest-path native/studio/Cargo.toml

# 3) Assemble the embedded Python 3.12 + model desktop runtime bundle (needs network)
$env:PYTHONUTF8 = '1'
python scripts/build_desktop_bundle.py --dest "$env:TEMP\l2d_bundle" `
  --go-exe api/live2d-api.exe `
  --face-tracker-exe native/face_tracker/target/release/face_tracker.exe
if (Test-Path desktop/bundle) { Remove-Item -Recurse -Force desktop/bundle }
Move-Item "$env:TEMP\l2d_bundle" desktop/bundle

# 4) Run license-bundle check via Git Bash, then compile the Inno Setup installer
bash scripts/check-license-bundle.sh desktop/bundle
$bundle = (Resolve-Path "desktop/bundle").Path
$shell = (Resolve-Path "native/studio/target/release/pygmalion-studio.exe").Path
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" "/DStudioBundle=$bundle" "/DStudioShell=$shell" "desktop/studio-preview.iss"
# Output lands in dist/installer/
```

**Prerequisites for auto-update (no vaporware)**: in-app auto-update combines **Authenticode code signing + an Ed25519-signed `pygmalion-stable.json` manifest**. End-to-end automatic upgrades only work after maintainers configure `PYGMALION_UPDATE_PUBLIC_KEY` (Variable), `PYGMALION_UPDATE_PRIVATE_KEY` (Secret), and `L2D_SIGN_*` code-signing credentials, and **push an official tag whose version matches all four version fields**. Until then, upgrade manually with the installers above — upgrades never wipe your `profile/` folder.

### 7.2 Development Environment for Source Execution

| Dependency | Recommended version | Purpose and notes |
|---|---|---|
| Python | **3.12** (CI tests 3.11 and 3.12) | Algorithm runtime. `requirements.txt` uses `>=` security floors |
| Go | ≥ 1.26 (`GOTOOLCHAIN=auto` supported) | Builds `api/` loopback bridge; `-tags nomsgpack` is recommended for production builds to save memory |
| Rust | stable (edition 2024 support; `Cargo.lock` committed) | Builds `native/studio` and `native/face_tracker` |
| CMake + C++17 compiler | CMake ≥ 3.16; MSVC 2022 on Windows, `build-essential` on Linux | Builds `pygmalion_core` (optional speedup, strongly recommended to reproduce geometry numbers in this README) |
| System libs (Linux Rust GUI only) | `libxcb-render0-dev libxcb-shape0-dev libxcb-xfixes0-dev libxkbcommon-dev libssl-dev libgl1` | Headless CLI modes (`--audit-25d`, etc.) do not need a display server |

**Installing Python packages (important mirror tip)**: some regional package mirrors lag behind PyPI (for example, the Volcano mirror served only `psd-tools 1.18.0` and `resvg-py 0.2.4` during this session), whereas `requirements.txt` requires `psd-tools>=1.26.0`. If pip cannot find a required version, explicitly use official PyPI:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -i https://pypi.org/simple -r requirements.txt

# Optional: only to run official Core verification probes on a desktop machine:
python -m pip install -i https://pypi.org/simple "live2d-py==0.8.1" "pygame>=2.5.0; python_version < '3.14'"
# Never install live2d-py 1.x: 1.0.0+ removed live2d.v3.

# Build the C++17 geometry kernel
cmake -S core/cpp_core -B core/cpp_core/build -DCMAKE_BUILD_TYPE=Release
cmake --build core/cpp_core/build --parallel 2
./core/cpp_core/build/test_cpp_core   # Windows: ./core/cpp_core/build/Release/test_cpp_core.exe
```

On Linux, if `onnxruntime` or GUI system dependencies give you trouble, copy the apt and pip package lists from `.github/workflows/ci.yml` (proven green in CI).

### 7.3 Configuring Image Generation and MOSS Keys

**Supported providers and default priority**: `core/image_gen/router.py` tries `comfyui` (local ComfyUI) > `sd_webui` (local WebUI) > **`moss` (built-in default cloud)** > `seedream` (Volcano ARK, `ARK_API_KEY`) > `sensenova` (`SENSENOVA_API_KEY`) > `openai` (compatible endpoint, `OPENAI_API_KEY`), filtered by configuration availability. `local_placeholder` is an offline test fallback only and is not part of normal auto-priority. Set `LIVE2D_LOCAL_ONLY=1` to restrict execution to local-only.

**Saving your own MOSS API Key in the native workbench (recommended):**
1. Open the workbench and click **`设置`** (Settings) in the top toolbar (or press **`Ctrl + ,`**), then select the **`引擎与密钥`** (Engines & Keys) sub-tab.
2. In the **`生图引擎与密钥保险库（本地加密落盘）`** card, find **`MOSS API Key（内置默认生图）`** and paste your key. The field is password-masked by default (`明文显示密钥` reveals it temporarily). **Saving with an empty field keeps the existing vault key unchanged.**
3. Optional custom endpoint and model: under **`MOSS 接口地址`** and **`MOSS 模型`**, you can enter `https://api.moss.cn` or the full `https://api.moss.cn/v1/images/generations` (normalized automatically) and a model name (default `moss-image-sft-1.0`). Public endpoints must use `https://`.
4. Click **`保存 MOSS 配置与 Key`** (or `保存全部设置`) to encrypt and store the key in your local vault.
5. **Free test vs. paid image generation (protects your credits)**:
   - Clicking **`测试 MOSS（免费检查）`** runs only a local configuration check by default — **0 credits spent** (`charged_credits: 0`), and does **not** call real image generation even if your key is valid.
   - Only after checking **`付费真实生图测试（约消耗 4 积分）`** does the button switch to paid image testing. Check `quote()` in `core/image_gen/moss.py` for exact credit pricing at your chosen resolution.
6. You can also inject `MOSS_API_KEY` via environment variable for CLI/batch runs. Never paste keys into source files or commit them.

### 7.4 Five Quickstart Commands (Measured or Line-by-Line Verified)

All commands below use repo-bundled assets. **Commands 1–4 require no cloud API key at all.**

**1) Layering + Clipper2 refinement + layered PSD export (zero key)**
```bash
PYTHONPATH=. python scripts/studio_segment_52.py \
  --image docs/assets/demos/atelier-courier.svg \
  --output ./out/quickstart_layers \
  --mode auto --boundary-refine clipper --export-psd
# To use your own character, replace --image with your PNG/JPG/WebP path
```
Outputs in `./out/quickstart_layers/`: `layers/*.png`, `.psd`, `layers.json`, `hierarchy.json`, etc.

**2) Build a full model pack (mesh / deformers / physics / motion / expressions / audit report, zero key)**
```bash
# Render a test illustration from the bundled SVG (or use your own PNG directly)
python -c "from core.segment_engine.svg_source import Artwork; Artwork.read('docs/assets/demos/atelier-courier.svg').render().save('/tmp/atelier_input.png')"

PYTHONPATH=. python scripts/studio_build_deploy.py build \
  --input /tmp/atelier_input.png \
  --out ./out/quickstart_model \
  --name MyCharacter --check-motion --quiet
```
Outputs in `./out/quickstart_model/model/`: texture atlas, `model3.json`, `physics3.json`, `.vtube.json`, 28 `expressions/*.exp3.json`, 9 `motions/*.motion3.json`, and **`MyCharacter_CUBISM_IMPORT_GUIDE.md` (auto-generated Cubism import guide)**. `build_deploy_report.json` in the root summarizes all quality metrics and deployment blockers. Pass `--layers <dir>` to reuse an existing layered directory.

**3) Import the PSD and audit / render it in the native Rust 2.5D engine (zero key)**

Build the workbench first with `cargo build --release --locked --manifest-path native/studio/Cargo.toml`, then run the `--import-psd` / `--audit-25d` / `--render-motion` commands shown in [Section 3.3](#33-native-rust-25d-driving-and-motion-rendering-evidence-a).

**4) Run the standalone desktop-pet preparation workflow (zero key, existing PNG input)**
```bash
PYTHONPATH=. python -m core.workflow "Atelier quickstart test" \
  --input /tmp/atelier_input.png \
  --output ./out/pet_workflow \
  --deploy-desktop --json
```
**Measured in this session (exit code 0 — please read these fields honestly):**
- **Files written**: `pet_config.json`, `run_pet.py`, `run_pet.bat`, `run_pet.sh`, and `layers/` under `./out/pet_workflow/pet_packages/live2d_pet/`, plus intermediate layered outputs and a 44-layer `character.psd`.
- **Honest verification fields**: the JSON report also returns `artifact_type: "preparation_bundle"`, `deployment_ready: false`, and `runtime_verified: false`, with concrete `deployment_blockers` (on this machine: `motion 未被官方内核播放: error: Could not load EGL library` and `分层未达到 rig_ready（eyebrow:L、eyebrow:R）`).
- **What this means**: CLI `--deploy-desktop` currently produces a **pet preparation bundle** — scripts and layer files are assembled, but full external-host execution still requires `rig_ready` layering and passing official-Core motion playback verification. It does **not** tell you "ready to deploy" when conditions fail. If you just want a living interactive character on your desktop right now, use the **native floating pet** in workbench Tab **`5 桌宠中心`** (see [7.6](#76-desktop-pet-deployment-two-forms)), which runs on our own 2.5D engine and needs no Cubism host.
- CI's `package-pet` job also runs pet bundle generation on `main` and uploads `desktop-pet-package`. To generate from a text prompt instead, omit `--input` and set your image provider key: `python -m core.workflow "anime girl with blue hair, cat ears, white background, front view" --provider moss --output ./out/pet --deploy-desktop`.

**5) Refine in official Live2D Cubism Editor (recommended for production commercial models)**
1. In Cubism Editor, use **File → Import PSD** (menu wording varies by version, or drag the `.psd` onto the canvas) to open the PSD from step 1 or exported by the workbench.
2. Check part names, parent groups, and standard parameter IDs against `<Character>_CUBISM_IMPORT_GUIDE.md`, `cdi3.json`, and `layers.json` in the model folder.
3. Refine hair and joint meshes, deformers, and physics chains inside Cubism Editor. Then let **Cubism Editor** save `.cmo3` and export official `.moc3`.
4. License note: free vs. PRO tiers of Live2D Cubism Editor have different limits on layer count, mesh counts, and advanced features. Check Live2D's latest official terms.

### 7.5 Prerequisites for Face Capture, Voice Lip Sync, and Voice Cloning

**1) Facial motion capture (Workbench Tab `4 实时面捕`)**
- The Windows installer already includes `face_tracker.exe` plus bundled base face/pose weights.
- First launch asks for explicit camera consent (`camera_local_consent`); the program never silently opens your camera.
- Start capture inside `4 实时面捕`: the UI shows connection frame rate and parameter curves. If tracking drops suddenly, the `tracking_lost` parameter group returns the character to a safe neutral pose.
- **Honest boundary**: landmark mapping, filtering, and consent gates are covered by code and unit tests, but multi-hour real-person livestreams across diverse art styles and low light have not undergone full hardware verification on this machine (evidence **B**). Do a test stream before going live.

**2) Offline neural TTS and lip-sync driving**
1. **Download the weights first (mandatory — offline voices are silent without them)**:
   ```bash
   # Default recommendation: Kokoro-82M v1.1 multilingual FP32 ONNX (hundreds of MB archive, saved to assets/models/tts/)
   python scripts/download_models.py --model tts

   # Optional lightweight Chinese Piper backend
   python scripts/download_models.py --model tts-piper
   ```
2. Pick one of the 50 built-in voice presets in the workbench voice panel and synthesize speech, or feed external audio (WAV, etc.) to the lip-sync timeline extractor.
3. Lip-sync data flow: `extract_lip_sync_timeline` produces per-frame `mouth_open` and 5 vowel weights → written to the speech channel → the runtime mixer takes mouth ownership by weight `w` (see [4.5](#45-multi-channel-parameter-fusion-mouth-ownership-and-lip-sync-math)). It works on `ParamMouthOpenY` + `ParamMouthForm` rigs as well.
4. To use online Edge-TTS, enable `allow_network_tts` in compliance settings (default `false`). Local VOICEVOX is also supported. Review `edge-tts`'s license and service terms yourself (see [`docs/audit/THIRD_PARTY_LICENSES.md`](docs/audit/THIRD_PARTY_LICENSES.md)).

**3) Voice cloning (OpenVoice V2 ONNX)**
```bash
python scripts/download_models.py --model voice-clone
```
Once downloaded, supply a clean single-speaker reference clip with no background music (a few to ~15 seconds of clean speech) in the voice-clone panel, and **check the ownership consent box** (confirming it is your own voice or you have the owner's explicit permission). Cloning runs locally in ONNX Runtime — reference audio is never uploaded to external servers. Without consent, the backend refuses to run (fail-closed).

### 7.6 Desktop Pet Deployment (Two Forms)

| Form | Entry point | Engine underneath | Maturity and limits |
|---|---|---|---|
| **1) Native in-app floating pet** (recommended for immediate use) | Workbench Tab **`5 桌宠中心`** (`native/studio/src/floating_pet.rs`) | Rust in-house `LivePreview` 2.5D rendering + XPBD physics in a separate topmost transparent window | **A (native implementation)**: borderless transparent (`decorations(false)` / `transparent(true)`), always-on-top toggle, click-through toggle, dragging, gravity drop and soft landing, double-click parabolic jump, head pats, and speech bubbles. Needs no Cubism Core and no external pet software. |
| **2) Standalone / cross-host pet bundle** | `python -m core.workflow ... --deploy-desktop` or `POST /api/deploy/desktop` | Generates `pet_config.json` + `run_pet` launcher scripts + layer files (external host chain uses `live2d-py` / desktop runtime) | **C (partial, with prerequisites)**: when official-Core motion playback fails, GL/EGL is unavailable, or `rig_ready=false`, the bundle explicitly reports `artifact_type: "preparation_bundle"` and `deployment_ready: false`. Full external-host execution needs OS support, `live2d-py==0.8.1`, an OpenGL window context, and a model folder that passes Core checks. |

### 7.7 FAQ (Ordered by Likelihood of Tripping You Up)

**Q1: README says `0.12.4`, why does Releases only give me `0.10.13`?**
The fully signed `0.12.x` pure-native release chain landed recently and still needs the maintainer's code-signing certificate and Ed25519 update keys before a formal tag produces a new Release. To use `0.12.4` pure-native today, follow Path 2 in [Section 7.1](#71-download-and-installation-three-paths--version-freshness-stated-plainly) (`native-studio-installer` CI artifact) or build from source.

**Q2: I installed `live2d-py`, why does it still say "live2d-py not installed"?**
You almost certainly installed `live2d-py 1.0.0+` (e.g., `1.1.1`), which removed `live2d.v3`. Our `import live2d.v3` raises an error that the wrapper catches and prints as "not installed." Run `pip uninstall live2d-py`, then `pip install "live2d-py==0.8.1"`.

**Q3: Why is offline TTS silent, or why are TTS tests skipped?**
Offline neural TTS weights **do not ship inside the base installer**. Run `python scripts/download_models.py --model tts` to download Kokoro ONNX into `assets/models/tts/`. In our clean test environment without those weights, 2 cases in `test_voice_clone_and_tts.py` intentionally `skip` with `Local Kokoro model not installed` — that is by design, not a crash.

**Q4: Why did I get 39 layers once and 43, 53, or another number another time? What does "52-slot" actually mean?**
`52` ("52 slots") is the **upper bound and naming convention of the semantic slot vocabulary**, not a promise that every image produces 52 layers. Actual count depends on: (1) which parts exist in your character (no cape → no cape layer); (2) `--mode` split granularity; (3) sub-splitting/merging strategy (one-sided hair detection, separate vs. merged limbs); (4) whether completion, eyelid, and mouth-cavity layers are synthesized. In this session the same original SVG yielded **53 layers** through the PSD layering entry and **39 layers** through the integrated model builder — both are expected.

**Q5: Can the exported model be used directly in VTube Studio? Can you give me a `.cmo3`?**
- We export `.vtube.json` (VTS parameter/hotkey mapping) plus `model3.json` / `exp3` / `motion3` / `physics3` sets.
- **However**, `.cmo3` is Cubism Editor's proprietary project format and **Pygmalion does not generate `.cmo3`**. Direct-compiled `.moc3` is experimental: although it passed the official Core consistency check this round, you should verify official-Core motion playback and pixel acceptance (`cubism_runtime_ready=true`) on a machine with an OpenGL desktop and `live2d-py==0.8.1` before relying on it in VTube Studio.
- The safest official workflow: import the **PSD** into Cubism Editor, polish and save `.cmo3`, export from Cubism Editor, and load into VTube Studio. Early VTS screenshots in the repo show seams that do not represent our native renderer or polished models.

**Q6: What do I do about missing inner-lining clothes, ripped seams on arm raises, or elbow gaps?**
Those are the exact limitations listed in [Section 8.1](#81-honest-limitations). Weight-free `self_split` flags `review_required` on some poses, and extreme elbow bends still deform imperfectly. Practical steps: (1) use front-facing illustrations with slightly spread arms and gaps between arms and torso (see §4.7 prompt rules); (2) inspect layer visibility and occlusion in Tab `1 创作与分层`, touch up the image if needed, and re-run; (3) export the PSD to Cubism Editor to paint missing inner linings and adjust forearm meshes and skin weights by hand.

**Q7: Do my API keys, camera frames, or reference audio get uploaded to your servers?**
There are **no project-operated relay servers**. Image-generation requests go only to the provider you configured (such as MOSS's official API or your local ComfyUI). Keys are encrypted locally with Fernet — never stored in plaintext configs or echoed to logs. Camera face capture, offline TTS, and voice cloning all run locally unless you explicitly turn on `allow_network_tts` for Edge-TTS. All network code is open for audit in this repository (and `check_native_redlines.py` scans for non-loopback URLs).

**Q8: What should I do about Windows SmartScreen warnings or antivirus flags?**
Before an EV/OV code-signing certificate is configured, unsigned CI artifacts or self-built executables commonly trigger SmartScreen. Only run installers from repositories you trust or binaries you compiled yourself, verify hashes, and click **More info → Run anyway**. Formal tag Releases enforce an Authenticode signing precheck before packaging.

## 8. Limitations Roadmap and Contributing

### 8.1 Honest Limitations

We would rather list our weak spots up front than have you install the app and hit them by surprise:

1. **Direct `.moc3` compilation is experimental and off by default (C)**
   - It produces an in-house container, not an official Cubism Editor export, and never produces `.cmo3`.
   - It passed the official Core consistency check in this session, but motion/physics playback and pixel verification could not run without an OpenGL window context. Default CI does not install Cubism Core either — **green CI is not the same as passing official-host acceptance**.
   - For production delivery, use **PSD into Cubism Editor** or our **native 2.5D path**.
2. **Elbow seams still break under large raised-arm motion (C)**
   - In `--render-motion` on `wave` peak frames (~2.0 s into the clip), local misalignment gaps appear at the bent elbow. `studio-graph.json` `review.missing` can also report unstably detected upper/lower arm sub-slots.
   - Delivery moved from hard forearm splitting to local `ElbowBend` warps (`ParamArmLB/RB`), which mitigates but does not eliminate extreme-angle gaps. Small daily angles, head turns, blinks, expressions, lip sync, and physics are stable (0 inverted triangles in §3.3).
3. **Weight-free local layering needs human review on complex poses (C)**
   - Without optional weights, `self_split` relies on edge, color, and connected-component heuristics. Our SVG run produced `review_required: true` (elbow `gap95`, single-side arm/hand, back-hair splitting). The `--deploy-desktop` workflow on a chibi portrait also reported `eyebrow:L` / `eyebrow:R` not meeting `rig_ready`.
   - Complex multi-layer sleeves, crossed-arm occlusions, tangled capes, and non-frontal dramatic perspective are not zero-intervention today.
4. **Learned completion and advanced segmentation depend on optional model downloads and their licenses (B/C)**
   - LaMa, SD1.5 Inpainting, SCHP, and SAM2 weights are not in the base installer; you must read and accept each license in the UI before downloading. Commercial-use terms differ per upstream model license.
   - `pix2gestalt` learned completion is **placeholder / historical stub code** in this repository, not a usable production completion model.
5. **Motions and expressions are procedural templates, not generative AI motion (A, clearly bounded scope)**
   - The 28 `exp3` expressions and 9 `motion3` motions come from keyframe curve templates. They do not choreograph brand-new dances from a text prompt or reference video.
6. **Verification coverage of face tracking, voice cloning, and external model comparisons is limited (B / D)**
   - Face tracking and voice cloning have full code paths, unit tests, and consent gates, but long-duration real-person tracking across art styles and cloning naturalness have not had full hardware/subjective evaluation here (B).
   - No same-input controlled comparison against Google banana3 has been run — we make no parity or superiority claim (D).
7. **Hybrid boundary refinement trades off ultra-thin strand recall and speed (A, quantified)**
   - `clipper` cuts mean Chamfer from `2.730 px` to `0.880 px`, but 2–3 px strand recall is slightly lower than `opencv` (`0.853` vs. `0.865`), and per-part boundary time rises from a few milliseconds to tens of milliseconds.
8. **Open engineering and release debt (recorded honestly)**
   - GUI framework is still `eframe 0.33.3`, not migrated to 0.38.
   - Static architecture dependency lint FF-1 still has **8 historical reverse dependencies** in its baseline; CI runs it **warn-only** (reporting without failing PRs) — see the list at the top of `scripts/lint_architecture.py`.
   - FOSSA's free plan does not automatically approve AGPL for certain distribution package types; historical Flagged/Denied entries exist in the project dashboard. We perform manual review and carrier checks per `docs/license-policy.md` and **do not claim FOSSA policy scans are "zero-issue all green."**
   - Latest public GitHub Release is still `v0.10.13` (without `pygmalion-stable.json`). Auto-update code and signing contracts are implemented and unit-tested, but **end-to-end real-machine auto-upgrade has not yet been verified on a formally signed tag Release (B)**.

### 8.2 Roadmap (No Fake Dates — Driven by Acceptance Criteria)

| Priority | Direction | Current status | Criteria to call it done |
|---|---|---|---|
| **P0** | Ship the first signed `0.12.x` pure-native Release and complete end-to-end auto-update | Code and signing contracts implemented; CI precheck fail-closed ready (**B**) | Maintainer configures `PYGMALION_UPDATE_*` and `L2D_SIGN_*` secrets, pushes a consistent version tag, and upgrades from the previous Release installer with verified signatures and intact `profile/` |
| **P0** | Fix forearm / elbow seams under large-angle arm raises | Local warp delivery path landed; visible seam gaps remain (**C**) | `wave` / raised-arm stress sequences pass defined hole/misalignment thresholds in seam scans and native render snapshots, with reproducible regression fixtures |
| **P1** | Automate official Cubism host verification on desktop and clean stale docs | This README rewritten to match code; legacy `docs/ARCHITECTURE.md`, `docs/FAQ.md`, `docs/LIMITATIONS.md`, `docs/ROADMAP.md` still contain early WebView/browser-MediaPipe wording (**C**) | Rewrite or remove stale docs so they match pure-native `main`; provide a one-click desktop guide for the full `live2d-py==0.8.1` Core check suite |
| **P1** | In-app guided download for optional models & local TTS; layering review assistant | Download APIs and CLI exist (**B**) | First-time TTS / LaMa users jump directly from UI to license consent and download progress without typing CLI commands |
| **P2** | Geometry-aware learned occlusion completion | `pix2gestalt` is a stub; Amodal is rule/classical + optional LaMa/SD1.5 (**C / D**) | Implement genuinely trainable or clearly licensed learned amodal completion and benchmark it against baselines with human blind evaluation before advertising it |
| **P2** | Motion style expansion and external mocap import | 9 keyframe template groups today (**A**); text/video-to-motion not implemented (**D**) | Import standard skeletal animation data and map it onto parameter axes (real import pipeline before generative motion claims) |
| **P2** | Evaluate eframe 0.38 migration and clear FF-1 reverse dependencies | eframe 0.33.3 (**A**); 0.38 not migrated (**D**); 8 FF-1 baseline items warn-only (**C**) | Adapt 0.38 APIs in a dedicated branch passing `cargo test --locked` and UI regression; remove `\|\| true` from FF-1 in CI to restore PR blocking |

### 8.3 Contributing (First-Time PR Authors Welcome)

This codebase spans **Rust + Go + Python + C++**. Knowing just one of those — or even just spotting a doc error — is a valid place to start.

**1) Standard workflow**
1. Fork the repository and create a feature branch (do not push large changes directly to `main`).
2. Read [`AGENTS.md`](AGENTS.md) and the relevant `docs/algorithms/` design notes before coding to understand boundaries and data contracts.
3. Keep changes **minimal and attributable**: one PR solves one problem; do not mass-format unrelated files.
4. Open a Pull Request against `main` describing: **what changed, why, evidence grade (A/B/C/D), which verification commands you ran and their results, and what remains unverified**.
5. CI must be green before maintainer review and merge.

**2) Checks to run locally before opening a PR (aligned with CI)**
- **Pure-native red lines (mandatory)**: `python3 scripts/check_native_redlines.py`
- **C++ kernel (mandatory if touching geometry)**: `cmake --build core/cpp_core/build --parallel 2 && ./core/cpp_core/build/test_cpp_core` (Windows: `Release/test_cpp_core.exe`)
- **Python tests**: run at least the tests covering your changed modules, or the exact 15-target CI list in the collapsible block of [Section 3.5](#35-performance-and-test-baselines-measured-locally).
- **Go bridge (mandatory if touching `api/`)**:
  ```bash
  cd api
  go vet ./...
  GOTOOLCHAIN=auto LIVE2D_TEST_PYTHON="$(command -v python3)" go test -tags nomsgpack ./...
  ```
  > Note: CI's `go-build` job installs `Pillow numpy requests cryptography` for real Python bridge tests (this exact dependency was fixed in `.github/workflows/ci.yml` during this README's verification pass — previously `go-build` failed on missing `requests` in `TestMossVaultSaveAndFreeProbeEndToEnd`). Your local `LIVE2D_TEST_PYTHON` interpreter needs those packages too.
- **Rust workbench and face tracker (mandatory if touching `native/`)**: `cargo test --locked --manifest-path native/studio/Cargo.toml` (plus `native/face_tracker` tests if present). On a desktop machine you can also run `pygmalion-studio --audit-25d` for headless 2.5D acceptance.
- **License carrier gate**: run `python scripts/fossa_license_carrier_check.py --fail-on runtime` with the exact `--expect` arguments listed in `.github/workflows/ci.yml`.

**3) Hard rules maintainers enforce**
- **Honest evidence labels**: update `docs/audit/EXECUTION_LOG.md` (date, commands, environment, exit codes, counts, artifact paths) and relevant items in `docs/audit/PROJECT_ISSUES.md` with your change. Separate passing unit tests from static code reading and real host verification — never report a mock test as host acceptance.
- **Never commit secrets or unvetted binaries**:
  - No API keys, `.env` files, vault private keys, PFX certificates, `L2D_SIGN_*` secrets, Ed25519 private keys, or personal data;
  - Do not commit model weight binaries to git (respect `.gitignore` and use the optional-model download flow);
  - **Check licenses before borrowing from third-party projects** and record source, version, and license in `NOTICE` or `docs/audit/THIRD_PARTY_LICENSES.md` (e.g., GPL-2.0 Potrace stays research-isolated only);
  - Make sure showcase characters have clear rights for public display — prefer the project's own original art (`atelier-courier.svg`) or synthetic geometry when unsure.
- **Keep both READMEs in sync**: when you change features, flags, or installation steps, update both [`README.md`](README.md) and [`README.en.md`](README.en.md) so section numbering and facts stay identical.
- **Architecture red lines**: no WebView, Tauri, or local HTML pages in the desktop app; no Pollinations; camera, microphone, voice cloning, and network TTS must remain explicitly gated and off by default.

## 9. Licenses and Third-Party Notices

### Project License: AGPL-3.0-only

Pygmalion Studio source code is licensed under the **GNU Affero General Public License v3.0 only (`AGPL-3.0-only`)** — full text in [`LICENSE`](LICENSE), and also declared in `native/studio/Cargo.toml`.

What that means in practice:
- You may freely use, study, modify, and redistribute the code, including internal production use inside a business.
- **If you modify this project and let users interact with it over a network** (for example, hosting an online "upload art → get Live2D" web service), **Section 13 of the AGPL** requires you to offer those network users the source code of your modified version.
- For closed-source commercial distribution or integration without AGPL network-copyleft obligations, see the policy background in [`docs/license-policy.md`](docs/license-policy.md) (recording the ADR-001 Rev.5 "AGPL-3.0 + commercial dual-licensing" policy). To discuss a commercial license, contact the repository owner through GitHub for a written agreement. Without a signed written commercial license, AGPL-3.0-only applies.

### Code, Runtime, and Third-Party Component Licenses

**Code licenses, model-weight licenses, and trademark licenses are three separate things.** Key components are summarized below; full dependency license verification, false-positive exclusions, and license-carrier checks are documented in [`docs/audit/THIRD_PARTY_LICENSES.md`](docs/audit/THIRD_PARTY_LICENSES.md) and [`NOTICE`](NOTICE) shipped with the installer:

| Component | Version / source | License (verified wording) | Role and distribution notes |
|---|---|---|---|
| eframe / egui | `0.33` (locked `0.33.3`) | `MIT OR Apache-2.0` (checked in Cargo `license` field) | Native workbench UI framework |
| Clipper2 | **1.5.4** (vendored in `core/cpp_core/third_party/clipper2`) | **BSL-1.0** | Polygon booleans, offsets, topology governance; upstream `LICENSE.txt` text and attribution kept in tree and in `NOTICE`; statically linked into our C++ kernel |
| OpenCV / NumPy / SciPy / Pillow | See `requirements.txt` security floors | Permissive OSS licenses (Apache-2.0 / BSD / MIT-CMU, etc.) | Image processing and numerics. Scanner false positives on SciPy (LGPL IDs) are verified via the carrier check script showing those license texts are absent from shipped runtime files |
| ONNX Runtime | `>=1.31.1` (Linux/macOS) / `onnxruntime-directml` (Windows) | MIT (plus bundled third-party notices) | Local inference of ISNet / YuNet / Kokoro / OpenVoice and other `.onnx` weights |
| Kokoro-82M v1.1 & sherpa-onnx | `kokoro-multi-lang-v1_1` FP32 ONNX | Apache-2.0 | Offline neural TTS (optional download; weights not bundled) |
| Piper (fallback backend) | `vits-piper-zh_CN-xiao_ya-medium` etc. | MIT (check each voice model's release page terms) | Lightweight offline TTS alternative |
| OpenVoice V2 ONNX | `tone_encoder.onnx` + `tone_converter.onnx` | MIT | Local voice cloning (optional download; user must obtain voice-owner permission) |
| ISNet / MediaPipe / LaMa / SAM2 / SCHP | Bundled base weights + in-app optional models | Recorded per weight (ISNet, MediaPipe, SAM2 are Apache-2.0; SCHP is MIT; etc.) | Exact source URL, hash, and license text for every weight file are shown in the download consent dialog and recorded in `NOTICE` and `THIRD_PARTY_LICENSES.md`; SAM2 archives include `LICENSE-SAM2.txt` |
| pygame / pygame-ce & edge-tts | Official-Core verification probes only / optional online TTS | `pygame` metadata reports LGPL; `edge-tts` metadata reports `LGPL-3.0-only AND MIT` (per `THIRD_PARTY_LICENSES.md`) | The **main workbench UI does not depend on pygame** — pygame is only used by the OpenGL probe window. Online TTS also requires compliance with the provider's terms |
| Research-isolated comparisons (**not in production**) | `potracer 0.0.4` (Potrace port), VTracer | Potrace port: **GPL-2.0-or-later**; VTracer: `MIT OR Apache-2.0` | Allowed only via `--include-research-backends` in isolated comparisons; **0 references** in `requirements*.txt`, production code, or installers |

### Live2D / Cubism Proprietary License and Trademark Boundaries (Important)

- This project is not affiliated with, endorsed by, or sponsored by Live2D Inc. "Live2D" and "Cubism" are registered trademarks or trademarks of Live2D Inc., used here only to describe compatible workflows.
- **`live2d-py` wrapper code is MIT, but the Live2D Cubism Core binary bundled inside its wheel belongs to Live2D Inc. and is governed by Live2D's proprietary SDK license agreement.** Running `pip install live2d-py==0.8.1` means accepting the upstream distributor's Cubism Core terms (including restrictions on execution, redistribution, and commercial use).
- **This repository's source code, C++ kernel, and native Rust workbench (`native/studio`) neither bundle nor redistribute proprietary Cubism Core binaries.** The native workbench's 2.5D driving (meshes, deformers, XPBD physics, software rasterizer, floating pet) is our own implementation. Official Cubism Core is only used by verification probes after you separately install `live2d-py`.
- Commercially publishing models made or exported with official Live2D Cubism Editor also requires complying with Live2D's publication terms for Editor and Cubism SDK outputs (such as the Live2D Publish License). Check Live2D's official website for current terms.

### Character Sample and README Artwork Copyright Notice

- Some pre-existing images in `docs/assets/` (such as the Nona showcase series and early sample inputs) come from historical project test samples. The public redistribution license for certain sample assets (such as `demo_input.png`) **has not been fully confirmed**. They are kept in the repository to illustrate software output, **not to grant you permission to turn them into commercial models, resell asset packs, or redistribute them publicly**.
- All new README figures added under [`docs/assets/readme/`](docs/assets/readme/) — layering showcase, mesh overlay, nine-direction head turns, expression/lip renders, `talk` motion GIF, and the boundary benchmark chart — were generated by running this repository's current code on the project's **own original vector character "Atelier Courier"** (`docs/assets/demos/atelier-courier.svg`) or on **purely procedural synthetic test geometry** from `scripts/benchmark_hybrid_layering.py`. They carry no third-party character IP burden.
- You are welcome to share your own original characters made with Pygmalion Studio (please credit only characters whose rights you own or are licensed to use).

---

### Further Reading and Project Records

**Algorithm deep-dives (matching current implementation):**
- [`docs/algorithms/intelligent-layering.md`](docs/algorithms/intelligent-layering.md) — Intelligent layering, foreground gating, and Amodal completion
- [`docs/algorithms/mesh-generation.md`](docs/algorithms/mesh-generation.md) — Adaptive mesh generation and quality constraints
- [`docs/algorithms/rigging-and-25d.md`](docs/algorithms/rigging-and-25d.md) — Deformers, anatomical rigging, and 2.5D projection
- [`docs/audit/HYBRID_LAYERING_EXPERIMENT.md`](docs/audit/HYBRID_LAYERING_EXPERIMENT.md) — Pixel + vector hybrid layering experiment protocol and research-isolation notes

**Release, signing, and engineering audit records:**
- [`CHANGELOG.md`](CHANGELOG.md) · [`docs/release-notes/current.md`](docs/release-notes/current.md) — Version changelog and current release notes
- [`docs/audit/EXECUTION_LOG.md`](docs/audit/EXECUTION_LOG.md) · [`docs/audit/PROJECT_ISSUES.md`](docs/audit/PROJECT_ISSUES.md) — Execution evidence ledger and issue status tracker
- [`docs/audit/RELEASE_SIGNING_CONTRACT.md`](docs/audit/RELEASE_SIGNING_CONTRACT.md) · [`docs/audit/THIRD_PARTY_LICENSES.md`](docs/audit/THIRD_PARTY_LICENSES.md) — Release signing contract and third-party license ledger
- [`AGENTS.md`](AGENTS.md) — Repository development rules and evidence grading policy

> **Note on legacy docs in `docs/`**: several historical documents (such as `ARCHITECTURE.md`, `FAQ.md`, `ROADMAP.md`, `LIMITATIONS.md`, `NATIVE_STUDIO.md`) were written during the transition from the earlier browser / MediaPipe / WebView architecture to the pure-native architecture. Some sections still describe old interfaces or superseded workflows. When they conflict with this README, **trust this README together with the current source code, `AGENTS.md`, and `CHANGELOG.md`** (cleaning up those legacy documents is tracked in P1 of the roadmap).

---

<p align="center">
  If this project helps you, a <b>Star</b>, an <b>Issue</b>, or sharing your first character goes a long way.<br>
  Bringing flat characters to life with math and code.
</p>

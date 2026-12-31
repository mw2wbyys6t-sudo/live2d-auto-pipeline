<p align="center">
  <img src="docs/assets/branding/banner.png" alt="Pygmalion Studio — From Image to Living Character" width="100%">
</p>

<h3 align="center">From Image to Living Character · AI-Powered Automated Live2D Production Platform</h3>

<p align="center">
  <a href="https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases"><img src="https://img.shields.io/badge/version-0.10.12-ff5a8a?style=flat-square" alt="version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-42e3d4?style=flat-square" alt="license"></a>
  <img src="https://img.shields.io/badge/Desktop-Rust%20%2F%20egui%20Pure--Native-a78bfa?style=flat-square" alt="rust">
  <img src="https://img.shields.io/badge/Core-Python%203.12%20%2B%20Go%201.26-38bdf8?style=flat-square" alt="stack">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong> ·
  <a href="#nona-end-to-end-real-case-study">Nona Case Study</a> ·
  <a href="#core-technical-principles">Technical Principles</a> ·
  <a href="#architecture--ownership">Architecture</a> ·
  <a href="#quick-start">Quick Start</a>
</p>

---

## Why Pygmalion Studio?

Traditional Live2D production requires days to weeks of manual part separation, occlusion repainting, mesh vertex placement, deformer rigging, and physics tuning. Meanwhile, most AI tools stop at flat image generation or coarse foreground cutouts that cannot be animated directly.

**Pygmalion Studio** is a **pure-native desktop automated Live2D production workbench** that unifies **semantic part layering, motion-aware amodal completion, adaptive auto-mesh placement, anatomical rigging & physics, real-time 2.5D preview, offline voice/desktop-pet driving, and `.moc3`/PSD export** in one cohesive local-first workflow.

| Dimension | Manual PS + Cubism | Single AI Image / Cutout Tool | **Pygmalion Studio** |
|---|---|---|---|
| Illustration → Animated Model | Fully manual, days–weeks | Flat PNGs only, no mesh/rig | Automated layering → completion → mesh → rig → preview/export |
| Mesh & Skinning | Hand-placed contour & interior points | Not supported | Part-aware Delaunay auto-placement (`0` uncovered px) + 4 anatomical weight rules |
| Runtime & Delivery | External host required | No runtime | Pure-native Rust 2.5D + XPBD physics + 50 offline voices + `.moc3`/PSD export |

---

## Nona End-to-End Real Case Study

Every figure and metric below was generated directly by the current `main` codebase running **offline on CPU (Linux x86_64)** on **Nona** (`512×768 RGBA`)—no mocked visuals or fabricated benchmarks:

<p align="center">
  <img src="docs/assets/demos/nona_e2e_pipeline.png" alt="Nona end-to-end real automated pipeline" width="100%">
</p>

<table align="center">
  <tr>
    <td align="center" width="32%">
      <img src="docs/assets/demos/nona_live_motion.gif" alt="Nona Rust 2.5D live motion GIF" width="240"><br>
      <sub><b>Rust 2.5D Live Motion</b> (24-frame loop · 0 inverted tris)</sub>
    </td>
    <td width="68%" valign="top">
      <b>Measured Pipeline Output on Nona</b>
      <table>
        <tr><th>Stage / Metric</th><th>Measured Output</th><th>Core Module</th></tr>
        <tr><td>Semantic Layering &amp; Amodal</td><td><b>43 layers</b> (incl. synthesized eyelids, mouth cavity, cheeks)</td><td><code>SemanticSegmenter</code> + <code>LayerComposer</code></td></tr>
        <tr><td>Local 52-Slot Bridge</td><td><b>6.11 s</b> · 40 layers · YuNet face detection · 68 params</td><td><code>scripts/studio_segment_52.py</code></td></tr>
        <tr><td>Adaptive Auto-Mesh</td><td><b>2,915 verts / 4,049 tris</b> · <b>0 px</b> uncovered · <b>0</b> degenerate</td><td><code>MeshGenerator.generate_combined_mesh</code></td></tr>
        <tr><td>Rigging &amp; <code>.moc3</code> Compile</td><td><b>32 deformers</b> (22 Warp + 10 Rot) · <code>Nona.moc3</code> <b>227 KB</b></td><td><code>Live2DBuilder</code> + <code>moc3_pipeline.py</code></td></tr>
        <tr><td>Real-Time 2.5D &amp; Physics</td><td>CPU raster <b>7.13 ms/frame</b> · <b>0</b> flips / 42 poses · 9 XPBD chains</td><td><code>native/studio/src/live_preview.rs</code></td></tr>
        <tr><td>Deliverable Pack</td><td>RLE PSD (<b>1.9 MB</b>) · 28 expressions · 10 motions · VTS JSON</td><td><code>psd.rs</code> · <code>vtube_json.py</code></td></tr>
      </table>
    </td>
  </tr>
</table>

---

## Automated Workflow & Honest Status

```mermaid
flowchart LR
  A["Prompt / Illustration<br/>(Optional / Import)"] --> B["Foreground Gate &amp; Layering<br/>(Automated)"]
  B --> C["Occlusion &amp; Amodal Fill<br/>(Automated + Guard)"]
  C --> D["Adaptive Auto-Mesh<br/>(Automated · 0 Gaps)"]
  D --> E["Anatomical Pivots &amp; 32 Deformers<br/>(Automated)"]
  E --> F["60fps Physics / Exp3 / Motions<br/>(Automated)"]
  F --> G["Rust 2.5D / PSD / moc3<br/>(Auto Export + Optional Polish)"]
```

| Stage | Automation | Current Status | Honest Notes |
|---|---|---|---|
| Import / AI Generation | Automated / Optional | **Available** | Drag-and-drop PNG/PSD; cloud image providers require API keys with offline fallback |
| Semantic Layering &amp; Amodal | Automated (+ manual edit) | **Available** | ISNet-gated semantic parser (records honest degradation if weights missing) or zero-weight `self_split` |
| Adaptive Auto-Mesh &amp; Weights | Automated | **Available** | Part-aware landmarks + pixel-exact zero-gap repair + 4 anatomical weight strategies |
| `.moc3` &amp; RLE PSD Export | Automated | **Available** | Emits `.moc3`, `.model3.json`, 60fps `physics3`, RLE PSD (`.cmo3` requires importing PSD into Cubism Editor) |
| Live 2.5D / Voice / Desktop Pet | Automated | **Available** | Pure-native Rust 2.5D + XPBD physics + 50 offline neural voices &amp; voice cloning + standalone pet pack |
| Webcam Face Capture / Windows Host | Pipeline ready | **Pending Host QA** | Unit-tested local ONNX pipeline; physical webcam and clean Windows installer QA pending host verification |

---

## Core Technical Principles

> Deep derivations, line-level source links, and ablation notes live in [`docs/algorithms/`](docs/algorithms/).

### 1. Semantic Layering & Motion-Aware Amodal Completion

Combining foreground silhouette gating (ISNet / source alpha), edge-barrier connected components (`SelfSplit`), chromatic iris separation (`_chromatic_iris`), and motion-aware amodal under-painting with foreground edge unmixing ($8 < \alpha < 245$):

$$L_i(x,y) = \bigl(I_{\text{fg}}(x,y),\; M_i(x,y)\bigr), \qquad \hat{C}_{\text{fg}} = \operatorname{clip}\!\left(\frac{C_{\text{obs}} - (1 - a)C_{\text{bg}}}{\max(a,\,0.22)},\,0,\,255\right)$$

<p align="center">
  <img src="docs/assets/algorithms/nona_layering_amodal.png" alt="Nona real part layering and amodal completion" width="100%">
</p>

- Automatically synthesizes dynamic hidden layers (`eyelid_left/right` with local skin blending + antialiased lash arcs, `mouth_cavity` with `rest_opacity=0`, cheeks/tears, and circular elbow/knee joint caps).
- Deep dive: [**Intelligent Layering & Amodal Completion →**](docs/algorithms/intelligent-layering.md)

### 2. Adaptive Auto-Mesh Placement & Topology Optimization

[`MeshGenerator.generate_combined_mesh`](live2d_builder/mesh/generator.py) pairs curvature-refined contours ($\cos\theta < 0.74 \Rightarrow 0.58\times$ spacing), part-aware anatomical seeds (6-point facial rings, 9-point limb fans, 3-track hair/skirt ribbons, 3-band neck hinges), hexagonal staggered interior lattices ($s\sqrt{3}/2$), component/notch-filtered Delaunay triangulation, 100-pass half-weight Laplacian relaxation, and pixel-exact gap completion + red-green sliver splitting ($\text{AR} \le 12.5$):

$$\cos\theta = \frac{\mathbf{v}_1 \cdot \mathbf{v}_2}{\|\mathbf{v}_1\|\|\mathbf{v}_2\|} < 0.74 \;\Rightarrow\; s' = 0.58\,s, \qquad \text{AR} = \frac{L_{\max}^2}{4\sqrt{3}\,A} \le 12.5$$

<p align="center">
  <img src="docs/assets/algorithms/nona_mesh_parts.png" alt="Nona 6-part adaptive mesh close-up" width="100%">
</p>

- Tiny curved features ($\le 400\text{ px}$: iris, smile mouth, brows) automatically use a **5×3 curved quad patch** (15 verts / 16 tris).
- For real-time 60fps preview, Rust [`build_adaptive_mesh`](native/studio/src/live_preview.rs) performs active-cell compaction, 1.5px-margin silhouette snapping, and area-guarded (≥55%) relaxation with **0 inverted triangles**.
- Deep dive: [**Adaptive Mesh Generation →**](docs/algorithms/mesh-generation.md)

### 3. Auto-Rigging, 2.5D Head Projection & Physics

Anatomical pivots are inferred from segmented alpha bounds and paired with 4 constrained weight rules (`owned_rigid`, `proximal_ring`, `neck_hinge`, `root_tip`) before baking into a parent-first Live2D deformer hierarchy (32 deformers on Nona). Head yaw/pitch follows Cubism's exact sign conventions:

$$z = -(d_x \sin\theta_x - d_y \sin\theta_y),\quad p = 1 + \frac{z}{D},\quad t_x = p_x + d_x(0.55 + 0.45\cos\theta_x)p + S_x\sin\theta_x$$

- Offline export writes decoupled 60 FPS `physics3.json` (`ParamHairSwing*` lateral + `ParamHairPitch*` vertical); the native workbench runs an in-house **XPBD physics solver** (9 chains × 3,600 frames = 0 NaN) and multi-source `ParamMixer`.
- Deep dive: [**Rigging, Deformers, 2.5D & Physics →**](docs/algorithms/rigging-and-25d.md)

---

## Architecture & Ownership

<p align="center">
  <img src="docs/assets/diagrams/architecture_pipeline.svg" alt="Pygmalion Studio Architecture and Ownership Map" width="100%">
</p>

- **In-house algorithms & architecture (AGPL-3.0)**: `SelfSplit`, `LayerComposer` amodal completion, `MeshGenerator`, custom `.moc3` compiler, pure-native Rust/egui 6-mode workbench (`Ctrl+K` command palette, dual theme, native RLE PSD, 2.5D engine, XPBD physics), and loopback-only Go task sidecar.
- **Third-party open-source / optional models**: `ISNet`, `YuNet`, `Kokoro / OpenVoice V2`, `egui`, `OpenCV`, `SciPy` (see [docs/license-policy.md](docs/license-policy.md) and [NOTICE](NOTICE)). Optional `live2d-py` is used strictly for pixel verification and bundles Live2D Inc.'s proprietary Cubism Core (never redistributed by this repo).

---

## Pure-Native Workbench & Host Compatibility

The `main` branch runs **100% pure-native** (legacy Web/Next.js and Tauri WebView shells removed). Below is Nona's 43-layer PSD live inside `pygmalion-studio`:

<p align="center">
  <img src="docs/assets/screenshots/workbench.png" alt="Pygmalion Studio pure-native Rust workbench with Nona 43 layers" width="100%">
</p>

| Export Format | Status | Honest Scope |
|---|---|---|
| **RLE `.psd` + `layers.json`** | Automated | Ready for manual refinement in Live2D Cubism Editor |
| **`.moc3` + `.model3.json` + `physics3` + `Exp3` + `motion3` + `.vtube.json`** | Automated | Previously verified in Cubism 5.3 & VTube Studio; does not spoof proprietary `.cmo3` editor files |
| **Standalone Pet Pack (`pet.json`) &amp; LayerIR** | Automated | Drives directly in the native 2.5D runtime with 50 offline voices &amp; lip-sync |

---

## Quick Start

Requires Rust stable, Go 1.26+, and Python 3.12+.

```bash
pip install -r requirements.txt
cargo run --release --manifest-path native/studio/Cargo.toml

# Headless CLI example on Nona
python scripts/studio_segment_52.py --image docs/assets/demos/nona_input.png --output out/nona_seg
./native/studio/target/release/pygmalion-studio --psd out/nona_seg/layers.json out/nona_psd
```

### Verification & Tests

```bash
python3 scripts/check_native_redlines.py
cargo test --locked --manifest-path native/studio/Cargo.toml
(cd api && go test -count=1 ./...)
python -m pytest -q drivers/live2d_runtime core live2d_builder scripts tests
```

---

## Known Limitations & Roadmap

- **Short bob-cut seam at extreme poses**: As visible in Nona's extreme `±28°` yaw+pitch frames, horizontal seams can still appear between front and back bob hair layers.
- **Complex layering vs. pro artists**: Tight neck bows, intricate layered outfits, and heavy occlusions still benefit from Mode 1 manual touch-up.
- **Host QA pending**: Clean Windows installer, physical webcam tracking, and high-refresh desktop feel await physical host testing.
- **Next milestones**: Unsaved close confirmation dialog, timed autosave recovery, and multi-view occlusion consistency.

**Docs**: [Intelligent Layering](docs/algorithms/intelligent-layering.md) · [Adaptive Mesh](docs/algorithms/mesh-generation.md) · [Rigging & 2.5D](docs/algorithms/rigging-and-25d.md) · [Architecture](docs/ARCHITECTURE.md) · [License Policy](docs/license-policy.md) · [Execution Log](docs/audit/EXECUTION_LOG.md)

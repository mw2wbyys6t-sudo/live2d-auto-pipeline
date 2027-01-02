# Lucy residual dance attachments and bounded implementation proposal

## Status

Diagnosis is complete. No product source file was edited, no product binary was built, and no installer was changed during this follow-up. All new scripts, renders and reports are private acceptance artifacts. The existing 0.10.13 source freeze was respected.

The remaining 37 of 42 disconnected frames are explained by two different attachments. The hand is detached in 22 frames, the narrow hair_back piece is detached in 23 frames, and 8 frames contain both failures. There are 14 hand-only,15 hair-only and 5 fully connected frames. The waist completion has removed the large torso separation, but the two residual failures remain visible.

## How this was verified

Two diagnostic derivatives retain every source PNG alpha byte exactly. One replaces only RGB with layer-specific solid colors. The other replaces RGB with global source-coordinate colors. Generation evidence is deliberately omitted from these RGB-edited diagnostic manifests, which explicitly identify their diagnostic purpose.

The existing subdivision3-candidate.exe rendered both derivatives through the same native 42-frame path. All 42 normal, label and coordinate outputs have exactly equal alpha arrays, output dimensions, fixed viewport, parameter values, sample times and source frame indices. No alpha dilation, clipping, island deletion or motion reduction was applied.

The frozen binary SHA256 is71a845d06d57679eacb3cc4149e9288528272a230b957f348ea39c795ee139e0. The source layers.json SHA256 is2bb8962256d05dd6b809956eb43003123c9281350c780d53b5f73a462767fedf. live_preview.rs remains3707e2e8ed56ed16d4c68f35a30a09d69d332956462d46675d44eeb65c975dc5, identical to the previous implementation handoff.

Layer attribution uses fully opaque interior pixels with a palette match tolerance of 2 RGB levels. Uncertain boundary pixels remain included in component areas. RGB coordinate estimates have channel-quantization and interpolation uncertainty, approximately 5 source pixels horizontally and 7 vertically for qualified interior matches. They are diagnostic estimates. The wrist projection below separately mirrors the actual arm formula using metrics emitted by an already-built frozen native test binary.

## What the residual pixels belong to

| Material | Detached frames | Total detached output pixels across 42 frames | Confidently attributed interior pixels | Original source alpha bounds |
|---|---:|---:|---:|---|
| hand_R |22|35,369|28,890|[187,299,254,415]|
| hair_back |23|16,801|12,979|[463,130,482,263]|

Every substantial detached component is dominated by one of these two labels. The 52,170 total detached pixels include every alpha-at-least 64 component pixel, including components smaller than 20 pixels. No image was altered to achieve these counts.

## Wrist failure with source coordinates

The source hand touches the foreground forearm stored in arm_upper_R at one-pixel distance. There are 91 such neighboring pixel pairs. A representative actual pair is hand_R[243,414] and arm_upper_R[243,415]. These are adjacent pixels on the cuff, not arbitrary centers of bounding boxes.

The native bind metrics for the new waist source place the right shoulder near[270.000,383.500] and elbow near[243.480,543.257] on the 717 by 1024 canvas. The existing field named wrists uses a far hand alpha reference near[226.487,300.862]. The cuff contact supplies the actual wrist attachment for the next change.

At frame 0 the resolved right upper-arm parameter is-53.60717 degrees and the forearm parameter is 135 degrees. The existing source forearm pixel is transformed with the upper-bone branch because it belongs to arm_upper_R. The adjacent hand pixel uses the child branch.

| Frame | Hand cuff output coordinate | Adjacent source forearm output coordinate | Present gap in output pixels | Gap when the forearm point uses the same child role |
|---|---|---|---:|---:|
|0|[85.893,273.736]|[226.737,239.123]|145.034|0.653|
|16|[186.314,309.487]|[243.441,249.344]|82.950|0.594|
|24|[243.026,261.719]|[244.168,262.670]|1.486|0.584|
|41|[172.128,455.422]|[233.854,402.045]|81.604|0.540|

The maximum present cuff gap over 42 frames is approximately 145.03 output pixels. The maximum local gap after assigning both contact points the child transform is 0.653 pixels. This is a diagnostic expected mapping, not an implemented mesh split or a completed character render. Pixel-center, crop and tessellation approximations are small relative to the measured failure.

The earlier attempt to use a nearest-bone field across the whole folded U-shaped image generated 2326 inverted triangle incidences. It remains rejected. A continuous source image containing two overlapping anatomical branches cannot safely become a coherent single-bone mesh by changing one scalar distance field.

## Hair failure with source coordinates

The detached hair_back is a thin 19-pixel-wide material piece on the viewer-right side of the head. Its alpha overlaps hair_front at 162 source pixels in[463,130,465,217], face at 115 pixels in[463,204,469,263], and hair_side_R at 94 pixels in[463,217,472,263].

The actual shared source point[464,176]is inside the hair_front/hair_back attachment. Native source-coordinate color renders recover the same encoded source coordinate[463.294,176.518] on both materials. The nearest qualified source match is only 0.875 pixels from the chosen source point on each material.

| Frame | hair_back output coordinate | hair_front output coordinate | Separation in output pixels |
|---|---|---|---:|
|0|[369,122]|[360,116]|10.817|
|16|[387,158]|[375,161]|12.369|
|24|[373,119]|[365,121]|8.246|

There are 25 frames with a qualified source match within 2 pixels on both materials. Their measured separations range from 3.00 to 16.28 output pixels. Frames with an occluded or unqualified source point remain marked as unavailable, instead of being assigned a false precise correspondence.

The cause is separate geometric depth/parallax and physics application to each semantic group without a shared attachment constraint. deform_vertex_25 d assigns HairBack negative rest depth while HairFront receives positive depth, then projects and applies their different XPBD chains independently. Rest-normalized identity at zero rotation does not guarantee that overlapping roots remain connected during a turn.

## Bounded safe change after root coordinates a new build

### 1. Correct material ownership at the folded wrist

The segmentation owner should return a foreground forearm material piece separate from the true upper arm. Seed its ownership from the actual cuff contact and the measured elbow, and retain the upper-arm shoulder patch in the upper bone. Keep every original visible texel and its original RGB owner. The coverage union at rest must be preserved. Avoid a global nearest-bone field across the whole U-shaped mask.

Triangulate along the material ownership boundary so one triangle does not straddle two conflicting rigid bone roles. Separate material mesh pieces can share the original texture UVs. This avoids using alpha growth to cover the incorrect transform and avoids deleting the isolated hand. Any newly exposed hidden upper-arm pixels require actual amodal completion with separate evidence.

The exact source contact pair[243,414]/[243,415]must use the same child-bone transform after this split. The upper-arm shoulder patch must continue to use the upper parent transform. Derive a wrist attachment from the cuff contact, keeping the far hand reference distinct from that attachment.

Precise owner modules are core/segment_engine/anime_body.py::_terminal_hands and _crossing_sleeve for coarse material ownership, core/segment_engine/standard_hierarchy.py::extract_standard_sublayers for detailed parts, and scripts/studio_segment_52.py for the final exported material pieces. The segmentation/PSD owner should coordinate the change, with the native deformation owner validating the new roles.

### 2. Honor explicit material binding during native reopen

The native mesh document already serializes a binding string. mesh_document.rs::reapply_native_meshes currently restores positions, UVs, triangles and keyforms but does not consume that binding string. Renaming a layer or adding intended binding metadata alone will therefore be insufficient for reliable persistent overrides.

The root-owned native mesh-document code should validate a present binding against known PartGroup values, apply it during mesh installation/reopen, and preserve the existing name-based fallback when the optional field is absent. Recompute anatomical bind metrics from the complete side after applying changed roles, or retain the explicit source bind anchors. Do not let largest-only selection discard an elbow cap when an arm acquires another material piece.

This is an incremental consumer for an existing serialized field. It does not require replacing the project model or UI. Source material ownership and native binding must be delivered together.

### 3. Constrain the hair attachment separately

The native deformation owner should give the back-hair attachment the same parent frame as the connected front-hair root. Use the measured rest-space attachment band, including the source point[464,176], rather than a per-frame image-space shift.

At the attachment band, relative depth/parallax and XPBD displacement should be zero relative to the parent attachment. Away from it, smoothly restore the existing free-hair depth and dynamics. Preserve the requested head angles and the free tip motion. Do not globally disable HairBack depth or erase the detached strand.

The relevant code is live_preview.rs::deform_vertex_25 d around z_rest and the HairBack XPBD branch. Attachment parent identity and source anchors should survive project/model-pack persistence. Root owns the document fields and persistence, while the motion/deformation owner owns the local head transform after the freeze is coordinated.

### 4. Keep pose retargeting as an explicit subsequent mode

A source with an already folded elbow still needs inverse-bind pose retargeting to match absolute tracked bone orientations. Preserve legacy delta behavior by default, and introduce an explicit retargeting mode that composes target transforms with inverse source-bind transforms. Keep the original 27 tracks unchanged. This should follow the contact/material fixes and must not be used to conceal their failures by reducing angles.

## Failing regression sketches

1. A real-cuff material test records source adjacency at[243,414]/[243,415], the frozen bind metrics and all 42 resolved parameter frames. Resolve the material piece owning each point. Assert equal child ownership at the wrist and a contact distance below 2 output pixels for the frozen camera. The current implementation fails near 145 pixels in frame 0. Also assert the shoulder patch retains its upper role.
2. A coverage test renders the new material partition in the unchanged source pose. Assert unchanged visible source RGB and alpha, complete ownership of every original visible texel, and zero triangles spanning two incompatible roles. Amodal-only additions must carry separate generation evidence.
3. A binding persistence test installs a mesh with an explicit ArmLowerR binding that differs from the layer name, saves and reopens the project, then verifies that the role and cuff trajectory persist. The present reapply implementation does not consume this field. An absent binding must keep old projects working, and an unknown binding should fail validation.
4. A hair attachment test creates matching root vertices at source[464,176] on the connected materials, resets physics, and evaluates the exact recorded poses plus the head-angle grid. Assert a shared parent result at the attachment, while a free tip retains nonzero parallax and physics. The native readback currently separates the shared source coordinate by about 11 pixels in frame 0.
5. Repeat the unchanged 42-frame dance on Lucy, Nova and Kenney. Require zero signed-area folds and no output-edge clipping. Verify hand and attached hair remain connected in all Lucy frames, inspect material contours visually, and compare exact raw parameter/sample hashes. Connected-component scores alone cannot pass naturalness.

## Evidence and reproducibility

All paths below are under acceptance.

- motion-next/component-material-map.json contains every component, area, palette identity and available source-coordinate estimate.
- motion-next/component-overlays/frame_0000.png and frame_0016.png show both isolated materials.
- motion-next/source-contact-frame-00.png and source-contact-frame-16.png show the actual source cuff pair after the two present transforms.
- motion-next/source-material-locations.png marks the original two material pieces and attachment coordinates.
- motion-next/source-contact-projections.json records all 42 current and same-child-role local mappings.
- motion-next/frozen-native-joint-diagnostic.log records metrics from the existing native test binary.
- motion-next/material-labels/palette.json records original PNG and alpha hashes.
- diagnose_lucy_material_mapping.py prepares RGB-only derivatives.
- analyze_lucy_material_components.py rechecks exact alpha, camera, parameter frames, times and indices before attribution.
- project_lucy_source_contacts.py reproduces the local arm projection diagnostic.

No change proposed here has been installed into the frozen product. The same-child-role wrist numbers establish a bounded failing constraint and an expected local target. A complete natural-motion result still requires the proposed material split, attachment persistence, geometry tests and real rendered verification.

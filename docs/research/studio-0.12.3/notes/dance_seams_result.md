# Dance joint implementation handoff

## Current status

The bounded native joint fixes are implemented in live_preview.rs. Full natural complex dance acceptance remains FAILED for Lucy. Do not ship or report the overall dance goal as completed.

- Final source normal native tests pass 129 with one explicit local diagnostic ignored by default. Focused live_preview tests pass14.
- Copied candidate7 renders all42frames for Nova, Lucy-final and Kenney-female with zero reported inversions and no edge-alpha pixels. The fresh final build/rerender is complete in dance/seams-final-*.
- Exact input parameter-frame SHA256 matches the baseline at 8a70bbe6a531481473d71a908df0f95ceafe23558fb310a7c71ef5944cc65577. The42-frame,27-track real motion was untouched.
- Independent PNG validator for candidate7 gives multi-component frames Nova1 to0, Lucy32 to37, Kenney31 to30. Lucy detached-alpha average falls23.182% to21.326%, while its hand and waist still separate visibly. It is a failure.

## Kept source changes

- Alpha-run shoulder selection adjacent to torso avoids averaging a folded forearm with the shoulder.
- Two-segment alpha path fit recovers folded elbows. PCA centerline intersection corrects the inside-corner bias. A source direction turn of at least60degrees is required before replacing a semantic elbow seam, preventing broad nearly-straight sleeves from becoming false hinges. Identified hand alpha supplies a distal reference.
- Shared half-angle disks at elbow and knee collars give adjoining textures identical coordinates there. Separate upper/lower semantic parts keep their intended bone branch outside the collar. Distal endpoints receive the full original requested rotation.
- Shoulder parent rotation stays rigid. Shoulder pivot and all arm vertices follow the same full torso transform. The experimental finite shoulder pin was removed because it caused folds and could pin a moving hand near the shoulder. No claim of a finite shared shoulder skin disk is made.
- Added shape, source-socket, exact collar-coordinate, exact shoulder-pivot and full-angle endpoint tests.

## Actual source overlap evidence

- Nova four upper/lower arm/leg alpha-overlap pairs have zero coordinate discrepancy across all42 sampled resolved poses. Samples per pose are515,235,334,320 respectively, sampled every fourth source pixel.
- Lucy leg pairs are nearly/all exact, but its upper/lower arm overlap extends beyond the common collar. Maximum discrepancy reaches86.90px on the left and13.44px on the right in the current fixed source layers. These are explicit failures, not hidden by a generic continuity test.
- Lucy arm_upper_R contains foreground folded forearm alpha. It must be separated into coherent material ownership and the hidden upper-arm/waist regions completed. This cannot be solved reliably by assigning the whole existing layer to a single bone. Source lower legs are cropped, so this fixture cannot validate feet.

## Rejected experiments

- First inverse-distance joint blend produced3018/992 Nova/Lucy inverted triangle incidences and was rejected.
- An early shared angular field produced30/467 and was rejected.
- Automatic nearest-bone reassignment of the folded source was tested separately. It made shared alpha coordinates agree but generated2326 inverted triangle incidences on Lucy, including opaque alpha. It was REMOVED from production source. The explicit local diagnostic can reproduce an alternate merged-arm evaluation with STUDIO_LIMB_ALTERNATE=merged.

## Ownership and continuation

Only anatomical metrics, bind helpers, deformation and focused tests in live_preview.rs were changed for this task. CachedLayer, rendering loops, mesh_document modules, project.rs, main.rs and performance_export.rs were left to root.

Please continue through the source segmentation/material-ownership and amodal-completion owner for Lucy arm_upper_R and the hidden clothes_top waist strip. Existing delta parameter semantics were preserved. Canonical rest-pose retargeting for strongly pre-bent source limbs is still missing. Zero inversions and fixed camera are diagnostics and do not prove naturalness.

## Final verified artifacts

- Final copied native debug binary dance/seams-verified.exe is25,692,672bytes, SHA256257264b57497378bd5aff333ded44c6e48075190becf1eb491401a9c6ce0a9b3. It is an audit binary and not an installer.
- live_preview.rs SHA2563707e2e8ed56ed16d4c68f35a30a09d69d332956462d46675d44eeb65c975dc5. The file also contains concurrent root-owned mesh changes.
- Untouched motion file SHA2561856e269f06ae21789e0b172b51cfe5e8f60ad70e5a230a1afd7407f46ee1ac4.
- Final render directories dance/seams-final-Nova, seams-final-Lucy-final, seams-final-Kenney-female each contain42PNGs, no inverted triangles, no edge alpha and unchanged input frames.
- Actual final contact sheets dance/seams-final-*-contact.png were inspected visually. Nova remains connected, while Lucy detached forearm/hand and waist are visibly unresolved. Kenney still has outline/cut artifacts.
- Final independent QA reports dance-seams/Nova-final-qa.json, Lucy-final-qa.json, Kenney-final-qa.json. Exact final detached area means are0,0.21325796067629857,0.0017658608793173342 respectively.
- Machine-readable compact handoff dance/seams-final-validation.json.
- Full native test log dance/seams-native-final-tests.log passes129, ignores one explicit fixture diagnostic.
- Audit docs/audit/021_JOINT_CONTINUITY.md records kept implementation, measured overlap properties and failing cases.

The original requested overall natural-complex-dance result remains incomplete. The material ownership/occlusion and pose-retargeting work is outside this agent's exclusively assigned deformation section and needs continuation by root and the source segmentation/completion owner. No final installer was generated by this agent.

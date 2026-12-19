# Architecture Dependency Decoupling

> 归档说明（2026-12-15）：本文中涉及 SAM/SAM2+GroundingDINO、l2d_sam_iter2、pix2gestalt 的方案已按产品决定废弃，分层与遮挡补全改走 KMeans + ISNet/自有颜色与边缘拆分、扩散/Telea 补画；本文保留为当时决策记录。

## Decisions

- scope: remove the eight R4 dependency-direction violations and the `core.segment_engine` backend/import cycles confirmed by the current architecture lint and static import analysis.
- invariant: `core` does not import `drivers`, `llm_bridge`, or `live2d_builder`; `live2d_builder` does not import `drivers`; `segment_engine` shared contracts and package initialization do not import backend implementations.
- invariant: preserve current CLI commands, workflow outputs, desktop-pet behavior, rigging behavior, exporter verification gates, and supported public import paths.
- contract: shared segmentation exceptions, evidence records, and immutable standard-part data live in a lightweight contract module; old imports re-export the same class objects and values.
- contract: runtime verification remains implemented by `drivers.live2d_runtime`; exporter pipeline receives verification operations from an outer composition boundary, with a compatibility entry point retained where currently public.
- contract: application composition selects drivers, LLM providers, rigging, and desktop-pet adapters; core workflows receive optional capabilities through explicit constructor/factory dependencies and remain usable without those optional adapters.
- failure behavior: missing optional capability preserves the existing explicit skip/error behavior; verification failures continue to fail the export gate as they do today.
- test: architecture lint R4 reports zero violations; subprocess cold-import matrix covers segment-engine import orders; affected CLI/workflow/exporter tests pass; existing package-level imports remain valid.
- rollout: implement in four independently verifiable batches: (1) segment-engine shared contracts and lazy package exports; (2) exporter/runtime verification seam; (3) workflow rigging and desktop-pet composition; (4) CLI integrations with drivers and LLM bridge.
- scope control: do not include the existing unconnected atlas-consistency gate, large-file decomposition, or unrelated segmentation behavior changes.

## Working notes

- Baseline command `python scripts/lint_architecture.py --json` currently exits 1 with eight R4 violations: four in `core/cli.py`, two in `core/workflow.py`, and two in `live2d_builder/exporter`.
- Static analysis indicates segment-engine cycle pressure through `semantic.py`, `sam2_gd.py`, `l2d_sam.py`, `layer_quality.py`, and eager re-exports in `segment_engine/__init__.py`. Runtime cold-import behavior has not yet been measured.
- User workspace has unrelated uncommitted changes in `live2d_builder/layer_loader.py`, `tests/unit/test_layer_loader.py`, plus the previous motion and web security-audit fixes. Those changes must remain untouched.
- Batch 1 should retain compatibility aliases such as `SemanticLayerer`, `SemanticSegmenter.STANDARD_PARTS`, and old `sam2_gd` exports while moving only shared facts and lightweight helpers.
- Batch 2 must preserve subprocess isolation, timeout/crash categorization, and no-throw validation result semantics currently supplied by `moc3_verify.py`.

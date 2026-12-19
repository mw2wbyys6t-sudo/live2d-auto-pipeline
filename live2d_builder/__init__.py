#!/usr/bin/env python3
"""Live2D builder pipeline: mesh generation, rigging, and Cubism 4 export.

This package provides a complete pipeline for turning layered character
artwork into Live2D Cubism 4 model packages that can be loaded into
Cubism Editor, VTube Studio, and VSeeFace.

Exports are resolved lazily: importing a lightweight submodule such as
``live2d_builder.exporter.bindings_recompile`` must not drag in OpenCV (via
``live2d_builder.pipeline`` → ``live2d_builder.mesh.generator``). The eager
imports previously made the standalone ``.moc3`` recompile CLI fail in a
minimal environment with ``ModuleNotFoundError: No module named 'cv2'``.
"""

from __future__ import annotations

import importlib
from typing import Any

__all__ = [
    "Live2DBuilder",
    "RiggingPipeline",
    "MeshGenerator",
    "UVUnwrapper",
    "BoneHierarchy",
    "DeformerHierarchy",
    "ParameterSet",
    "ExpressionBuilder",
    "PhysicsBuilder",
    "Model3Exporter",
    "TextureAtlas",
    "ModelValidator",
    "NON_LAYER_FILES",
    "ExportLayerInputs",
    "load_export_inputs",
    "load_export_layer_inputs",
    "load_layers_for_export",
]

_LAZY_ATTRS = {
    "Live2DBuilder": "live2d_builder.pipeline",
    "RiggingPipeline": "live2d_builder.pipeline",
    "MeshGenerator": "live2d_builder.mesh.generator",
    "UVUnwrapper": "live2d_builder.mesh.uv_unwrapper",
    "BoneHierarchy": "live2d_builder.bones.deformers",
    "DeformerHierarchy": "live2d_builder.bones.deformers",
    "ParameterSet": "live2d_builder.blendshapes.parameters",
    "ExpressionBuilder": "live2d_builder.blendshapes.expressions",
    "PhysicsBuilder": "live2d_builder.physics.config",
    "Model3Exporter": "live2d_builder.exporter.model3_exporter",
    "TextureAtlas": "live2d_builder.exporter.texture_atlas",
    "ModelValidator": "live2d_builder.validator.model_validator",
    "NON_LAYER_FILES": "live2d_builder.layer_loader",
    "ExportLayerInputs": "live2d_builder.layer_loader",
    "load_export_inputs": "live2d_builder.layer_loader",
    "load_export_layer_inputs": "live2d_builder.layer_loader",
    "load_layers_for_export": "live2d_builder.layer_loader",
}


def __getattr__(name: str) -> Any:
    module_name = _LAZY_ATTRS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

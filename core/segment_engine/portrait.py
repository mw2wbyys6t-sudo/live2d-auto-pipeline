"""Explicit local portrait option, independent of custom-model inference."""
from .semantic import SemanticSegmenter


def split_portrait(image, output_dir, detail="high"):
    return SemanticSegmenter(device="cpu", model_type="isnet").layer(image, str(output_dir), portrait_detail=detail)

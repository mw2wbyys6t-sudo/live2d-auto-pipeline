#!/usr/bin/env python3
"""
Pygmalion Studio v0.10.0 - Core Package

Character creation, segmentation, rigging and runtime integration.
Feature readiness is documented separately in docs/audit.
"""

from core.optional_runtime import activate

activate("common")
from core.version import __version__, FULL_VERSION_STRING

__all__ = ["__version__", "FULL_VERSION_STRING"]

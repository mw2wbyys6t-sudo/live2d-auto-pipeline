#!/usr/bin/env python3
"""Pygmalion Studio - Version information (single source of truth)"""

__version__ = "0.10.13"
__version_info__ = (0, 10, 13)
__release_date__ = "2026-12-29"
__codename__ = "Native Tracking & Quality Gate"

VERSION = __version__
VERSION_STRING = f"v{__version__}"
FULL_VERSION_STRING = f"Pygmalion Studio v{__version__} ({__codename__}, {__release_date__})"


def get_version() -> str:
    return __version__


def get_version_string() -> str:
    return FULL_VERSION_STRING


if __name__ == "__main__":
    print(FULL_VERSION_STRING)

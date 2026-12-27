"""Fail-closed verification for the checked-in Cubism Core runtime evidence."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


DEFAULT_MODELS = {
    "Nova": "output/study6/runtime-verify-special/Nova.json",
    "Flint": "output/study6/runtime-verify-special/Flint.json",
    "Iris": "output/study6/runtime-verify-special/Iris-p9.json",
}


def verify(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    checks = payload.get("checks")
    if payload.get("runtime_verified") is not True:
        raise ValueError(f"{path}: runtime_verified is not true")
    if payload.get("verification_scope") != "local_opengl_pixels_and_controlled_parameters":
        raise ValueError(f"{path}: unexpected verification scope")
    if not isinstance(checks, list) or not checks:
        raise ValueError(f"{path}: no parameter checks")
    declared = [item for item in checks if item.get("driven") is True]
    failed = [item.get("parameter", "?") for item in declared if item.get("passed") is not True]
    if failed:
        raise ValueError(f"{path}: failed parameters {failed}")
    if any(item.get("changed_pixels", 0) <= 0 for item in declared):
        raise ValueError(f"{path}: a passed parameter has no changed pixels")
    return {
        "path": path.as_posix(),
        "parameters": len(declared),
        "undeclared": len(checks) - len(declared),
        "runtime_verified": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    results = []
    for name, relative in DEFAULT_MODELS.items():
        path = args.root / relative
        if not path.is_file():
            raise SystemExit(f"missing evidence for {name}: {path}")
        result = verify(path)
        result["model"] = name
        results.append(result)
    print(json.dumps({"models": results, "count": len(results)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

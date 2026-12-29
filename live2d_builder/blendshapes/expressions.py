#!/usr/bin/env python3
"""Expression generation for Live2D Cubism 4 models.

Produces ``exp3.json`` files (Cubism expression format) for 28 standard
facial expressions covering smile, angry, sad, surprised, crying, winks,
vowel mouth shapes, and more.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.logger import get_logger

log = get_logger("rigging.expressions")


# 28 standard expressions mapping name -> parameter overrides.
# Each entry is {param_id: value}. Values are clamped by ParameterSet.
STANDARD_EXPRESSIONS: Dict[str, Dict[str, float]] = {
    "neutral": {
        "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
        "ParamMouthForm": 0.0, "ParamMouthOpenY": 0.0,
        "ParamBrowLY": 0.0, "ParamBrowRY": 0.0,
        "ParamCheek": 0.0, "ParamTears": 0.0,
    },
    "smile": {
        "ParamMouthForm": 1.0, "ParamMouthOpenY": 0.2,
        "ParamEyeLOpen": 0.9, "ParamEyeROpen": 0.9,
        "ParamCheek": 0.6,
    },
    "happy": {
        "ParamMouthForm": 1.0, "ParamMouthOpenY": 0.5,
        "ParamEyeLOpen": 0.7, "ParamEyeROpen": 0.7,
        "ParamBrowLY": 0.3, "ParamBrowRY": 0.3,
        "ParamCheek": 0.8,
    },
    "angry": {
        "ParamBrowLY": -0.8, "ParamBrowRY": -0.8,
        "ParamBrowLAngle": -0.7, "ParamBrowRAngle": -0.7,
        "ParamMouthForm": -0.8, "ParamMouthOpenY": 0.1,
        "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
    },
    "sad": {
        "ParamBrowLY": -0.5, "ParamBrowRY": -0.5,
        "ParamBrowLAngle": 0.6, "ParamBrowRAngle": 0.6,
        "ParamMouthForm": -0.5, "ParamMouthOpenY": 0.1,
        "ParamEyeLOpen": 0.7, "ParamEyeROpen": 0.7,
    },
    "surprised": {
        "ParamMouthOpenY": 0.8, "ParamMouthForm": 0.0,
        "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
        "ParamBrowLY": 0.8, "ParamBrowRY": 0.8,
    },
    "crying": {
        "ParamTears": 1.0,
        "ParamEyeLOpen": 0.3, "ParamEyeROpen": 0.3,
        "ParamBrowLY": -0.6, "ParamBrowRY": -0.6,
        "ParamBrowLAngle": 0.7, "ParamBrowRAngle": 0.7,
        "ParamMouthForm": -0.7, "ParamMouthOpenY": 0.3,
    },
    "shy": {
        "ParamCheek": 1.0,
        "ParamEyeLOpen": 0.6, "ParamEyeROpen": 0.6,
        "ParamBrowLY": 0.2, "ParamBrowRY": 0.2,
        "ParamMouthForm": 0.3, "ParamMouthOpenY": 0.0,
    },
    "sleepy": {
        "ParamEyeLOpen": 0.2, "ParamEyeROpen": 0.2,
        "ParamBrowLY": -0.3, "ParamBrowRY": -0.3,
        "ParamMouthOpenY": 0.1, "ParamMouthForm": -0.2,
    },
    "confused": {
        "ParamBrowLAngle": 0.5, "ParamBrowRAngle": -0.5,
        "ParamBrowLY": 0.3, "ParamBrowRY": -0.3,
        "ParamMouthForm": -0.3, "ParamMouthOpenY": 0.2,
        "ParamEyeLOpen": 0.8, "ParamEyeROpen": 0.9,
    },
    "determined": {
        "ParamBrowLY": -0.5, "ParamBrowRY": -0.5,
        "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
        "ParamMouthForm": -0.3, "ParamMouthOpenY": 0.0,
    },
    "embarrassed": {
        "ParamCheek": 1.0,
        "ParamEyeLOpen": 0.5, "ParamEyeROpen": 0.8,
        "ParamBrowLY": 0.4, "ParamBrowRY": 0.2,
        "ParamMouthForm": -0.2, "ParamMouthOpenY": 0.3,
    },
    "excited": {
        "ParamMouthOpenY": 0.9, "ParamMouthForm": 0.5,
        "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
        "ParamBrowLY": 0.6, "ParamBrowRY": 0.6,
    },
    "blink": {
        "ParamEyeLOpen": 0.0, "ParamEyeROpen": 0.0,
    },
    "wink_left": {
        "ParamEyeLOpen": 0.0, "ParamEyeROpen": 1.0,
        "ParamMouthForm": 0.5,
    },
    "wink_right": {
        "ParamEyeLOpen": 1.0, "ParamEyeROpen": 0.0,
        "ParamMouthForm": 0.5,
    },
    "wink_left_smile": {
        "ParamEyeLOpen": 0.0, "ParamEyeROpen": 0.9,
        "ParamMouthForm": 1.0, "ParamCheek": 0.5,
    },
    "wink_right_smile": {
        "ParamEyeLOpen": 0.9, "ParamEyeROpen": 0.0,
        "ParamMouthForm": 1.0, "ParamCheek": 0.5,
    },
    "vowel_a": {
        "ParamMouthOpenY": 1.0, "ParamMouthForm": 0.0,
    },
    "vowel_i": {
        "ParamMouthOpenY": 0.2, "ParamMouthForm": 1.0,
    },
    "vowel_u": {
        "ParamMouthOpenY": 0.3, "ParamMouthForm": -0.5,
    },
    "vowel_e": {
        "ParamMouthOpenY": 0.5, "ParamMouthForm": 0.5,
    },
    "vowel_o": {
        "ParamMouthOpenY": 0.8, "ParamMouthForm": -0.8,
    },
    "serious": {
        "ParamBrowLY": -0.3, "ParamBrowRY": -0.3,
        "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
        "ParamMouthForm": -0.2,
    },
    "annoyed": {
        "ParamBrowLY": -0.5, "ParamBrowRY": -0.2,
        "ParamBrowLAngle": -0.4, "ParamBrowRAngle": -0.2,
        "ParamMouthForm": -0.5, "ParamEyeROpen": 0.7,
    },
    "scared": {
        "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
        "ParamBrowLY": 0.9, "ParamBrowRY": 0.9,
        "ParamMouthOpenY": 0.6, "ParamMouthForm": -0.3,
    },
    "love": {
        "ParamCheek": 1.0, "ParamMouthForm": 1.0,
        "ParamEyeLOpen": 0.5, "ParamEyeROpen": 0.5,
        "ParamBrowLY": 0.3, "ParamBrowRY": 0.3,
    },
    "smug": {
        "ParamMouthForm": 0.6, "ParamEyeLOpen": 0.6,
        "ParamEyeROpen": 0.8, "ParamBrowLAngle": -0.3,
        "ParamBrowRAngle": 0.2,
    },
}


class ExpressionBuilder:
    """Build and export Live2D Cubism expression files.

    Each expression maps to an ``exp3.json`` file containing a list of
    parameter targets with blend mode and value.
    """

    FADE_IN_TIME: float = 0.5
    FADE_OUT_TIME: float = 0.5

    def __init__(self, fade_in: float = 0.5, fade_out: float = 0.5) -> None:
        self.fade_in = fade_in
        self.fade_out = fade_out
        self._expressions: Dict[str, Dict[str, float]] = dict(STANDARD_EXPRESSIONS)

    # ------------------------------------------------------------------
    # Building
    # ------------------------------------------------------------------

    def build_expression(
        self,
        name: str,
        overrides: Optional[Dict[str, float]] = None,
        fade_in: Optional[float] = None,
        fade_out: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Generate a single expression dict in exp3.json format.

        If ``name`` is one of the 28 standard expressions its base values
        are used and ``overrides`` are merged on top.  Custom names get
        only the override parameters.

        Args:
            name:     Expression name.
            overrides: Parameter values to set/override.
            fade_in:  Fade-in time in seconds (default: instance value).
            fade_out: Fade-out time in seconds.

        Returns:
            dict ready for JSON serialisation as ``<name>.exp3.json``.
        """
        base = dict(self._expressions.get(name, {}))
        if overrides:
            base.update(overrides)

        _OVERWRITE_PARAMS = frozenset({
            "ParamEyeLOpen",
            "ParamEyeROpen",
        })
        parameters: List[Dict[str, Any]] = []
        for pid, val in base.items():
            blend = "Overwrite" if pid in _OVERWRITE_PARAMS else "Add"
            parameters.append({
                "Id": pid,
                "Value": float(val),
                "Blend": blend,
            })

        return {
            "Type": "Live2D Expression",
            "FadeInTime": fade_in if fade_in is not None else self.fade_in,
            "FadeOutTime": fade_out if fade_out is not None else self.fade_out,
            "Parameters": parameters,
        }

    def build_all(self) -> List[Dict[str, Any]]:
        """Generate all 28 standard expressions.

        Returns:
            Sorted list of dicts with keys ``name``, ``file``, ``data``.
            ``file`` is the relative path used inside model3.json.
        """
        results: List[Dict[str, Any]] = []
        for name in sorted(self._expressions.keys()):
            data = self.build_expression(name)
            results.append({
                "name": name,
                "file": f"expressions/{name}.exp3.json",
                "data": data,
            })
        log.info(f"Built {len(results)} expressions")
        return results

    def add_expression(self, name: str, params: Dict[str, float]) -> None:
        """Register or replace a custom expression."""
        self._expressions[name] = dict(params)

    def get_expression_names(self) -> List[str]:
        """Return sorted list of available expression names."""
        return sorted(self._expressions.keys())

    def export_to_directory(self, output_dir: str) -> List[Dict[str, str]]:
        """Write all expression files to ``output_dir/expressions/``.

        Returns:
            List of {"Name": ..., "File": ...} entries for model3.json.
        """
        import json
        from pathlib import Path

        out = Path(output_dir)
        expr_dir = out / "expressions"
        expr_dir.mkdir(parents=True, exist_ok=True)

        manifest: List[Dict[str, str]] = []
        for entry in self.build_all():
            path = expr_dir / f"{entry['name']}.exp3.json"
            path.write_text(
                json.dumps(entry["data"], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            manifest.append({"Name": entry["name"], "File": entry["file"]})

        log.info(f"Exported {len(manifest)} expressions to {expr_dir}")
        return manifest

    def build_atomic_pack(
        self,
        fade_in: float = 0.25,
        fade_out: float = 0.25,
    ) -> List[Dict[str, Any]]:
        """Build commercial atomic mutually-exclusive expression switches for ``Exp3/``.

        Each switch cleanly clears conflicting facial parameters within its
        mutual-exclusion group and uses ``Overwrite`` for absolute eye/effect
        states so toggles never leave stuck blush, tears, or open eyelids.
        """
        overwrite_ids = frozenset({
            "ParamEyeLOpen",
            "ParamEyeROpen",
            "ParamEyeLSmile",
            "ParamEyeRSmile",
            "ParamCheek",
            "ParamTears",
        })
        pack: List[Dict[str, Any]] = []
        for spec in ATOMIC_EXPRESSION_SWITCHES:
            params: List[Dict[str, Any]] = []
            for pid, val in spec["params"].items():
                blend = "Overwrite" if pid in overwrite_ids else "Add"
                params.append({
                    "Id": pid,
                    "Value": float(val),
                    "Blend": blend,
                })
            data = {
                "Type": "Live2D Expression",
                "FadeInTime": float(spec.get("fade_in", fade_in)),
                "FadeOutTime": float(spec.get("fade_out", fade_out)),
                "Parameters": params,
            }
            pack.append({
                "id": spec["id"],
                "name": spec["name"],
                "display_name_cn": spec["display_name_cn"],
                "mutex_group": spec["mutex_group"],
                "file": f"Exp3/{spec['id']}.exp3.json",
                "data": data,
            })
        return pack

    def export_commercial_pack(
        self,
        output_dir: str,
        fade_in: float = 0.25,
        fade_out: float = 0.25,
    ) -> Dict[str, Any]:
        """Write atomic ``Exp3/*.exp3.json`` files and ``Exp3/manifest.json``."""
        import json
        from pathlib import Path

        out = Path(output_dir)
        exp_dir = out / "Exp3"
        exp_dir.mkdir(parents=True, exist_ok=True)
        pack = self.build_atomic_pack(fade_in=fade_in, fade_out=fade_out)

        entries: List[Dict[str, Any]] = []
        mutex_map: Dict[str, List[str]] = {}
        for item in pack:
            fpath = exp_dir / f"{item['id']}.exp3.json"
            fpath.write_text(
                json.dumps(item["data"], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            mutex_map.setdefault(item["mutex_group"], []).append(item["id"])
            entries.append({
                "id": item["id"],
                "name": item["name"],
                "display_name_cn": item["display_name_cn"],
                "mutex_group": item["mutex_group"],
                "file": item["file"],
                "parameter_count": len(item["data"]["Parameters"]),
            })

        manifest = {
            "schema_version": 1,
            "standard_profile": "vts_atomic_exp3_pack_v1",
            "count": len(entries),
            "mutex_groups": mutex_map,
            "expressions": entries,
        }
        manifest_path = exp_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        log.info(f"Exported {len(entries)} atomic Exp3 switches to {exp_dir}")
        return manifest


# Clean-room commercial atomic expression switch definitions with explicit mutual exclusion.
EXPRESSION_MUTEX_GROUPS: Dict[str, Tuple[str, ...]] = {
    "mood": (
        "smile", "happy", "angry", "sad", "surprised",
        "crying", "shy", "sleepy", "smug", "love", "scared",
    ),
    "eye_override": ("blink", "wink_left", "wink_right"),
    "effect_cheek": ("cheek_blush",),
    "effect_tears": ("tears_on",),
}

ATOMIC_EXPRESSION_SWITCHES: Tuple[Dict[str, Any], ...] = (
    {
        "id": "smile",
        "name": "Smile",
        "display_name_cn": "微笑",
        "mutex_group": "mood",
        "params": {
            "ParamMouthForm": 1.0, "ParamMouthOpenY": 0.15,
            "ParamEyeLOpen": 0.92, "ParamEyeROpen": 0.92,
            "ParamBrowLY": 0.15, "ParamBrowRY": 0.15,
            "ParamCheek": 0.45, "ParamTears": 0.0,
        },
    },
    {
        "id": "happy",
        "name": "Happy",
        "display_name_cn": "开心",
        "mutex_group": "mood",
        "params": {
            "ParamMouthForm": 1.0, "ParamMouthOpenY": 0.55,
            "ParamEyeLOpen": 0.72, "ParamEyeROpen": 0.72,
            "ParamBrowLY": 0.35, "ParamBrowRY": 0.35,
            "ParamCheek": 0.80, "ParamTears": 0.0,
        },
    },
    {
        "id": "angry",
        "name": "Angry",
        "display_name_cn": "生气",
        "mutex_group": "mood",
        "params": {
            "ParamBrowLY": -0.80, "ParamBrowRY": -0.80,
            "ParamBrowLAngle": -0.75, "ParamBrowRAngle": -0.75,
            "ParamMouthForm": -0.85, "ParamMouthOpenY": 0.12,
            "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
            "ParamCheek": 0.0, "ParamTears": 0.0,
        },
    },
    {
        "id": "sad",
        "name": "Sad",
        "display_name_cn": "委屈/难过",
        "mutex_group": "mood",
        "params": {
            "ParamBrowLY": -0.55, "ParamBrowRY": -0.55,
            "ParamBrowLAngle": 0.65, "ParamBrowRAngle": 0.65,
            "ParamMouthForm": -0.55, "ParamMouthOpenY": 0.10,
            "ParamEyeLOpen": 0.72, "ParamEyeROpen": 0.72,
            "ParamCheek": 0.0, "ParamTears": 0.25,
        },
    },
    {
        "id": "surprised",
        "name": "Surprised",
        "display_name_cn": "惊讶",
        "mutex_group": "mood",
        "params": {
            "ParamMouthOpenY": 0.82, "ParamMouthForm": -0.15,
            "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
            "ParamBrowLY": 0.85, "ParamBrowRY": 0.85,
            "ParamCheek": 0.0, "ParamTears": 0.0,
        },
    },
    {
        "id": "crying",
        "name": "Crying",
        "display_name_cn": "流泪",
        "mutex_group": "mood",
        "params": {
            "ParamTears": 1.0, "ParamCheek": 0.35,
            "ParamEyeLOpen": 0.35, "ParamEyeROpen": 0.35,
            "ParamBrowLY": -0.60, "ParamBrowRY": -0.60,
            "ParamBrowLAngle": 0.75, "ParamBrowRAngle": 0.75,
            "ParamMouthForm": -0.70, "ParamMouthOpenY": 0.32,
        },
    },
    {
        "id": "shy",
        "name": "Shy",
        "display_name_cn": "害羞",
        "mutex_group": "mood",
        "params": {
            "ParamCheek": 1.0, "ParamTears": 0.0,
            "ParamEyeLOpen": 0.65, "ParamEyeROpen": 0.65,
            "ParamBrowLY": 0.22, "ParamBrowRY": 0.22,
            "ParamMouthForm": 0.35, "ParamMouthOpenY": 0.0,
        },
    },
    {
        "id": "sleepy",
        "name": "Sleepy",
        "display_name_cn": "困倦",
        "mutex_group": "mood",
        "params": {
            "ParamEyeLOpen": 0.22, "ParamEyeROpen": 0.22,
            "ParamBrowLY": -0.30, "ParamBrowRY": -0.30,
            "ParamMouthOpenY": 0.12, "ParamMouthForm": -0.20,
            "ParamCheek": 0.0, "ParamTears": 0.0,
        },
    },
    {
        "id": "smug",
        "name": "Smug",
        "display_name_cn": "得意",
        "mutex_group": "mood",
        "params": {
            "ParamMouthForm": 0.65, "ParamMouthOpenY": 0.05,
            "ParamEyeLOpen": 0.60, "ParamEyeROpen": 0.82,
            "ParamBrowLAngle": -0.35, "ParamBrowRAngle": 0.25,
            "ParamCheek": 0.15, "ParamTears": 0.0,
        },
    },
    {
        "id": "love",
        "name": "Love",
        "display_name_cn": "心动",
        "mutex_group": "mood",
        "params": {
            "ParamCheek": 1.0, "ParamTears": 0.0,
            "ParamMouthForm": 1.0, "ParamMouthOpenY": 0.25,
            "ParamEyeLOpen": 0.58, "ParamEyeROpen": 0.58,
            "ParamBrowLY": 0.32, "ParamBrowRY": 0.32,
        },
    },
    {
        "id": "scared",
        "name": "Scared",
        "display_name_cn": "害怕",
        "mutex_group": "mood",
        "params": {
            "ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0,
            "ParamBrowLY": 0.90, "ParamBrowRY": 0.90,
            "ParamBrowLAngle": 0.55, "ParamBrowRAngle": 0.55,
            "ParamMouthOpenY": 0.60, "ParamMouthForm": -0.35,
            "ParamCheek": 0.0, "ParamTears": 0.30,
        },
    },
    {
        "id": "blink",
        "name": "EyesClosed",
        "display_name_cn": "闭眼",
        "mutex_group": "eye_override",
        "fade_in": 0.12,
        "fade_out": 0.18,
        "params": {"ParamEyeLOpen": 0.0, "ParamEyeROpen": 0.0},
    },
    {
        "id": "wink_left",
        "name": "WinkLeft",
        "display_name_cn": "左眼眨眼",
        "mutex_group": "eye_override",
        "fade_in": 0.15,
        "fade_out": 0.18,
        "params": {"ParamEyeLOpen": 0.0, "ParamEyeROpen": 1.0, "ParamMouthForm": 0.55},
    },
    {
        "id": "wink_right",
        "name": "WinkRight",
        "display_name_cn": "右眼眨眼",
        "mutex_group": "eye_override",
        "fade_in": 0.15,
        "fade_out": 0.18,
        "params": {"ParamEyeLOpen": 1.0, "ParamEyeROpen": 0.0, "ParamMouthForm": 0.55},
    },
    {
        "id": "cheek_blush",
        "name": "BlushToggle",
        "display_name_cn": "脸红开关",
        "mutex_group": "effect_cheek",
        "params": {"ParamCheek": 1.0},
    },
    {
        "id": "tears_on",
        "name": "TearsToggle",
        "display_name_cn": "眼泪开关",
        "mutex_group": "effect_tears",
        "params": {"ParamTears": 1.0},
    },
)

"""装配清理规则的隔离回归测试：不得删掉库自身的私有模块。"""
import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location(
    "bundle", Path(__file__).with_name("build_desktop_bundle.py"))
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


class PruneReleaseTreeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="bundle-prune-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        return path

    def test_license_package_keeps_source_but_drops_interpreter_cache(self):
        source = self.write("python/packaging/licenses/_spdx.py")
        cache = self.write("python/packaging/licenses/__pycache__/_spdx.cpython-314.pyc")
        bundle.prune_bytecode(self.root)
        self.assertTrue(source.exists())
        self.assertFalse(cache.exists())

    def test_required_inductor_operator_survives_pruning(self):
        runtime = self.write("python/Lib/diffusion-packages/torch/_inductor/test_operators.py")
        unrelated = self.write("app/core/test_operators.py")
        bundle.prune_release_tree(self.root)
        self.assertTrue(runtime.exists())
        self.assertFalse(unrelated.exists())

    def test_library_private_test_suffix_is_preserved(self):
        # scipy.stats._page_trend_test 是 sklearn 运行时依赖，不能当测试文件删。
        kept = self.write("scipy/stats/_page_trend_test.py")
        bundle.prune_release_tree(self.root)
        self.assertTrue(kept.is_file(), "误删库私有模块")

    def test_standard_test_modules_are_removed(self):
        removed = self.write("pkg/test_widget.py")
        bundle.prune_release_tree(self.root)
        self.assertFalse(removed.exists(), "未清理 test_ 前缀的测试模块")

    def test_offline_resolution_preserves_cached_wheels(self):
        wheel = self.write("wheels/example.whl")
        req = self.write("requirements.txt")
        bundle.download_wheels(req, wheel.parent, offline=True)
        self.assertEqual(wheel.read_bytes(), b"x")

    def test_test_directories_are_removed(self):
        self.write("pkg/tests/test_api.py")
        self.write("pkg/tests/helpers.py")
        bundle.prune_release_tree(self.root)
        self.assertFalse((self.root / "pkg/tests").exists(), "未清理测试目录")

    def test_dist_info_is_protected(self):
        kept = self.write("demo-1.0.dist-info/test_entry.py")
        bundle.prune_release_tree(self.root)
        self.assertTrue(kept.is_file(), "误删分发元数据")

    def test_bytecode_cache_is_removed(self):
        self.write("pkg/__pycache__/mod.cpython-312.pyc")
        bundle.prune_release_tree(self.root)
        self.assertFalse((self.root / "pkg/__pycache__").exists(), "未清理字节码缓存")

    def test_site_packages_development_files_are_removed_but_license_kept(self):
        self.write("python/Lib/site-packages/pygame/docs/generated/c_api.html")
        self.write("python/Lib/site-packages/pygame/docs/generated/LGPL.txt")
        self.write("python/Lib/site-packages/pygame/examples/demo.py")
        self.write("python/Lib/site-packages/numpy/typing.pyi")
        self.write("python/Lib/site-packages/numpy/core.lib")
        self.write("python/Lib/site-packages/scipy/_lib/test_internal.h")
        self.write("python/Lib/site-packages/absl/testing/absltest.py")
        self.write("app/prompts/qa.md")
        bundle.prune_release_tree(self.root)
        for removed in (
            "python/Lib/site-packages/pygame/docs/generated/c_api.html",
            "python/Lib/site-packages/pygame/examples/demo.py",
            "python/Lib/site-packages/numpy/typing.pyi",
            "python/Lib/site-packages/numpy/core.lib",
            "python/Lib/site-packages/scipy/_lib/test_internal.h",
            "python/Lib/site-packages/absl/testing/absltest.py",
        ):
            self.assertFalse((self.root / removed).exists(), f"未清理非运行文件 {removed}")
        self.assertTrue((self.root / "python/Lib/site-packages/pygame/docs/generated/LGPL.txt").is_file(),
                        "许可证文本必须保留")
        self.assertTrue((self.root / "app/prompts/qa.md").is_file(),
                        "应用模板/提示词不能按 site-packages 规则误删")

    def test_default_release_models_exclude_optional_heavy_models(self):
        from scripts.release_policy import MODEL_HASHES, OPTIONAL_MODEL_HASHES
        for required in ("face_detection_yunet_2023mar.onnx", "face_landmarker.task",
                         "rembg/isnet-anime.onnx"):
            self.assertIn(required, MODEL_HASHES)
        for optional in ("lama.onnx", "schp.onnx", "sam2/vision_encoder_quantized.onnx"):
            self.assertIn(optional, OPTIONAL_MODEL_HASHES)
            self.assertNotIn(optional, MODEL_HASHES)

    def test_pinned_resource_copy_verifies_content(self):
        source = self.write("source/weights.onnx")
        target = self.root / "models/sam2/weights.onnx"
        digest = bundle.sha256_file(source)
        record = {}
        bundle.copy_pinned_resource(source, target, digest, record)
        self.assertEqual(target.read_bytes(), source.read_bytes())
        self.assertEqual(record, {"sam2/weights.onnx": digest})

    def test_pinned_resource_rejection_preserves_source_and_destination(self):
        source = self.write("source/weights.onnx")
        target = self.write("models/sam2/weights.onnx")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            bundle.copy_pinned_resource(source, target, "0" * 64, {})
        self.assertEqual(source.read_bytes(), b"x")
        self.assertEqual(target.read_bytes(), b"x")

    def test_default_build_copies_pose_model_from_offline_cache(self):
        from scripts.release_policy import MODEL_HASHES
        source = self.write("cache/pose_landmarker.task")
        target = self.root / "release/models"
        expected = bundle.sha256_file(source)
        record = {}
        with patch.object(bundle, "ROOT", self.root / "repo"), patch.dict(
                MODEL_HASHES, {"pose_landmarker.task": expected}):
            bundle.copy_pose_resource(target, source.parent, True, record)
        self.assertEqual((target / "pose_landmarker.task").read_bytes(), b"x")
        self.assertEqual(record, {"models/pose_landmarker.task": expected})

    def test_pose_model_override_is_checked_and_never_downloaded(self):
        from scripts.release_policy import MODEL_HASHES
        source = self.write("input/pose.task")
        target = self.root / "release/models"
        with patch.object(bundle, "download", side_effect=AssertionError("unexpected download")), patch.dict(
                MODEL_HASHES, {"pose_landmarker.task": bundle.sha256_file(source)}):
            bundle.copy_pose_resource(target, self.root / "cache", True, {}, source)
        self.assertEqual((target / "pose_landmarker.task").read_bytes(), source.read_bytes())
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            bundle.copy_pose_resource(target, self.root / "cache", True, {}, source)
        self.assertEqual(source.read_bytes(), b"x")
        self.assertEqual((target / "pose_landmarker.task").read_bytes(), b"x")

    def test_copy_ignore_preserves_required_inductor_operator(self):
        source = self.write("python/Lib/diffusion-packages/torch/_inductor/test_operators.py")
        excluded = bundle.release_copy_ignore(str(source.parent), [source.name])
        self.assertNotIn(source.name, excluded)

    def test_anime_body_without_sd15_requires_full_runtime_in_smoke(self):
        self.write("bundle/python/python.exe")
        (self.root / "bundle/models/anime-body").mkdir(parents=True)
        results = {name: "ok" for name in bundle.SMOKE_REQUIRED + bundle.SMOKE_OPTIONAL}
        results.update({name: "ok" for name in (
            "torch", "torchvision", "diffusers", "transformers", "accelerate",
            "safetensors", "OpenGL.GL", "live2d.v3", "mediapipe.tasks.python.vision")})
        results["__ORT_PROVIDERS__"] = ["DmlExecutionProvider", "CPUExecutionProvider"]
        response = SimpleNamespace(stdout="__SMOKE__" + json.dumps(results), stderr="", returncode=0)
        with patch.object(bundle.platform, "system", return_value="Windows"), patch.object(
                bundle.subprocess, "run", return_value=response) as run:
            bundle.smoke_test(self.root / "bundle")
        code = run.call_args.args[0][-1]
        self.assertIn("activate('diffusion')", code)
        self.assertIn('"torch"', code)
        self.assertNotIn("LIVE2D_DIFFUSION_PACKAGES", run.call_args.kwargs["env"])

    def test_sam_resources_copy_only_the_approved_inventory(self):
        from scripts.release_policy import SAM2_RESOURCE_HASHES
        hashes = {}
        for name in SAM2_RESOURCE_HASHES:
            hashes[name] = bundle.sha256_file(self.write("models/sam2/" + name))
        private = self.write("models/sam2/private-experiment.onnx")
        target = self.root / "release/models"
        with patch.object(bundle, "ROOT", self.root), patch.dict(SAM2_RESOURCE_HASHES, hashes, clear=True):
            bundle.copy_sam2_resources(target, self.root / "cache", True, {})
        self.assertEqual({p.name for p in (target / "sam2").iterdir()}, set(hashes))
        self.assertTrue(private.is_file())

    def test_cli_parser_has_no_duplicate_options_and_accepts_cpp_dll(self):
        parser = bundle.build_parser()
        args = parser.parse_args([
            "--pose-landmarker", str(self.root / "pose.task"),
            "--cpp-core-dll", str(self.root / "pygmalion_core.dll"),
        ])
        self.assertEqual(args.pose_landmarker, self.root / "pose.task")
        self.assertEqual(args.cpp_core_dll, self.root / "pygmalion_core.dll")

    def test_cpp_core_dll_copied_only_for_valid_pe_dll(self):
        record = {}
        bad = self.root / "fake.dll"
        bad.write_bytes(b"not-a-pe")
        with self.assertRaises(ValueError):
            bundle.copy_cpp_core_dll(bad, self.root / "out_bad", record)
        self.assertTrue(bad.is_file(), "拒绝的源文件不得被删除")
        self.assertFalse((self.root / "out_bad" / "pygmalion_core.dll").exists())

        with self.assertRaises(ValueError):
            bundle.copy_cpp_core_dll(self.root / "missing.dll", self.root / "out_missing", record)

        good = self.root / "pygmalion_core.dll"
        good.write_bytes(b"MZ" + b"\x00" * 128)
        bundle_root = self.root / "bundle"
        bundle_root.mkdir()
        bundle.copy_cpp_core_dll(good, bundle_root, record)
        self.assertEqual((bundle_root / "pygmalion_core.dll").read_bytes(), b"MZ" + b"\x00" * 128)
        self.assertIn("pygmalion_core.dll", record)

        from scripts.release_policy import audit_release
        report = audit_release(bundle_root, model_hashes={}, require_models=False)
        self.assertEqual(report["status"], "passed")

    def test_real_source_tree_prunes_cpp_sources_and_passes_release_audit(self):
        from scripts.release_policy import audit_release
        real_root = Path(bundle.__file__).resolve().parent.parent
        release_root = self.root / "real_bundle"
        with patch.object(bundle, "ROOT", real_root):
            bundle.copy_app_tree(release_root / "app")
        bundle.prune_release_tree(release_root)
        bundle.prune_bytecode(release_root)
        self.assertTrue((release_root / "app/core/cpp_core/bridge.py").is_file())
        self.assertFalse((release_root / "app/core/cpp_core/CMakeLists.txt").exists())
        self.assertFalse((release_root / "app/core/cpp_core/src").exists())
        self.assertFalse((release_root / "app/core/cpp_core/include").exists())
        self.assertFalse((release_root / "app/core/cpp_core/third_party").exists())
        report = audit_release(release_root, model_hashes={}, require_models=False)
        self.assertEqual(report["status"], "passed")

    def test_copy_app_tree_copies_nested_scripts_and_passes_audit(self):
        from scripts.release_policy import audit_release
        src_root = self.root / "repo"
        for d in bundle.APP_DIRS:
            (src_root / d).mkdir(parents=True, exist_ok=True)
            if d == "prompts":
                (src_root / d / "qa.md").write_text("# ok\n", encoding="utf-8")
            elif d == "templates":
                (src_root / d / "export_rules.md").write_text("# ok\n", encoding="utf-8")
            else:
                (src_root / d / "mod.py").write_text("# ok\n", encoding="utf-8")
        for f in bundle.APP_FILES:
            p = src_root / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# ok\n", encoding="utf-8")
        release_root = self.root / "bundle"
        with patch.object(bundle, "ROOT", src_root):
            bundle.copy_app_tree(release_root / "app")
        for required in (
            "scripts/studio_voice.py",
            "scripts/studio_segment_52.py",
            "scripts/studio_build_deploy.py",
            "scripts/audit_native_motion.py",
            "scripts/studio_video_retarget.py",
            "scripts/face_video_tracker.py",
            "scripts/download_models.py",
            "scripts/windows/hashes.json",
        ):
            self.assertTrue((release_root / "app" / required).is_file(), f"missing {required}")
        report = audit_release(release_root, model_hashes={})
        self.assertEqual(report["status"], "passed")


if __name__ == "__main__":
    unittest.main()

"""装配清理规则的隔离回归测试：不得删掉库自身的私有模块。"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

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

    def test_library_private_test_suffix_is_preserved(self):
        # scipy.stats._page_trend_test 是 sklearn 运行时依赖，不能当测试文件删。
        kept = self.write("scipy/stats/_page_trend_test.py")
        bundle.prune_release_tree(self.root)
        self.assertTrue(kept.is_file(), "误删库私有模块")

    def test_standard_test_modules_are_removed(self):
        removed = self.write("pkg/test_widget.py")
        bundle.prune_release_tree(self.root)
        self.assertFalse(removed.exists(), "未清理 test_ 前缀的测试模块")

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


if __name__ == "__main__":
    unittest.main()

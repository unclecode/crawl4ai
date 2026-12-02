"""Focused regression tests for safe browser-profile uploads."""

import ast
import copy
import shutil
import sys
import tarfile
import tempfile
import unittest
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]
UPLOAD_SOURCE = REPOSITORY / "crawl4ai" / "cloud" / "cli.py"


class ShrinkLevel(str, Enum):
    AGGRESSIVE = "aggressive"


class FakeConsole:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def print(self, *values: Any, **kwargs: Any) -> None:
        del kwargs
        self.messages.append(" ".join(str(value) for value in values))


class FakeResponse:
    status_code = 200
    text = ""

    def json(self) -> dict[str, str]:
        return {"id": "profile-id"}


class FakeProfiler:
    def __init__(
        self, profile_path: Path, *, fail: bool = False, errors: bool = False
    ) -> None:
        self.profile_path = profile_path
        self.fail = fail
        self.errors = errors
        self.shrink_target: Path | None = None

    def get_profile_path(self, profile_name: str) -> str:
        assert profile_name == "selected-profile"
        return str(self.profile_path)

    def shrink(
        self, profile_name_or_path: str, level: ShrinkLevel, dry_run: bool = False
    ) -> dict[str, Any]:
        assert level is ShrinkLevel.AGGRESSIVE
        assert not dry_run
        requested_path = Path(profile_name_or_path)
        target = requested_path if requested_path.is_absolute() else self.profile_path
        self.shrink_target = target

        cache = target / "Default" / "Cache"
        if cache.exists():
            shutil.rmtree(cache)
        (target / "Default" / "shrunk.marker").write_text(
            "staged shrink", encoding="utf-8"
        )

        if self.fail:
            raise RuntimeError("synthetic shrink failure")
        return {
            "bytes_freed": 1,
            "size_after": 1,
            "errors": ["cache could not be removed"] if self.errors else [],
        }


class UploadHarness:
    def __init__(
        self, profile_path: Path, *, fail: bool = False, errors: bool = False
    ) -> None:
        self.profiler = FakeProfiler(profile_path, fail=fail, errors=errors)
        self.console = FakeConsole()
        self.uploads: list[list[str]] = []

        def post(url: str, **kwargs: Any) -> FakeResponse:
            assert url == "https://api.example.test/v1/profiles"
            file_object = kwargs["files"]["file"][1]
            with tarfile.open(fileobj=file_object, mode="r:gz") as archive:
                self.uploads.append(archive.getnames())
            return FakeResponse()

        namespace: dict[str, Any] = {
            "BrowserProfiler": lambda: self.profiler,
            "Panel": lambda *args, **kwargs: "panel",
            "Path": Path,
            "ShrinkLevel": ShrinkLevel,
            "_format_size": lambda size: f"{size} B",
            "console": self.console,
            "httpx": SimpleNamespace(post=post),
            "require_auth": lambda: ("test-key", "https://api.example.test"),
            "shutil": shutil,
            "sys": sys,
            "tarfile": tarfile,
            "tempfile": tempfile,
        }
        tree = ast.parse(
            UPLOAD_SOURCE.read_text(encoding="utf-8"), filename=str(UPLOAD_SOURCE)
        )
        function = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "upload_cmd"
        )
        function = copy.deepcopy(function)
        function.decorator_list = []
        module = ast.Module(body=[function], type_ignores=[])
        exec(compile(module, str(UPLOAD_SOURCE), "exec"), namespace)
        self.upload = namespace["upload_cmd"]

    def invoke(self) -> None:
        self.upload("selected-profile", "cloud-copy", "aggressive", False)


class TestCloudProfileUpload(unittest.TestCase):
    def make_profile(self, root: Path) -> Path:
        profile = root / "selected-profile"
        default = profile / "Default"
        (default / "Cache").mkdir(parents=True)
        (default / "Cache" / "entry").write_text("cache", encoding="utf-8")
        (default / "Preferences").write_text("{}", encoding="utf-8")
        return profile

    def test_shrink_changes_only_the_staged_copy(self) -> None:
        with tempfile.TemporaryDirectory(prefix="crawl4ai-upload-test-") as temp_root:
            profile = self.make_profile(Path(temp_root))
            harness = UploadHarness(profile)

            harness.invoke()

            self.assertTrue((profile / "Default" / "Cache" / "entry").exists())
            self.assertNotEqual(harness.profiler.shrink_target, profile)
            self.assertEqual(len(harness.uploads), 1)
            self.assertIn("Default/shrunk.marker", harness.uploads[0])
            self.assertFalse(any("Cache" in name for name in harness.uploads[0]))

    def test_shrink_exception_aborts_before_upload(self) -> None:
        with tempfile.TemporaryDirectory(prefix="crawl4ai-upload-test-") as temp_root:
            profile = self.make_profile(Path(temp_root))
            harness = UploadHarness(profile, fail=True)

            with self.assertRaises(SystemExit) as error:
                harness.invoke()

            self.assertEqual(error.exception.code, 1)
            self.assertTrue((profile / "Default" / "Cache" / "entry").exists())
            self.assertNotEqual(harness.profiler.shrink_target, profile)
            self.assertEqual(harness.uploads, [])
            self.assertFalse(harness.profiler.shrink_target.exists())

    def test_reported_shrink_errors_abort_before_upload(self) -> None:
        with tempfile.TemporaryDirectory(prefix="crawl4ai-upload-test-") as temp_root:
            profile = self.make_profile(Path(temp_root))
            harness = UploadHarness(profile, errors=True)

            with self.assertRaises(SystemExit) as error:
                harness.invoke()

            self.assertEqual(error.exception.code, 1)
            self.assertTrue((profile / "Default" / "Cache" / "entry").exists())
            self.assertEqual(harness.uploads, [])


if __name__ == "__main__":
    unittest.main()

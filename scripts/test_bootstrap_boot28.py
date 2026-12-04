#!/usr/bin/env python3
"""Focused tests for the BOOT28 cleanroom bootstrap safeguards."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


SCRIPT = Path(__file__).with_name("bootstrap-boot28-cleanroom.py")
SPEC = importlib.util.spec_from_file_location("boot28_cleanroom_bootstrap", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
bootstrap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)


def manifest(revision: str, fetch: str = "https://android.googlesource.com/") -> str:
    return f'''<?xml version="1.0"?>
<manifest>
  <remote name="aosp" fetch="{fetch}" />
  <default remote="aosp" revision="android17-release" />
  <project name="platform/build" path="build" revision="{revision}" />
</manifest>
'''


class ManifestTests(unittest.TestCase):
    def test_repository_url_normalization_removes_only_formatting_suffixes(self) -> None:
        self.assertEqual(
            bootstrap.normalize_repo_url("https://example.test/platform.git/"),
            "https://example.test/platform",
        )

    def test_repository_pinned_manifest_matches_committed_digest_and_count(self) -> None:
        project = SCRIPT.resolve().parents[1]
        path = project / "docs/BOOT28/aosp/manifests/android17-full-pinned.xml"
        count, digest = bootstrap.verify_manifest(path)
        self.assertEqual(count, 1087)
        self.assertEqual(digest, bootstrap.PINNED_MANIFEST_SHA256)

    def test_manifest_digest_and_project_count_are_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "manifest.xml"
            data = manifest("0123456789abcdef0123456789abcdef01234567")
            path.write_text(data, encoding="utf-8")
            digest = bootstrap.hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(
                bootstrap.verify_manifest(path, expected_count=1, expected_digest=digest),
                (1, digest),
            )
            with self.assertRaisesRegex(RuntimeError, "expected 2"):
                bootstrap.verify_manifest(path, expected_count=2, expected_digest=digest)
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                bootstrap.verify_manifest(path, expected_count=1, expected_digest="0" * 64)

    def test_resolved_manifest_ignores_xml_and_trailing_slash_differences(self) -> None:
        revision = "0123456789abcdef0123456789abcdef01234567"
        pinned = manifest(revision, "https://android.googlesource.com/")
        resolved = manifest(revision, "https://android.googlesource.com")
        comparison = bootstrap.verify_resolved_manifest(pinned, resolved)
        self.assertTrue(comparison["matches"])
        self.assertEqual(comparison["resolved_project_count"], 1)

    def test_relative_repo_fetch_resolves_against_manifests_origin(self) -> None:
        revision = "0123456789abcdef0123456789abcdef01234567"
        pinned = manifest(revision, "https://android.googlesource.com/")
        relative = manifest(revision, "..")
        origin = "https://android.googlesource.com/platform/manifest"
        comparison = bootstrap.verify_resolved_manifest(pinned, relative, origin)
        self.assertTrue(comparison["matches"])
        self.assertEqual(
            comparison["resolved_projects"]["build"]["url"],
            "https://android.googlesource.com/platform/build",
        )
        self.assertTrue(
            bootstrap.verify_resolved_manifest(pinned, relative, origin + "/")["matches"]
        )

    def test_relative_repo_fetch_without_origin_fails_closed(self) -> None:
        revision = "0123456789abcdef0123456789abcdef01234567"
        relative = manifest(revision, "..")
        with self.assertRaisesRegex(RuntimeError, "origin is unavailable"):
            bootstrap.project_identities(relative)

    def test_resolved_manifest_reports_actual_revision_mismatch(self) -> None:
        pinned = manifest("0123456789abcdef0123456789abcdef01234567")
        actual = manifest("1123456789abcdef0123456789abcdef01234567")
        comparison = bootstrap.compare_manifests(pinned, actual)
        self.assertFalse(comparison["matches"])
        self.assertEqual(comparison["revision_mismatches"][0]["path"], "build")
        with self.assertRaisesRegex(RuntimeError, "revision_mismatches=1"):
            bootstrap.verify_resolved_manifest(pinned, actual)


class WorkspaceSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "clean room"
        self.source = self.workspace / "android17-full"
        self.output = Path(self.temporary.name) / "build output"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def claim(self) -> None:
        bootstrap.ensure_workspace_owned(
            self.workspace, self.source, self.output, "a" * 64, 1087, "core", False
        )

    def test_first_run_claim_and_explicit_idempotent_resume(self) -> None:
        state = bootstrap.ensure_workspace_owned(
            self.workspace, self.source, self.output, "a" * 64, 1087, "core", False
        )
        self.assertFalse(state["resume"])
        with self.assertRaisesRegex(RuntimeError, "pass --resume"):
            self.claim()
        self.source.mkdir()
        (self.source / ".repo").mkdir()
        state = bootstrap.ensure_workspace_owned(
            self.workspace, self.source, self.output, "a" * 64, 1087, "core", True
        )
        self.assertTrue(state["resume"])
        with self.assertRaisesRegex(RuntimeError, "profile"):
            bootstrap.ensure_workspace_owned(
                self.workspace, self.source, self.output, "a" * 64, 1087,
                "mesa-gbm", True,
            )

    def test_resume_rejects_unowned_or_mismatched_workspace(self) -> None:
        self.source.mkdir(parents=True)
        (self.source / "README").write_text("unrelated", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "unowned nonempty"):
            self.claim()
        self.source.rename(self.workspace / "unrelated")
        self.claim()
        with self.assertRaisesRegex(RuntimeError, "ownership does not match"):
            bootstrap.ensure_workspace_owned(
                self.workspace, self.source, self.output, "b" * 64, 1087, "core", True
            )

    def test_resume_rejects_non_repo_content_even_when_marker_exists(self) -> None:
        self.claim()
        self.source.mkdir()
        (self.source / "README").write_text("not a Repo checkout", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "no Repo metadata"):
            bootstrap.ensure_workspace_owned(
                self.workspace, self.source, self.output, "a" * 64, 1087, "core", True
            )

    def test_legacy_workspace_can_be_adopted_only_after_manifest_match(self) -> None:
        self.source.mkdir(parents=True)
        repo_metadata = self.source / ".repo"
        repo_metadata.mkdir()
        revision = "0123456789abcdef0123456789abcdef01234567"
        pinned = Path(self.temporary.name) / "pinned.xml"
        pinned.write_text(manifest(revision), encoding="utf-8")
        manifests = repo_metadata / "manifests"
        manifests.mkdir()
        (manifests / "boot28.xml").write_text(manifest(revision), encoding="utf-8")
        (repo_metadata / "manifest.xml").symlink_to("manifests/boot28.xml")
        proof = bootstrap.verify_legacy_workspace_manifest(self.source, pinned)
        self.assertTrue(proof["matches"])
        state = bootstrap.ensure_workspace_owned(
            self.workspace, self.source, self.output, "a" * 64, 1, "core", True,
            allow_legacy_adoption=True,
        )
        self.assertTrue(state["resume"])
        marker = json.loads((self.workspace / bootstrap.WORKSPACE_MARKER).read_text())
        self.assertTrue(marker["adopted_legacy_workspace"])

    def test_legacy_workspace_manifest_mismatch_blocks_adoption(self) -> None:
        self.source.mkdir(parents=True)
        (self.source / ".repo").mkdir()
        pinned = Path(self.temporary.name) / "pinned.xml"
        pinned.write_text(manifest("0123456789abcdef0123456789abcdef01234567"), encoding="utf-8")
        (self.source / ".repo/manifest.xml").write_text(
            manifest("1123456789abcdef0123456789abcdef01234567"), encoding="utf-8"
        )
        with self.assertRaisesRegex(RuntimeError, "revision_mismatches=1"):
            bootstrap.verify_legacy_workspace_manifest(self.source, pinned)
        with self.assertRaisesRegex(RuntimeError, "unowned nonempty"):
            bootstrap.ensure_workspace_owned(
                self.workspace, self.source, self.output, "a" * 64, 1, "core", True
            )

    def test_manifest_origin_is_read_from_repo_manifests_git_remote(self) -> None:
        source = self.workspace / "android17-full"
        manifests = source / ".repo" / "manifests"
        manifests.mkdir(parents=True)
        bootstrap.run(["git", "init", "--quiet"], cwd=manifests)
        origin = "https://android.googlesource.com/platform/manifest"
        bootstrap.run(["git", "remote", "add", "origin", origin], cwd=manifests)
        self.assertEqual(bootstrap.get_manifest_origin(source), origin)

    def test_output_refuses_unowned_data_and_accepts_owned_output(self) -> None:
        self.output.mkdir()
        (self.output / "old-build").touch()
        with self.assertRaisesRegex(RuntimeError, "nonempty unowned"):
            bootstrap.ensure_output_owned(self.output, self.workspace, "a" * 64)
        (self.output / "old-build").unlink()
        bootstrap.ensure_output_owned(self.output, self.workspace, "a" * 64)
        bootstrap.ensure_output_owned(self.output, self.workspace, "a" * 64)
        with self.assertRaisesRegex(RuntimeError, "ownership does not match"):
            bootstrap.ensure_output_owned(self.output, self.workspace, "b" * 64)

    def test_pinned_manifest_repository_is_idempotent_and_refuses_unrelated_git(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest_path = root / "pinned.xml"
            manifest_path.write_text(
                manifest("0123456789abcdef0123456789abcdef01234567"), encoding="utf-8"
            )
            workspace = root / "workspace with spaces"
            first = bootstrap.prepare_manifest_repo(manifest_path, workspace)
            second = bootstrap.prepare_manifest_repo(manifest_path, workspace)
            self.assertEqual(first, second)
            self.assertEqual((first / "default.xml").read_bytes(), manifest_path.read_bytes())
            self.assertIn("%20", first.resolve().as_uri())

            unrelated_workspace = root / "unrelated"
            manifest_repo = unrelated_workspace / ".boot28-pinned-manifest"
            manifest_repo.mkdir(parents=True)
            bootstrap.run(["git", "init"], cwd=manifest_repo)
            with self.assertRaisesRegex(RuntimeError, "does not contain the expected manifest"):
                bootstrap.prepare_manifest_repo(manifest_path, unrelated_workspace)

    def test_source_and_output_overlap_is_rejected(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "must not overlap"):
            bootstrap.ensure_disjoint_paths(self.source, self.source / "out")
        with self.assertRaisesRegex(RuntimeError, "pinned manifest repository"):
            bootstrap.ensure_output_avoids_reserved_paths(
                self.workspace, self.workspace / ".boot28-pinned-manifest/out"
            )

    def test_source_symlink_is_rejected(self) -> None:
        self.workspace.mkdir(parents=True)
        target = Path(self.temporary.name) / "other-source"
        target.mkdir()
        self.source.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            self.claim()


class StorageTests(unittest.TestCase):
    def test_existing_source_and_output_allocations_count_toward_shared_capacity(self) -> None:
        gib = 1024 ** 3
        source = Path("/source/android17")
        output = Path("/source/out")
        with mock.patch.object(bootstrap, "filesystem_device", return_value=1), \
             mock.patch.object(bootstrap, "allocated_bytes", side_effect=[150 * gib, 100 * gib]), \
             mock.patch.object(bootstrap.shutil, "disk_usage",
                               return_value=SimpleNamespace(free=150 * gib)):
            result = bootstrap.check_storage(source, output)
        self.assertTrue(result["same_filesystem"])
        self.assertEqual(result["source_existing_allocated_bytes"], 150 * gib)
        self.assertEqual(result["output_existing_allocated_bytes"], 100 * gib)

    def test_shared_capacity_failure_is_reported(self) -> None:
        gib = 1024 ** 3
        with mock.patch.object(bootstrap, "filesystem_device", return_value=1), \
             mock.patch.object(bootstrap, "allocated_bytes", side_effect=[50 * gib, 20 * gib]), \
             mock.patch.object(bootstrap.shutil, "disk_usage",
                               return_value=SimpleNamespace(free=100 * gib)):
            with self.assertRaisesRegex(RuntimeError, "share a filesystem"):
                bootstrap.check_storage(Path("/source"), Path("/output"))

    def test_separate_filesystems_are_checked_independently(self) -> None:
        gib = 1024 ** 3
        with mock.patch.object(bootstrap, "filesystem_device", side_effect=[1, 2]), \
             mock.patch.object(bootstrap, "allocated_bytes", side_effect=[100 * gib, 50 * gib]), \
             mock.patch.object(bootstrap.shutil, "disk_usage",
                               side_effect=[SimpleNamespace(free=150 * gib),
                                            SimpleNamespace(free=100 * gib)]):
            result = bootstrap.check_storage(Path("/source"), Path("/output"))
        self.assertFalse(result["same_filesystem"])

    def test_allocated_size_deduplicates_hardlinks_and_ignores_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            original = root / "original"
            original.write_bytes(b"x" * 2048)
            os.link(original, root / "hardlink")
            try:
                (root / "symlink").symlink_to("missing-target")
            except OSError:
                self.skipTest("symlinks are unavailable on this host")
            info = original.stat()
            expected = getattr(info, "st_blocks", 0) * 512 or info.st_size
            self.assertEqual(bootstrap.allocated_bytes(root), expected)

    def test_allocations_shared_across_source_and_output_are_counted_once(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            output = root / "output"
            source.mkdir()
            output.mkdir()
            (source / "image").write_bytes(b"x" * 4096)
            os.link(source / "image", output / "image-hardlink")
            seen: set[tuple[int, int]] = set()
            source_size = bootstrap.allocated_bytes(source, seen)
            output_size = bootstrap.allocated_bytes(output, seen)
        self.assertGreater(source_size, 0)
        self.assertEqual(output_size, 0)


class PatchApplicationTests(unittest.TestCase):
    PATCH = """Subject: [PATCH] split patch

diff --git a/external/abseil-cpp/options.h b/external/abseil-cpp/options.h
index 1111111..2222222 100644
--- a/external/abseil-cpp/options.h
+++ b/external/abseil-cpp/options.h
@@ -1 +1 @@
-old-absl
+new-absl
diff --git a/external/protobuf/Android.bp b/external/protobuf/Android.bp
index 3333333..4444444 100644
--- a/external/protobuf/Android.bp
+++ b/external/protobuf/Android.bp
@@ -1 +1 @@
-old-protobuf
+new-protobuf
"""

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.source = Path(self.temporary.name) / "android17 source"
        self.absl = self.source / "external/abseil-cpp"
        self.protobuf = self.source / "external/protobuf"
        for project, target, original in (
            (self.absl, "options.h", "old-absl\n"),
            (self.protobuf, "Android.bp", "old-protobuf\n"),
        ):
            (project / ".git").mkdir(parents=True)
            (project / target).write_text(original, encoding="utf-8")
        self.patch = Path(self.temporary.name) / "0011.patch"
        self.patch.write_text(self.PATCH, encoding="utf-8")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_multi_project_patch_is_split_and_idempotent(self) -> None:
        first = bootstrap.apply_patch(self.source, self.patch, ".")
        self.assertEqual(first["status"], "applied")
        self.assertEqual(len(first["projects"]), 2)
        self.assertTrue(all(project["strip_components"] == 3
                            for project in first["projects"]))
        self.assertEqual((self.absl / "options.h").read_text(), "new-absl\n")
        self.assertEqual((self.protobuf / "Android.bp").read_text(), "new-protobuf\n")
        second = bootstrap.apply_patch(self.source, self.patch, ".")
        self.assertEqual(second["status"], "already_applied")
        self.assertTrue(all(project["status"] == "already_applied"
                            for project in second["projects"]))

    def test_partial_failure_records_first_project_result(self) -> None:
        (self.protobuf / "Android.bp").write_text("unexpected\n", encoding="utf-8")
        progress: list[dict[str, object]] = []
        with self.assertRaisesRegex(RuntimeError, "does not apply cleanly"):
            bootstrap.apply_patch(self.source, self.patch, ".", progress=progress.append)
        self.assertEqual(len(progress), 1)
        self.assertEqual(progress[0]["status"], "applied")
        self.assertEqual((self.absl / "options.h").read_text(), "new-absl\n")

    def test_project_patch_exported_from_aosp_root_uses_project_prefix(self) -> None:
        project = self.source / "build/soong"
        (project / ".git").mkdir(parents=True)
        target = project / "java/base.go"
        target.parent.mkdir(parents=True)
        target.write_text("old-root-path\n", encoding="utf-8")
        patch = Path(self.temporary.name) / "0007.patch"
        patch.write_text("""diff --git a/build/soong/java/base.go b/build/soong/java/base.go
index 1111111..2222222 100644
--- a/build/soong/java/base.go
+++ b/build/soong/java/base.go
@@ -1 +1 @@
-old-root-path
+new-root-path
""", encoding="utf-8")
        result = bootstrap.apply_patch(self.source, patch, "build/soong")
        self.assertEqual(result["status"], "applied")
        self.assertEqual(result["projects"][0]["strip_components"], 3)
        self.assertEqual(target.read_text(encoding="utf-8"), "new-root-path\n")


class UsabilityTests(unittest.TestCase):
    def test_jobs_have_no_six_job_ceiling_and_whitespace_paths_are_quoted(self) -> None:
        bootstrap.validate_jobs(14)
        with self.assertRaisesRegex(ValueError, "positive"):
            bootstrap.validate_jobs(0)
        instructions = bootstrap.build_instructions(Path("/tmp/Android 17 source"), 14)
        self.assertIn("cd '/tmp/Android 17 source'", instructions)
        self.assertIn("m -j14 nothing", instructions)

    def test_structured_setup_report_is_json(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            report = Path(temporary) / "nested" / bootstrap.REPORT_NAME
            bootstrap.atomic_json(report, {"status": "failed", "patches": []})
            parsed = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(parsed["status"], "failed")
        self.assertEqual(parsed["patches"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

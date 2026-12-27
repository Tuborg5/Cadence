"""Tests for GitHub Auto-Updater SemVer check, offline handling, asset matching, and SHA-256."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests

from cadence.core.models import ReleaseAsset
from cadence.updater.github_updater import (
    GitHubUpdater,
    UpdateError,
    _build_posix_update_script,
    is_newer_version,
    select_platform_asset,
)


def _mock_response(status_code: int = 200, json_data: object = None, content: bytes = b"") -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    resp.headers = {"Content-Length": str(len(content))} if content else {}
    resp.iter_content.return_value = [content] if content else []
    resp.raise_for_status.return_value = None
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class UpdaterTests(unittest.TestCase):
    def test_semver_comparison(self) -> None:
        self.assertTrue(is_newer_version("0.1.0", "v0.2.0"))
        self.assertTrue(is_newer_version("1.0.0-beta.1", "v1.0.0"))
        self.assertFalse(is_newer_version("0.2.0", "v0.2.0"))
        self.assertFalse(is_newer_version("1.0.0", "v0.9.9"))
        self.assertFalse(is_newer_version("0.1.0", "not-a-version"))

    def test_platform_asset_selection(self) -> None:
        assets = [
            ReleaseAsset("cadence-linux-x86_64.AppImage", "https://x/a", 100),
            ReleaseAsset("cadence-linux-x86_64.tar.gz", "https://x/b", 100),
            ReleaseAsset("cadence-linux-x86_64.deb", "https://x/deb", 100),
            ReleaseAsset("cadence-linux-x86_64.rpm", "https://x/rpm", 100),
            ReleaseAsset("cadence-linux-x86_64.AppImage.sha256", "https://x/c", 64),
            ReleaseAsset("cadence-macos-arm64.dmg", "https://x/d", 100),
            ReleaseAsset("cadence-windows-x86_64.exe", "https://x/e", 100),
            ReleaseAsset("cadence-windows-x86_64-setup.exe", "https://x/setup", 100),
        ]
        self.assertEqual(
            select_platform_asset(
                assets, system="Linux", machine="x86_64", linux_pkg_format="deb"
            ).name,  # type: ignore[union-attr]
            "cadence-linux-x86_64.deb",
        )
        self.assertEqual(
            select_platform_asset(
                assets, system="Linux", machine="x86_64", linux_pkg_format="rpm"
            ).name,  # type: ignore[union-attr]
            "cadence-linux-x86_64.rpm",
        )
        self.assertEqual(
            select_platform_asset(
                assets, system="Linux", machine="x86_64", linux_pkg_format="appimage"
            ).name,  # type: ignore[union-attr]
            "cadence-linux-x86_64.AppImage",
        )
        # Mismatched package format is rejected on deb/rpm distros
        self.assertIsNone(
            select_platform_asset(
                [ReleaseAsset("cadence-linux-x86_64.rpm", "https://x/rpm", 100)],
                system="Linux",
                machine="x86_64",
                linux_pkg_format="deb",
            )
        )
        self.assertIsNone(
            select_platform_asset(
                [ReleaseAsset("cadence-linux-x86_64.deb", "https://x/deb", 100)],
                system="Linux",
                machine="x86_64",
                linux_pkg_format="rpm",
            )
        )
        self.assertEqual(
            select_platform_asset(assets, system="Darwin", machine="arm64").name,  # type: ignore[union-attr]
            "cadence-macos-arm64.dmg",
        )
        self.assertEqual(
            select_platform_asset(assets, system="Windows", machine="AMD64").name,  # type: ignore[union-attr]
            "cadence-windows-x86_64-setup.exe",
        )

    def test_posix_update_script_handles_packages_and_archives(self) -> None:
        deb_script = _build_posix_update_script(
            Path("/tmp/cadence-linux-x86_64.deb"), Path("/usr/bin/cadence"), 1234
        )
        self.assertIn("pkexec apt-get install", deb_script)
        self.assertNotIn("cp -f /tmp/cadence-linux-x86_64.deb", deb_script)

        rpm_script = _build_posix_update_script(
            Path("/tmp/cadence-linux-x86_64.rpm"), Path("/usr/bin/cadence"), 1234
        )
        self.assertIn("pkexec dnf install", rpm_script)

        tar_script = _build_posix_update_script(
            Path("/tmp/cadence-linux-x86_64.tar.gz"), Path("/usr/local/bin/cadence"), 1234
        )
        self.assertIn("tar -xf /tmp/cadence-linux-x86_64.tar.gz", tar_script)
        self.assertNotIn("cp -f /tmp/cadence-linux-x86_64.tar.gz", tar_script)

        appimage_script = _build_posix_update_script(
            Path("/tmp/cadence-linux-x86_64.AppImage"), Path("/tmp/cadence.AppImage"), 1234
        )
        self.assertIn("cp -f /tmp/cadence-linux-x86_64.AppImage /tmp/cadence.AppImage", appimage_script)
        self.assertIn("chmod +x /tmp/cadence.AppImage", appimage_script)

    def test_silent_and_manual_offline_error_handling(self) -> None:
        session = MagicMock()
        session.get.side_effect = requests.ConnectionError("Network unreachable")
        updater = GitHubUpdater("0.1.0", "Tuborg5/MusicPlayer", session=session)

        silent_res = updater.check_for_updates(silent=True)
        self.assertEqual(silent_res.status, "silent_error")
        self.assertFalse(silent_res.update_available)

        manual_res = updater.check_for_updates(silent=False)
        self.assertEqual(manual_res.status, "error")
        self.assertIn("Offline", manual_res.message)

    def test_detects_update_and_verifies_sha256_download(self) -> None:
        payload_bytes = b"binary-release-payload-v0.2.0"
        valid_sha = hashlib.sha256(payload_bytes).hexdigest()

        session = MagicMock()
        session.get.return_value = _mock_response(
            200,
            json_data={
                "tag_name": "v0.2.0",
                "name": "CADENCE v0.2.0",
                "body": "## Highlights\n- Improved gapless buffer\n- New VU readout",
                "html_url": "https://github.com/Tuborg5/MusicPlayer/releases/tag/v0.2.0",
                "published_at": "2026-12-27T10:00:00Z",
                "assets": [
                    {
                        "name": "cadence-linux-x86_64.AppImage",
                        "browser_download_url": "https://example.com/cadence.AppImage",
                        "size": len(payload_bytes),
                        "digest": f"sha256:{valid_sha}",
                    }
                ],
            },
        )
        updater = GitHubUpdater("0.1.0", "Tuborg5/MusicPlayer", session=session)
        res = updater.check_for_updates(silent=False)
        self.assertEqual(res.status, "update_available")
        self.assertTrue(res.update_available)
        assert res.release is not None and res.selected_asset is not None
        self.assertEqual(res.release.version, "0.2.0")

        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            # Valid SHA-256 download succeeds
            session.get.return_value = _mock_response(200, content=payload_bytes)
            progress_hits: list[tuple[int, int]] = []
            saved = updater.download_asset(
                res.selected_asset,
                dest,
                on_progress=lambda cur, total: progress_hits.append((cur, total)),
            )
            self.assertTrue(saved.exists())
            self.assertEqual(saved.read_bytes(), payload_bytes)
            self.assertTrue(len(progress_hits) >= 1)

            # Corrupt download rejects & deletes partial file
            session.get.return_value = _mock_response(200, content=b"tampered")
            with self.assertRaises(UpdateError):
                updater.download_asset(res.selected_asset, dest, expected_sha256=valid_sha)
            self.assertFalse((dest / f"{res.selected_asset.name}.part").exists())

            # Source checkout apply_update returns non-destructive success
            apply_res = updater.apply_update(saved)
            self.assertTrue(apply_res.success)
            self.assertFalse(apply_res.should_quit)

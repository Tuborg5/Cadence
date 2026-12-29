"""Tests for GitHub Auto-Updater SemVer check, offline handling, asset matching, and SHA-256."""

from __future__ import annotations

import ctypes
import hashlib
import importlib.util
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from cadence.config import sanitized_subprocess_env
from cadence.core.models import ReleaseAsset, UpdateCheckResult
from cadence.updater.github_updater import (
    GitHubUpdater,
    UpdateError,
    _build_posix_update_script,
    is_newer_version,
    select_platform_asset,
)
from cadence.updater.worker import UpdateCheckWorker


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
        staged_deb = Path("/tmp/cadence_pkg_1234_cadence-linux-x86_64.deb")
        deb_script = _build_posix_update_script(
            Path("/home/user/.cache/cadence-linux-x86_64.deb"),
            Path("/usr/bin/cadence"),
            1234,
            staged_pkg=staged_deb,
        )
        self.assertIn("exec >/tmp/cadence_update_1234.log 2>&1", deb_script)
        self.assertIn("pkexec sh -c 'apt-get install -y --reinstall \"$1\" || dpkg -i \"$1\"' _ /tmp/cadence_pkg_1234_cadence-linux-x86_64.deb", deb_script)
        self.assertIn('"$INSTALL_RC" -eq 126', deb_script)
        self.assertIn('"$INSTALL_RC" -eq 127', deb_script)
        self.assertIn("xdg-open /home/user/.cache/cadence-linux-x86_64.deb", deb_script)
        self.assertIn("rm -f /tmp/cadence_pkg_1234_cadence-linux-x86_64.deb \"$0\"", deb_script)
        self.assertNotIn("cp -f /tmp/cadence-linux-x86_64.deb", deb_script)

        staged_rpm = Path("/tmp/cadence_pkg_1234_cadence-linux-x86_64.rpm")
        rpm_script = _build_posix_update_script(
            Path("/home/user/.cache/cadence-linux-x86_64.rpm"),
            Path("/usr/bin/cadence"),
            1234,
            staged_pkg=staged_rpm,
        )
        self.assertIn("exec >/tmp/cadence_update_1234.log 2>&1", rpm_script)
        self.assertIn("command -v dnf", rpm_script)
        self.assertIn("command -v zypper", rpm_script)
        self.assertIn("command -v rpm", rpm_script)
        self.assertIn("--nogpgcheck", rpm_script)
        self.assertIn("--replacepkgs", rpm_script)
        self.assertIn("pkexec sh -c 'dnf install -y --nogpgcheck \"$1\" || dnf reinstall -y --nogpgcheck \"$1\" || rpm -Uvh --replacepkgs \"$1\"' _ /tmp/cadence_pkg_1234_cadence-linux-x86_64.rpm", rpm_script)
        self.assertIn('"$INSTALL_RC" -eq 126', rpm_script)
        self.assertIn('"$INSTALL_RC" -eq 127', rpm_script)
        self.assertIn("xdg-open /home/user/.cache/cadence-linux-x86_64.rpm", rpm_script)
        self.assertIn("rm -f /tmp/cadence_pkg_1234_cadence-linux-x86_64.rpm \"$0\"", rpm_script)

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

    def test_sanitized_subprocess_env_restores_pyinstaller_vars(self) -> None:
        with patch.object(sys, "_MEIPASS", "/tmp/_MEIabc", create=True):
            # Restore *_ORIG when present and non-empty
            env = sanitized_subprocess_env(
                {
                    "LD_LIBRARY_PATH": "/tmp/_MEIabc:/usr/lib",
                    "LD_LIBRARY_PATH_ORIG": "/custom/lib",
                    "QT_PLUGIN_PATH": "/tmp/_MEIabc/PyQt6/plugins",
                    "QT_PLUGIN_PATH_ORIG": "",
                    "_MEIPASS2": "/tmp/_MEIabc",
                    "PYTHONHOME": "/tmp/_MEIabc",
                    "PYTHONPATH": "/tmp/_MEIabc/lib",
                    "PATH": "/usr/bin:/bin",
                },
                frozen=True,
            )
            self.assertEqual(env["LD_LIBRARY_PATH"], "/custom/lib")
            self.assertNotIn("LD_LIBRARY_PATH_ORIG", env)
            self.assertNotIn("QT_PLUGIN_PATH", env)
            self.assertNotIn("QT_PLUGIN_PATH_ORIG", env)
            self.assertNotIn("_MEIPASS2", env)
            self.assertNotIn("PYTHONHOME", env)
            self.assertNotIn("PYTHONPATH", env)
            self.assertEqual(env["PATH"], "/usr/bin:/bin")

            # Strip _MEIPASS entries when *_ORIG is absent
            stripped = sanitized_subprocess_env(
                {
                    "LD_LIBRARY_PATH": os.pathsep.join(["/tmp/_MEIabc", "/tmp/_MEIabc/sub", "/usr/lib64"]),
                    "DYLD_LIBRARY_PATH": "/tmp/_MEIabc",
                },
                frozen=True,
            )
            self.assertEqual(stripped["LD_LIBRARY_PATH"], "/usr/lib64")
            self.assertNotIn("DYLD_LIBRARY_PATH", stripped)

    def test_apply_update_stages_rpm_and_sanitizes_env(self) -> None:
        if sys.platform == "win32":
            self.skipTest("POSIX-only update script test")

        updater = GitHubUpdater("0.1.2", "Tuborg5/MusicPlayer")
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            rpm_file = td_path / "cadence-linux-x86_64.rpm"
            rpm_file.write_bytes(b"fake-rpm-payload")
            pid = os.getpid()
            expected_staged = Path(tempfile.gettempdir()) / f"cadence_pkg_{pid}_{rpm_file.name}"
            expected_script = Path(tempfile.gettempdir()) / f"cadence_update_{pid}.sh"

            fake_env = {
                "PATH": os.environ.get("PATH", "/usr/bin"),
                "LD_LIBRARY_PATH": "/tmp/_MEIxyz",
                "LD_LIBRARY_PATH_ORIG": "/usr/lib64",
                "_MEIPASS2": "/tmp/_MEIxyz",
            }
            try:
                with (
                    patch.object(sys, "frozen", True, create=True),
                    patch.object(sys, "_MEIPASS", "/tmp/_MEIxyz", create=True),
                    patch.dict(os.environ, fake_env, clear=True),
                    patch("cadence.updater.github_updater.subprocess.Popen") as popen_mock,
                ):
                    res = updater.apply_update(rpm_file)

                self.assertTrue(res.success)
                self.assertTrue(res.should_quit)
                self.assertTrue(expected_staged.exists())
                self.assertEqual(expected_staged.read_bytes(), b"fake-rpm-payload")
                self.assertEqual(stat.S_IMODE(expected_staged.stat().st_mode), 0o644)
                self.assertTrue(expected_script.exists())

                popen_mock.assert_called_once()
                _, kwargs = popen_mock.call_args
                passed_env = kwargs["env"]
                self.assertEqual(passed_env["LD_LIBRARY_PATH"], "/usr/lib64")
                self.assertNotIn("LD_LIBRARY_PATH_ORIG", passed_env)
                self.assertNotIn("_MEIPASS2", passed_env)
            finally:
                expected_staged.unlink(missing_ok=True)
                expected_script.unlink(missing_ok=True)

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

    def test_ssl_import_error_handling(self) -> None:
        session = MagicMock()
        ssl_error = ImportError("Can't connect to HTTPS URL because the SSL module is not available.")
        session.get.side_effect = ssl_error
        updater = GitHubUpdater("0.1.7", "Tuborg5/MusicPlayer", session=session)

        silent_res = updater.check_for_updates(silent=True)
        self.assertEqual(silent_res.status, "silent_error")
        self.assertFalse(silent_res.update_available)

        manual_res = updater.check_for_updates(silent=False)
        self.assertEqual(manual_res.status, "error")
        self.assertIn("SSL", manual_res.message)

        asset = ReleaseAsset("cadence-linux-x86_64.rpm", "https://example.com/cadence.rpm", 123)
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            part_path = dest / f"{asset.name}.part"
            part_path.write_bytes(b"partial")
            with self.assertRaises(UpdateError):
                updater.download_asset(asset, dest)
            self.assertFalse(part_path.exists())

    def test_update_check_worker_catches_unexpected_exception(self) -> None:
        updater = MagicMock()
        updater.current_version = "0.1.7"
        updater.check_for_updates.side_effect = RuntimeError("boom")

        for silent, expected_status in ((True, "silent_error"), (False, "error")):
            emitted: list[UpdateCheckResult] = []
            worker = UpdateCheckWorker(updater, silent=silent)
            worker.checked.connect(emitted.append)
            worker.run()
            self.assertEqual(len(emitted), 1)
            self.assertEqual(emitted[0].status, expected_status)
            self.assertEqual(emitted[0].current_version, "0.1.7")
            self.assertIn("boom", emitted[0].message)

    def test_rthook_linux_ssl_prefers_host_and_falls_back_in_order(self) -> None:
        hook_path = Path(__file__).resolve().parent.parent / "packaging" / "rthook_linux_ssl.py"
        spec = importlib.util.spec_from_file_location("rthook_linux_ssl_test", hook_path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        ensure_fn = module.ensure_linux_ssl_libraries
        rtld_local = getattr(ctypes, "RTLD_LOCAL", 0)

        with tempfile.TemporaryDirectory() as td:
            ssl_dir = Path(td) / "_cadence_ssl"
            ssl_dir.mkdir()
            crypto_path = ssl_dir / "libcrypto.so.3"
            ssl_path = ssl_dir / "libssl.so.3"
            ssl_path.write_bytes(b"")
            crypto_path.write_bytes(b"")

            # Host has OpenSSL 3.x: only SONAME loads occur
            host_calls: list[tuple[str, int]] = []

            def host_loader(name: str, mode: int = 0) -> object:
                host_calls.append((name, mode))
                return object()

            handles = ensure_fn(meipass=td, loader=host_loader)
            self.assertEqual(len(handles), 2)
            self.assertEqual(
                host_calls,
                [("libcrypto.so.3", rtld_local), ("libssl.so.3", rtld_local)],
            )

            # Host lacks OpenSSL 3.x (e.g. Fedora 45 / OpenSSL 4): fallback loads libcrypto then libssl
            fallback_calls: list[tuple[str, int]] = []

            def fallback_loader(name: str, mode: int = 0) -> object:
                fallback_calls.append((name, mode))
                if "/" not in name:
                    raise OSError(f"{name}: cannot open shared object file")
                return object()

            fb_handles = ensure_fn(meipass=td, loader=fallback_loader)
            self.assertEqual(len(fb_handles), 2)
            self.assertEqual(
                fallback_calls,
                [
                    ("libcrypto.so.3", rtld_local),
                    (str(crypto_path), rtld_local),
                    ("libssl.so.3", rtld_local),
                    (str(ssl_path), rtld_local),
                ],
            )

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

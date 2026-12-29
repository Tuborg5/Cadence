"""GitHub Releases API polling, SemVer comparison, asset download, and install helper."""

from __future__ import annotations

import hashlib
import logging
import os
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

import requests
from packaging.version import InvalidVersion, Version

from cadence.config import sanitized_subprocess_env
from cadence.core.models import ApplyResult, ReleaseAsset, ReleaseInfo, UpdateCheckResult

logger = logging.getLogger(__name__)

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA256_RE = re.compile(r"\b([a-fA-F0-9]{64})\b")


class UpdateError(RuntimeError):
    """Raised when downloading or applying an update fails."""


def parse_semver(tag: str) -> Version:
    """Parse a release tag like ``v1.2.3`` or ``1.2.3-beta.1`` into a :class:`Version`."""
    cleaned = tag.strip()
    if cleaned.lower().startswith("v"):
        cleaned = cleaned[1:]
    try:
        return Version(cleaned)
    except InvalidVersion as exc:
        raise UpdateError(f"Invalid semantic version tag: {tag!r}") from exc


def is_newer_version(current_version: str, latest_tag: str) -> bool:
    """Return True if *latest_tag* represents a strictly newer version than *current_version*."""
    try:
        return parse_semver(latest_tag) > parse_semver(current_version)
    except UpdateError:
        return False


def _normalize_os(system: str | None = None) -> str:
    raw = (system or platform.system()).lower()
    if "linux" in raw:
        return "linux"
    if "darwin" in raw or "mac" in raw or "osx" in raw:
        return "darwin"
    if "win" in raw:
        return "windows"
    return raw


def _normalize_arch(machine: str | None = None) -> str:
    raw = (machine or platform.machine()).lower()
    if raw in ("x86_64", "amd64", "x64"):
        return "x86_64"
    if raw in ("aarch64", "arm64"):
        return "arm64"
    if raw in ("i386", "i686", "x86"):
        return "x86"
    return raw


def _arch_tokens(arch: str) -> tuple[str, ...]:
    if arch == "x86_64":
        return ("x86_64", "amd64", "x64", "win64")
    if arch == "arm64":
        return ("arm64", "aarch64")
    return (arch,)


def _os_tokens(os_name: str) -> tuple[str, ...]:
    if os_name == "linux":
        return ("linux", "appimage")
    if os_name == "darwin":
        return ("macos", "darwin", "osx", "mac")
    if os_name == "windows":
        return ("windows", "win64", "win32", "win")
    return (os_name,)


_DEB_DISTRO_TOKENS = frozenset(
    {
        "debian",
        "ubuntu",
        "linuxmint",
        "pop",
        "elementary",
        "kali",
        "raspbian",
        "zorin",
        "neon",
    }
)
_RPM_DISTRO_TOKENS = frozenset(
    {
        "fedora",
        "rhel",
        "centos",
        "rocky",
        "almalinux",
        "suse",
        "opensuse",
        "opensuse-tumbleweed",
        "opensuse-leap",
        "mageia",
    }
)


def detect_linux_package_format() -> str | None:
    """Detect preferred Linux update format: ``"appimage"``, ``"deb"``, ``"rpm"``, or ``None``."""
    if os.environ.get("APPIMAGE"):
        return "appimage"

    os_release = Path("/etc/os-release")
    if os_release.exists():
        try:
            tokens: set[str] = set()
            for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith(("ID=", "ID_LIKE=")):
                    _, val = line.split("=", 1)
                    cleaned = val.strip().strip('"').strip("'").lower()
                    tokens.update(cleaned.split())
            if tokens & _DEB_DISTRO_TOKENS:
                return "deb"
            if tokens & _RPM_DISTRO_TOKENS:
                return "rpm"
        except OSError:
            pass

    if shutil.which("dpkg"):
        return "deb"
    if shutil.which("rpm"):
        return "rpm"
    return None


def _ext_rank(os_name: str, lower_name: str, linux_pkg_format: str | None = None) -> int:
    if os_name == "linux":
        if linux_pkg_format == "deb":
            if lower_name.endswith(".deb"):
                return 50
            if lower_name.endswith(".appimage"):
                return 40
            if lower_name.endswith((".tar.gz", ".tar.xz", ".tgz")):
                return 30
            if lower_name.endswith(".rpm"):
                return -1
            if lower_name.endswith(".zip"):
                return 10
            return 5
        if linux_pkg_format == "rpm":
            if lower_name.endswith(".rpm"):
                return 50
            if lower_name.endswith(".appimage"):
                return 40
            if lower_name.endswith((".tar.gz", ".tar.xz", ".tgz")):
                return 30
            if lower_name.endswith(".deb"):
                return -1
            if lower_name.endswith(".zip"):
                return 10
            return 5
        if linux_pkg_format == "appimage":
            if lower_name.endswith(".appimage"):
                return 50
            if lower_name.endswith((".tar.gz", ".tar.xz", ".tgz")):
                return 30
            if lower_name.endswith((".deb", ".rpm")):
                return 15
            if lower_name.endswith(".zip"):
                return 10
            return 5
        if lower_name.endswith(".appimage"):
            return 40
        if lower_name.endswith((".tar.gz", ".tar.xz", ".tgz")):
            return 30
        if lower_name.endswith((".deb", ".rpm")):
            return 20
        if lower_name.endswith(".zip"):
            return 10
        return 5
    if os_name == "darwin":
        if lower_name.endswith(".dmg"):
            return 40
        if lower_name.endswith(".pkg"):
            return 30
        if lower_name.endswith(".zip"):
            return 20
        if lower_name.endswith(".tar.gz"):
            return 10
        return 5
    if os_name == "windows":
        if lower_name.endswith("-setup.exe"):
            return 42
        if lower_name.endswith(".exe"):
            return 40
        if lower_name.endswith(".msi"):
            return 30
        if lower_name.endswith(".zip"):
            return 20
        return 5
    return 1


def select_platform_asset(
    assets: Sequence[ReleaseAsset],
    system: str | None = None,
    machine: str | None = None,
    linux_pkg_format: str | None = None,
) -> ReleaseAsset | None:
    """Select the best matching binary asset for the target OS and CPU architecture."""
    os_name = _normalize_os(system)
    arch = _normalize_arch(machine)
    os_toks = _os_tokens(os_name)
    arch_toks = _arch_tokens(arch)

    resolved_linux_fmt = linux_pkg_format
    if os_name == "linux" and resolved_linux_fmt is None:
        if system is None or _normalize_os(platform.system()) == "linux":
            resolved_linux_fmt = detect_linux_package_format()

    other_os_toks: list[str] = []
    for candidate_os in ("linux", "darwin", "windows"):
        if candidate_os != os_name:
            other_os_toks.extend(_os_tokens(candidate_os))

    scored: list[tuple[int, ReleaseAsset]] = []
    for asset in assets:
        lower = asset.name.lower()
        # Skip checksum / signature / metadata files
        if lower.endswith((".sha256", ".sha512", ".asc", ".sig", ".txt", ".json", ".yml")):
            continue

        os_match = any(tok in lower for tok in os_toks)
        other_os_match = any(tok in lower for tok in other_os_toks)
        arch_match = any(tok in lower for tok in arch_toks)
        # Skip assets explicitly tagged for a different OS
        if other_os_match and not os_match:
            continue

        ext_score = _ext_rank(os_name, lower, linux_pkg_format=resolved_linux_fmt)
        if ext_score < 0:
            continue
        # Prefer platform-specific extensions even without OS token
        if os_name == "linux" and lower.endswith((".appimage", ".deb", ".rpm")):
            os_match = True
        if os_name == "darwin" and lower.endswith((".dmg", ".pkg")):
            os_match = True
        if os_name == "windows" and lower.endswith((".exe", ".msi")):
            os_match = True

        # Reject wrong architecture when another arch is clearly specified
        wrong_arch = False
        for known_arch in ("x86_64", "arm64"):
            if known_arch != arch and any(tok in lower for tok in _arch_tokens(known_arch)):
                if not arch_match:
                    wrong_arch = True
        if wrong_arch:
            continue

        score = ext_score + (100 if os_match else 0) + (50 if arch_match else 0)
        if os_match or arch_match:
            scored.append((score, asset))

    if not scored:
        return None
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[0][1]


def summarize_changelog(body: str, max_len: int = 120) -> str:
    """Produce a crisp single-line changelog summary from release Markdown."""
    if not body:
        return "New release available."
    for line in body.splitlines():
        clean = re.sub(r"^[#>*\-\s]+", "", line).strip()
        clean = re.sub(r"`([^`]+)`", r"\1", clean)
        clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", clean)
        if clean:
            return clean if len(clean) <= max_len else clean[: max_len - 1].rstrip() + "…"
    return "New release available."


def _parse_release_payload(payload: dict[str, object]) -> ReleaseInfo:
    tag_name = str(payload.get("tag_name") or "").strip()
    if not tag_name:
        raise UpdateError("Release payload missing tag_name.")
    version = str(parse_semver(tag_name))
    name = str(payload.get("name") or tag_name).strip()
    body = str(payload.get("body") or "").strip()
    html_url = str(payload.get("html_url") or "").strip()
    published_at = str(payload.get("published_at") or "").strip()

    raw_assets = payload.get("assets")
    checksum_map: dict[str, str] = {}
    parsed_assets: list[ReleaseAsset] = []

    if isinstance(raw_assets, list):
        for item in raw_assets:
            if not isinstance(item, dict):
                continue
            a_name = str(item.get("name") or "").strip()
            url = str(item.get("browser_download_url") or "").strip()
            if not a_name or not url:
                continue
            if a_name.lower().endswith(".sha256"):
                base = a_name[:-7]
                checksum_map[base] = url
                continue
            digest = str(item.get("digest") or "").strip()
            sha256: str | None = None
            if digest.lower().startswith("sha256:"):
                sha256 = digest.split(":", 1)[1].strip().lower()
            size_raw = item.get("size")
            size = int(size_raw) if isinstance(size_raw, (int, float)) else 0
            parsed_assets.append(
                ReleaseAsset(
                    name=a_name,
                    download_url=url,
                    size=size,
                    content_type=str(item.get("content_type") or ""),
                    sha256=sha256,
                )
            )

    for asset in parsed_assets:
        if asset.name in checksum_map:
            asset.checksum_url = checksum_map[asset.name]

    return ReleaseInfo(
        tag_name=tag_name,
        version=version,
        name=name,
        body=body,
        summary=summarize_changelog(body),
        html_url=html_url,
        published_at=published_at,
        assets=parsed_assets,
    )


def _build_posix_update_script(
    downloaded_file: Path,
    target: Path,
    pid: int,
    staged_pkg: Path | None = None,
) -> str:
    """Build a safe POSIX shell script to apply a verified Linux update package."""
    q_orig = shlex.quote(str(downloaded_file))
    pkg = staged_pkg or downloaded_file
    q_pkg = shlex.quote(str(pkg))
    q_target = shlex.quote(str(target))
    log_path = Path(tempfile.gettempdir()) / f"cadence_update_{pid}.log"
    q_log = shlex.quote(str(log_path))
    lower = downloaded_file.name.lower()
    wait_line = f"while kill -0 {pid} 2>/dev/null; do sleep 0.2; done\n"
    cleanup_line = (
        f'rm -f {q_pkg} "$0"\n' if staged_pkg and staged_pkg != downloaded_file else 'rm -f "$0"\n'
    )

    if lower.endswith(".deb"):
        return (
            "#!/bin/sh\n"
            + f"exec >{q_log} 2>&1\n"
            + wait_line
            + "INSTALL_RC=1\n"
            + "if command -v pkexec >/dev/null 2>&1; then\n"
            + f'  pkexec sh -c \'apt-get install -y --reinstall "$1" || dpkg -i "$1"\' _ {q_pkg}\n'
            + "  INSTALL_RC=$?\n"
            + "fi\n"
            + 'if [ "$INSTALL_RC" -eq 0 ] || [ "$INSTALL_RC" -eq 126 ] || [ "$INSTALL_RC" -eq 127 ]; then\n'
            + "  if command -v cadence >/dev/null 2>&1; then\n"
            + "    nohup cadence >/dev/null 2>&1 &\n"
            + "  fi\n"
            + "elif command -v xdg-open >/dev/null 2>&1; then\n"
            + f"  xdg-open {q_orig}\n"
            + "elif command -v cadence >/dev/null 2>&1; then\n"
            + "  nohup cadence >/dev/null 2>&1 &\n"
            + "fi\n"
            + cleanup_line
        )

    if lower.endswith(".rpm"):
        return (
            "#!/bin/sh\n"
            + f"exec >{q_log} 2>&1\n"
            + wait_line
            + "INSTALL_RC=1\n"
            + "if command -v pkexec >/dev/null 2>&1; then\n"
            + "  if command -v dnf >/dev/null 2>&1; then\n"
            + f'    pkexec sh -c \'dnf install -y --nogpgcheck "$1" || dnf reinstall -y --nogpgcheck "$1" || rpm -Uvh --replacepkgs "$1"\' _ {q_pkg}\n'
            + "    INSTALL_RC=$?\n"
            + "  elif command -v zypper >/dev/null 2>&1; then\n"
            + f"    pkexec zypper --non-interactive install --allow-unsigned-rpm {q_pkg}\n"
            + "    INSTALL_RC=$?\n"
            + "  elif command -v rpm >/dev/null 2>&1; then\n"
            + f"    pkexec rpm -Uvh --replacepkgs {q_pkg}\n"
            + "    INSTALL_RC=$?\n"
            + "  fi\n"
            + "fi\n"
            + 'if [ "$INSTALL_RC" -eq 0 ] || [ "$INSTALL_RC" -eq 126 ] || [ "$INSTALL_RC" -eq 127 ]; then\n'
            + "  if command -v cadence >/dev/null 2>&1; then\n"
            + "    nohup cadence >/dev/null 2>&1 &\n"
            + "  fi\n"
            + "elif command -v xdg-open >/dev/null 2>&1; then\n"
            + f"  xdg-open {q_orig}\n"
            + "elif command -v cadence >/dev/null 2>&1; then\n"
            + "  nohup cadence >/dev/null 2>&1 &\n"
            + "fi\n"
            + cleanup_line
        )

    needs_root = not os.access(target.parent, os.W_OK)
    if lower.endswith((".tar.gz", ".tgz", ".tar.xz")):
        q_tmp = shlex.quote(str(Path(tempfile.gettempdir()) / f"cadence_extract_{pid}"))
        install_cmd = (
            f'pkexec sh -c "cp -f \\"$BIN\\" {q_target} && chmod +x {q_target}"'
            if needs_root
            else f'cp -f "$BIN" {q_target} && chmod +x {q_target}'
        )
        return (
            "#!/bin/sh\n"
            "set -e\n"
            + f"exec >{q_log} 2>&1\n"
            + wait_line
            + f"rm -rf {q_tmp} && mkdir -p {q_tmp}\n"
            + f"tar -xf {q_orig} -C {q_tmp}\n"
            + f'BIN=$(find {q_tmp} -maxdepth 3 -type f -name cadence | head -n 1)\n'
            + 'if [ -n "$BIN" ]; then\n'
            + f"  {install_cmd}\n"
            + "fi\n"
            + f"rm -rf {q_tmp}\n"
            + f"nohup {q_target} >/dev/null 2>&1 &\n"
            + 'rm -f "$0"\n'
        )

    install_cmd = (
        f'pkexec sh -c "cp -f {q_orig} {q_target} && chmod +x {q_target}"'
        if needs_root
        else f"cp -f {q_orig} {q_target} && chmod +x {q_target}"
    )
    return (
        "#!/bin/sh\n"
        + f"exec >{q_log} 2>&1\n"
        + wait_line
        + f"{install_cmd}\n"
        + f"nohup {q_target} >/dev/null 2>&1 &\n"
        + 'rm -f "$0"\n'
    )


class GitHubUpdater:
    """Checks, downloads, verifies, and applies releases from GitHub Releases API."""

    def __init__(
        self,
        current_version: str,
        repo_slug: str,
        session: requests.Session | None = None,
    ) -> None:
        self._current_version = current_version
        self._repo_slug = repo_slug.strip()
        self._session = session or requests.Session()

    @property
    def current_version(self) -> str:
        return self._current_version

    @property
    def repo_slug(self) -> str:
        return self._repo_slug

    @repo_slug.setter
    def repo_slug(self, value: str) -> None:
        self._repo_slug = value.strip()

    @property
    def latest_api_url(self) -> str:
        return f"https://api.github.com/repos/{self._repo_slug}/releases/latest"

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Cadence-DAP/{self._current_version}",
        }

    def check_for_updates(self, silent: bool = False, timeout: float = 8.0) -> UpdateCheckResult:
        if not _REPO_RE.match(self._repo_slug):
            status = "silent_error" if silent else "error"
            return UpdateCheckResult(
                status=status,
                current_version=self._current_version,
                message="Invalid GitHub repository format. Expected owner/repo.",
            )

        try:
            resp = self._session.get(
                self.latest_api_url,
                headers=self._headers(),
                timeout=timeout,
            )
        except requests.RequestException as exc:
            logger.debug("Update check network error (%s): %s", self._repo_slug, exc)
            return UpdateCheckResult(
                status="silent_error" if silent else "error",
                current_version=self._current_version,
                message="Offline or unable to reach GitHub.",
            )
        except ImportError as exc:
            logger.warning("Update check SSL/import error (%s): %s", self._repo_slug, exc)
            return UpdateCheckResult(
                status="silent_error" if silent else "error",
                current_version=self._current_version,
                message="HTTPS/SSL is unavailable in this environment.",
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Unexpected update check error (%s): %s", self._repo_slug, exc)
            return UpdateCheckResult(
                status="silent_error" if silent else "error",
                current_version=self._current_version,
                message=f"Update check failed: {exc}",
            )

        if resp.status_code == 404:
            return UpdateCheckResult(
                status="silent_error" if silent else "error",
                current_version=self._current_version,
                message=f"No published releases found for {self._repo_slug}.",
            )
        if resp.status_code == 403:
            return UpdateCheckResult(
                status="silent_error" if silent else "error",
                current_version=self._current_version,
                message="GitHub API rate limit exceeded. Try again later.",
            )
        if resp.status_code >= 400:
            return UpdateCheckResult(
                status="silent_error" if silent else "error",
                current_version=self._current_version,
                message=f"GitHub API returned HTTP {resp.status_code}.",
            )

        try:
            payload = resp.json()
            if not isinstance(payload, dict):
                raise UpdateError("Unexpected JSON response from GitHub API.")
            release = _parse_release_payload(payload)
        except (ValueError, UpdateError) as exc:
            logger.warning("Failed to parse GitHub release response: %s", exc)
            return UpdateCheckResult(
                status="silent_error" if silent else "error",
                current_version=self._current_version,
                message=str(exc),
            )

        if is_newer_version(self._current_version, release.tag_name):
            asset = select_platform_asset(release.assets)
            return UpdateCheckResult(
                status="update_available",
                current_version=self._current_version,
                update_available=True,
                release=release,
                selected_asset=asset,
                message=f"Version {release.version} is available.",
            )

        return UpdateCheckResult(
            status="up_to_date",
            current_version=self._current_version,
            update_available=False,
            release=release,
            message=f"Up to date (v{self._current_version}).",
        )

    def fetch_expected_sha256(self, asset: ReleaseAsset, timeout: float = 8.0) -> str | None:
        if asset.sha256:
            return asset.sha256.lower()
        if not asset.checksum_url:
            return None
        try:
            resp = self._session.get(asset.checksum_url, headers=self._headers(), timeout=timeout)
            if resp.status_code >= 400:
                return None
            match = _SHA256_RE.search(resp.text)
            return match.group(1).lower() if match else None
        except (requests.RequestException, ImportError, OSError):
            return None

    def download_asset(
        self,
        asset: ReleaseAsset,
        dest_dir: Path,
        on_progress: Callable[[int, int], None] | None = None,
        expected_sha256: str | None = None,
        timeout: float = 30.0,
    ) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(asset.name).name
        target_path = dest_dir / safe_name
        part_path = dest_dir / f"{safe_name}.part"

        sha_target = expected_sha256.lower() if expected_sha256 else self.fetch_expected_sha256(asset)
        hasher = hashlib.sha256()
        downloaded = 0

        try:
            with self._session.get(
                asset.download_url,
                headers=self._headers(),
                stream=True,
                timeout=timeout,
            ) as resp:
                resp.raise_for_status()
                total_header = resp.headers.get("Content-Length")
                total = int(total_header) if total_header and total_header.isdigit() else asset.size
                with part_path.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        if on_progress:
                            on_progress(downloaded, total)
        except (requests.RequestException, ImportError, OSError) as exc:
            part_path.unlink(missing_ok=True)
            raise UpdateError(f"Download failed: {exc}") from exc

        actual_sha = hasher.hexdigest().lower()
        if sha_target and actual_sha != sha_target:
            part_path.unlink(missing_ok=True)
            raise UpdateError(
                f"SHA-256 verification failed for {safe_name} "
                f"(expected {sha_target[:12]}…, got {actual_sha[:12]}…)."
            )

        part_path.replace(target_path)
        return target_path

    def apply_update(self, downloaded_file: Path) -> ApplyResult:
        """Install a verified update package for frozen/AppImage builds, or save for source runs."""
        if not downloaded_file.exists():
            return ApplyResult(
                success=False,
                should_quit=False,
                message=f"Update file missing: {downloaded_file}",
            )

        appimage_path = os.environ.get("APPIMAGE")
        is_frozen = bool(getattr(sys, "frozen", False))

        if not appimage_path and not is_frozen:
            lower_name = downloaded_file.name.lower()
            hint = "install or extract the package manually."
            if lower_name.endswith(".deb"):
                hint = f'run "sudo apt install {downloaded_file}" to install.'
            elif lower_name.endswith(".rpm"):
                hint = f'run "sudo dnf install {downloaded_file}" to install.'
            return ApplyResult(
                success=True,
                should_quit=False,
                message=(
                    f"Verified update downloaded to {downloaded_file}. "
                    f"Running from source — {hint}"
                ),
                file_path=str(downloaded_file),
            )

        pid = os.getpid()
        if sys.platform == "win32" and is_frozen:
            target = Path(sys.executable)
            script = Path(tempfile.gettempdir()) / f"cadence_update_{pid}.bat"
            lower = downloaded_file.name.lower()
            if (lower.endswith(".exe") and "setup" in lower) or lower.endswith(".msi"):
                script.write_text(
                    f'@echo off\r\ntimeout /t 2 /nobreak >nul\r\nstart "" "{downloaded_file}"\r\n',
                    encoding="utf-8",
                )
            else:
                script.write_text(
                    f'@echo off\r\n:wait\r\ntasklist /FI "PID eq {pid}" 2>NUL | find /I "{pid}" >NUL\r\n'
                    f'if not errorlevel 1 (timeout /t 1 /nobreak >nul & goto wait)\r\n'
                    f'move /Y "{downloaded_file}" "{target}" >nul\r\n'
                    f'start "" "{target}"\r\ndel "%~f0"\r\n',
                    encoding="utf-8",
                )
            subprocess.Popen(
                ["cmd", "/c", str(script)],
                creationflags=0x00000008,  # DETACHED_PROCESS
                close_fds=True,
            )
            return ApplyResult(
                success=True,
                should_quit=True,
                message="Applying update and restarting CADENCE…",
                file_path=str(downloaded_file),
            )

        # POSIX (Linux AppImage / frozen binary or macOS)
        clean_env = sanitized_subprocess_env()
        target = Path(appimage_path) if appimage_path else Path(sys.executable)
        if downloaded_file.suffix.lower() in (".dmg", ".pkg"):
            subprocess.Popen(["open", str(downloaded_file)], close_fds=True, env=clean_env)
            return ApplyResult(
                success=True,
                should_quit=True,
                message="Opened installer package. Quit CADENCE to finish updating.",
                file_path=str(downloaded_file),
            )

        staged_pkg: Path | None = None
        suffix_lower = downloaded_file.suffix.lower()
        if suffix_lower in (".deb", ".rpm"):
            staged_pkg = Path(tempfile.gettempdir()) / f"cadence_pkg_{pid}_{downloaded_file.name}"
            shutil.copy2(downloaded_file, staged_pkg)
            staged_pkg.chmod(0o644)
        elif suffix_lower not in (".gz", ".tgz", ".xz"):
            downloaded_file.chmod(downloaded_file.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)

        script = Path(tempfile.gettempdir()) / f"cadence_update_{pid}.sh"
        script.write_text(
            _build_posix_update_script(downloaded_file, target, pid, staged_pkg=staged_pkg),
            encoding="utf-8",
        )
        script.chmod(0o755)
        subprocess.Popen(
            ["/bin/sh", str(script)],
            start_new_session=True,
            close_fds=True,
            env=clean_env,
        )
        return ApplyResult(
            success=True,
            should_quit=True,
            message="Applying update and restarting CADENCE…",
            file_path=str(downloaded_file),
        )

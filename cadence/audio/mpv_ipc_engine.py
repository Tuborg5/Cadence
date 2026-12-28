"""Clean-environment ``mpv`` subprocess audio engine using JSON IPC over Unix socket.

Serves as a resilient POSIX fallback when in-process ``ctypes.CDLL("libmpv.so.2")``
cannot load cleanly inside a frozen PyInstaller bundle due to host ABI differences.
"""

from __future__ import annotations

import json
import logging
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cadence.audio.base import AudioBackendError, AudioEngine
from cadence.audio.equalizer import build_mpv_eq_filter, normalize_eq_bands
from cadence.config import sanitized_subprocess_env
from cadence.core.models import AudioOutputStats, PlaybackState

logger = logging.getLogger(__name__)


class MpvIpcAudioEngine(AudioEngine):
    """Playback engine controlling an external ``mpv`` process via JSON IPC."""

    def __init__(
        self,
        audio_output: str | None = None,
        mpv_binary: str | None = None,
        ipc_socket_path: str | None = None,
    ) -> None:
        super().__init__()
        if sys.platform == "win32":
            raise AudioBackendError("mpv IPC engine is only supported on POSIX.")

        af_unix = getattr(socket, "AF_UNIX", None)
        if af_unix is None:
            raise AudioBackendError("Unix domain sockets are unavailable on this platform.")

        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._req_lock = threading.Lock()
        self._next_req_id = 1
        self._pending: dict[int, tuple[threading.Event, dict[str, Any]]] = {}

        self._running = True
        self._audio_output = audio_output
        self._gapless = True
        self._exclusive = False
        self._replaygain = "off"
        self._eq_enabled = False
        self._eq_bands: list[float] = [0.0] * 10
        self._volume = 80
        self._muted = False

        self._duration = 0.0
        self._time_pos = 0.0
        self._last_pos_emit = 0.0
        self._paused = False
        self._state = PlaybackState.STOPPED

        self._playlist_pos = -1
        self._queued_next_path: str | None = None
        self._replacing_file = False
        self._stopping = False
        self._active_file: str | None = None

        self._proc: subprocess.Popen[bytes] | None = None
        self._temp_dir: Path | None = None
        self._sock: socket.socket | None = None

        if ipc_socket_path is not None:
            sock_path = Path(ipc_socket_path)
        else:
            exe = mpv_binary or shutil.which("mpv")
            if not exe:
                raise AudioBackendError("mpv executable not found in PATH.")
            self._temp_dir = Path(tempfile.mkdtemp(prefix="cadence-mpv-"))
            sock_path = self._temp_dir / "ipc.sock"
            cmd = [
                exe,
                "--idle=yes",
                "--no-video",
                "--audio-display=no",
                "--gapless-audio=yes",
                "--keep-open=no",
                "--terminal=no",
                "--no-config",
                "--volume-max=100",
                f"--volume={self._volume}",
                "--audio-pitch-correction=no",
                "--replaygain=no",
                f"--input-ipc-server={sock_path}",
            ]
            if audio_output:
                cmd.append(f"--ao={audio_output}")
            try:
                self._proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=sanitized_subprocess_env(),
                    start_new_session=True,
                )
            except OSError as exc:
                shutil.rmtree(self._temp_dir, ignore_errors=True)
                self._temp_dir = None
                raise AudioBackendError(f"Failed to start mpv subprocess: {exc}") from exc

        try:
            self._sock = self._connect_socket(af_unix, sock_path, timeout=3.0)
        except AudioBackendError:
            self._cleanup_process_and_tempdir()
            raise

        self._event_thread = threading.Thread(
            target=self._reader_loop,
            name="cadence-mpv-ipc",
            daemon=True,
        )
        self._event_thread.start()

        for obs_id, prop in enumerate(("time-pos", "duration", "pause", "playlist-pos"), start=1):
            self._send_command("observe_property", obs_id, prop)

    def _connect_socket(self, af_unix: int, sock_path: Path, timeout: float) -> socket.socket:
        deadline = time.monotonic() + timeout
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise AudioBackendError(
                    f"mpv subprocess exited early with code {self._proc.returncode}."
                )
            sock = socket.socket(af_unix, socket.SOCK_STREAM)
            try:
                sock.settimeout(0.5)
                sock.connect(str(sock_path))
                return sock
            except OSError as exc:
                last_err = exc
                sock.close()
                time.sleep(0.05)
        raise AudioBackendError(f"Timed out connecting to mpv IPC socket: {last_err}")

    @property
    def backend_name(self) -> str:
        return "mpv IPC (subprocess)"

    def _send_command(self, *args: Any, request_id: int | None = None) -> bool:
        payload: dict[str, Any] = {"command": list(args)}
        if request_id is not None:
            payload["request_id"] = request_id
        encoded = (json.dumps(payload) + "\n").encode("utf-8")
        with self._send_lock:
            sock = self._sock
            if sock is None:
                return False
            try:
                sock.sendall(encoded)
                return True
            except OSError as exc:
                logger.debug("mpv IPC send failed: %s", exc)
                return False

    def _request(self, *args: Any, timeout: float = 1.0) -> dict[str, Any] | None:
        with self._req_lock:
            req_id = self._next_req_id
            self._next_req_id += 1
            ev = threading.Event()
            box: dict[str, Any] = {}
            self._pending[req_id] = (ev, box)

        if not self._send_command(*args, request_id=req_id):
            with self._req_lock:
                self._pending.pop(req_id, None)
            return None

        finished = ev.wait(timeout=timeout)
        with self._req_lock:
            self._pending.pop(req_id, None)
        if not finished or not box:
            return None
        return box

    def _get_prop(self, name: str) -> Any:
        resp = self._request("get_property", name)
        if not resp or resp.get("error") != "success":
            return None
        return resp.get("data")

    def _set_prop(self, name: str, value: Any) -> bool:
        resp = self._request("set_property", name, value)
        if not resp:
            return False
        return resp.get("error") == "success"

    def _emit_state(self, new_state: PlaybackState) -> None:
        with self._lock:
            if new_state == self._state:
                return
            self._state = new_state
        cb = self.on_state_change
        if cb is not None:
            cb(new_state)

    def play(self, file_path: str) -> None:
        with self._lock:
            self._stopping = False
            self._replacing_file = True
            self._queued_next_path = None
            self._playlist_pos = 0
            self._time_pos = 0.0
            self._duration = 0.0
            self._paused = False
            self._active_file = file_path
        self._emit_state(PlaybackState.LOADING)
        resp = self._request("loadfile", file_path, "replace")
        if not resp or resp.get("error") != "success":
            err_detail = str(resp.get("error")) if resp else "IPC unavailable"
            err = f"Failed to load {file_path}: {err_detail}"
            logger.error(err)
            if self.on_error:
                self.on_error(err)
            self._emit_state(PlaybackState.STOPPED)
            return
        self._send_command("set_property", "pause", False)

    def set_next_track(self, file_path: str | None) -> None:
        """Keep mpv's internal playlist trimmed to [current, next?] for gapless playback."""
        with self._lock:
            if not self._running or self._stopping:
                return
            target = file_path if self._gapless else None

        count_raw = self._get_prop("playlist-count")
        pos_raw = self._get_prop("playlist-pos")
        try:
            count = int(count_raw) if count_raw is not None else 0
            cur_pos = int(pos_raw) if pos_raw is not None else -1
        except (TypeError, ValueError):
            count = 0
            cur_pos = -1

        if cur_pos > 0:
            for _ in range(cur_pos):
                self._request("playlist-remove", 0)
            with self._lock:
                self._playlist_pos = 0
            count = max(0, count - cur_pos)

        if count == 2 and target is not None:
            existing_next = self._get_prop("playlist/1/filename")
            if existing_next == target:
                with self._lock:
                    self._queued_next_path = target
                return

        while count > 1:
            self._request("playlist-remove", count - 1)
            count -= 1

        with self._lock:
            self._queued_next_path = target
        if target is not None and count >= 1:
            resp = self._request("loadfile", target, "append")
            if not resp or resp.get("error") != "success":
                err_detail = str(resp.get("error")) if resp else "IPC unavailable"
                logger.warning("Failed to preload gapless track %s: %s", target, err_detail)
                with self._lock:
                    self._queued_next_path = None

    def pause(self) -> None:
        self._send_command("set_property", "pause", True)

    def resume(self) -> None:
        self._send_command("set_property", "pause", False)

    def toggle_pause(self) -> None:
        self._send_command("cycle", "pause")

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            self._queued_next_path = None
            self._playlist_pos = -1
            self._active_file = None
            self._time_pos = 0.0
            self._duration = 0.0
        self._send_command("stop")
        self._emit_state(PlaybackState.STOPPED)
        if self.on_position:
            self.on_position(0.0, 0.0)

    def seek(self, position_sec: float) -> None:
        clamped = max(0.0, position_sec)
        resp = self._request("seek", clamped, "absolute")
        if resp and resp.get("error") == "success":
            with self._lock:
                self._time_pos = clamped
                dur = self._duration
            if self.on_position:
                self.on_position(clamped, dur)

    def set_volume(self, volume: int) -> None:
        clamped = max(0, min(100, int(volume)))
        with self._lock:
            self._volume = clamped
        self._send_command("set_property", "volume", clamped)

    def set_mute(self, muted: bool) -> None:
        with self._lock:
            self._muted = bool(muted)
        self._send_command("set_property", "mute", bool(muted))

    def set_gapless(self, enabled: bool) -> None:
        with self._lock:
            self._gapless = bool(enabled)
        self._send_command("set_property", "gapless-audio", "yes" if enabled else "no")
        if not enabled:
            self.set_next_track(None)

    def set_exclusive_mode(self, enabled: bool) -> None:
        with self._lock:
            self._exclusive = bool(enabled)
        if not self._set_prop("audio-exclusive", bool(enabled)):
            logger.debug("audio-exclusive not supported on current mpv IPC output.")

    def set_replaygain(self, mode: str) -> None:
        normalized = mode.lower() if mode else "off"
        mpv_mode = {"off": "no", "track": "track", "album": "album"}.get(normalized, "no")
        with self._lock:
            self._replaygain = normalized
        self._send_command("set_property", "replaygain", mpv_mode)

    def set_equalizer(self, enabled: bool, bands_db: Sequence[float]) -> None:
        norm = normalize_eq_bands(bands_db)
        af_spec = build_mpv_eq_filter(enabled, norm)
        with self._lock:
            self._eq_enabled = bool(enabled)
            self._eq_bands = norm
        self._send_command("set_property", "af", af_spec)

    def get_output_specs(self) -> AudioOutputStats:
        sr_raw = self._get_prop("audio-params/samplerate")
        ch_raw = self._get_prop("audio-params/channel-count")
        fmt_raw = self._get_prop("audio-params/format")
        sr: int | None = None
        ch: int | None = None
        try:
            if sr_raw is not None:
                sr = int(float(sr_raw))
        except (TypeError, ValueError):
            sr = None
        try:
            if ch_raw is not None:
                ch = int(float(ch_raw))
        except (TypeError, ValueError):
            ch = None
        fmt = str(fmt_raw) if fmt_raw is not None else None
        with self._lock:
            return AudioOutputStats(
                backend_name=self.backend_name,
                sample_rate=sr,
                sample_format=fmt,
                channels=ch,
                exclusive_mode=self._exclusive,
                gapless_enabled=self._gapless,
            )

    def _cleanup_process_and_tempdir(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1.0)
        temp_dir = self._temp_dir
        self._temp_dir = None
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def shutdown(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False

        self._send_command("quit")

        with self._req_lock:
            for ev, _box in self._pending.values():
                ev.set()
            self._pending.clear()

        with self._send_lock:
            sock = self._sock
            self._sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

        if self._event_thread.is_alive() and threading.current_thread() is not self._event_thread:
            self._event_thread.join(timeout=2.0)

        self._cleanup_process_and_tempdir()

    # ── IPC Reader & Event Handling ──────────────────────────────────────────

    def _reader_loop(self) -> None:
        buf = b""
        while True:
            with self._lock:
                if not self._running:
                    break
            sock = self._sock
            if sock is None:
                break
            try:
                chunk = sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line.decode("utf-8", errors="replace"))
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    try:
                        self._handle_message(msg)
                    except Exception:  # noqa: BLE001
                        logger.exception("Unhandled error in mpv IPC message handler")

        with self._req_lock:
            for ev, _box in self._pending.values():
                ev.set()
            self._pending.clear()

    def _handle_message(self, msg: dict[str, Any]) -> None:
        req_id = msg.get("request_id")
        if isinstance(req_id, int):
            with self._req_lock:
                pending = self._pending.get(req_id)
            if pending is not None:
                ev, box = pending
                box.update(msg)
                ev.set()
            return

        event = msg.get("event")
        if event == "start-file":
            with self._lock:
                self._replacing_file = False
                stopping = self._stopping
                paused = self._paused
            if not stopping:
                self._emit_state(PlaybackState.PAUSED if paused else PlaybackState.PLAYING)
            return

        if event == "file-loaded":
            with self._lock:
                self._replacing_file = False
                stopping = self._stopping
                paused = self._paused
            if not stopping:
                self._emit_state(PlaybackState.PAUSED if paused else PlaybackState.PLAYING)
            return

        if event == "end-file":
            reason = msg.get("reason")
            if reason == "error":
                file_err = str(msg.get("file_error") or "unknown error")
                logger.warning("mpv IPC playback error: %s", file_err)
                if self.on_error:
                    self.on_error(f"Playback error: {file_err}")
                with self._lock:
                    no_next = self._queued_next_path is None
                if no_next:
                    self._emit_state(PlaybackState.STOPPED)
                    if self.on_track_finished:
                        self.on_track_finished()
            elif reason == "eof":
                with self._lock:
                    had_next = self._queued_next_path is not None
                    stopping = self._stopping
                if not stopping and not had_next:
                    if self.on_track_finished:
                        self.on_track_finished()
            return

        if event == "property-change":
            name = msg.get("name")
            if isinstance(name, str) and "data" in msg:
                self._handle_property_change(name, msg["data"])

    def _handle_property_change(self, name: str, data: Any) -> None:
        if data is None:
            return

        if name == "time-pos":
            try:
                pos = float(data)
            except (TypeError, ValueError):
                return
            now = time.monotonic()
            with self._lock:
                self._time_pos = pos
                dur = self._duration
                should_emit = (now - self._last_pos_emit) >= 0.08
                if should_emit:
                    self._last_pos_emit = now
            if should_emit and self.on_position:
                self.on_position(pos, dur)
            return

        if name == "duration":
            try:
                dur = float(data)
            except (TypeError, ValueError):
                return
            with self._lock:
                self._duration = dur
                pos = self._time_pos
            if self.on_position:
                self.on_position(pos, dur)
            return

        if name == "pause":
            paused = bool(data)
            with self._lock:
                self._paused = paused
                state = self._state
                stopping = self._stopping
            if not stopping and state != PlaybackState.STOPPED:
                self._emit_state(PlaybackState.PAUSED if paused else PlaybackState.PLAYING)
            return

        if name == "playlist-pos":
            try:
                new_pos = int(data)
            except (TypeError, ValueError):
                return
            trigger_advance = False
            with self._lock:
                prev_pos = self._playlist_pos
                replacing = self._replacing_file
                stopping = self._stopping
                had_queued = self._queued_next_path is not None
                if not stopping and not replacing and prev_pos >= 0 and new_pos > prev_pos and had_queued:
                    trigger_advance = True
                    self._queued_next_path = None
                self._playlist_pos = new_pos
            if trigger_advance and self.on_gapless_advance:
                self.on_gapless_advance()

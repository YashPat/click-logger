#!/usr/bin/env python3
"""
Click-spike logger: mic stream → detect loud transients → log timestamps;
optional WAV per event (pre/post roll only, no continuous recording).
"""
from __future__ import annotations

import argparse
import queue
import random
import string
import sys
import threading
import time
import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import sounddevice as sd

# --- Tunable defaults (edit here if the detector mis-fires) ---
# Sample rate follows the default input device (see PortAudio); pre/post ms use that rate.
BLOCK_MS = 10
CHANNELS = 1

THRESHOLD_DBFS = -18.0
HYSTERESIS_DB = 6.0
RELEASE_MS = 40
COOLDOWN_MS = 120
PRE_ROLL_MS = 5000
POST_ROLL_MS = 5000

# Bounded queue: if disk is slow, extra events are dropped (stderr notice).
CLIP_QUEUE_MAX = 32


def peak_dbfs(samples: np.ndarray) -> float:
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    return 20.0 * np.log10(max(peak, 1e-12))


class RingBuffer:
    """Fixed-size float32 mono ring; chronological read via ordered_copy()."""

    def __init__(self, capacity: int) -> None:
        self._cap = max(capacity, 1)
        self._buf = np.zeros(self._cap, dtype=np.float32)
        self._w = 0
        self._filled = False

    def push(self, x: np.ndarray) -> None:
        x = np.asarray(x, dtype=np.float32).ravel()
        n = x.shape[0]
        if n == 0:
            return
        if n >= self._cap:
            x = x[-self._cap :]
            n = self._cap
            self._buf[:] = x
            self._w = 0
            self._filled = True
            return
        space = self._cap - self._w
        if n <= space:
            self._buf[self._w : self._w + n] = x
            self._w = (self._w + n) % self._cap
        else:
            self._buf[self._w :] = x[:space]
            rest = n - space
            self._buf[:rest] = x[space:]
            self._w = rest
        if self._w == 0 or self._filled:
            self._filled = True

    def ordered_copy(self) -> np.ndarray:
        if not self._filled:
            return self._buf[: self._w].copy()
        return np.concatenate((self._buf[self._w :], self._buf[: self._w]))


@dataclass
class ClipJob:
    samples: np.ndarray
    peak_dbfs: float
    event_iso: str
    save_wav: bool


def _write_wav(path: Path, samples: np.ndarray, sample_rate: int) -> None:
    y = np.clip(samples.astype(np.float64, copy=False), -1.0, 1.0)
    pcm = (y * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm.tobytes())


def _random_suffix(length: int = 4) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=length))


def _events_log_timestamp(iso: str) -> str:
    """Time-of-day + offset in local zone for events.log (no calendar date)."""
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().isoformat().split("T", 1)[1]


def _clip_writer(
    q: queue.Queue[ClipJob | None],
    out_dir: Path,
    sample_rate: int,
    log_path: Path,
    header_written: threading.Event,
    log_lock: threading.Lock,
) -> None:
    while True:
        job = q.get()
        if job is None:
            return
        clip_path_str = ""
        if job.save_wav:
            dt = datetime.fromisoformat(job.event_iso.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            local = dt.astimezone()
            fname = (
                f"click_{local.strftime('%Y%m%d_%H%M%S')}"
                f"_{local.microsecond // 1000:03d}_{_random_suffix()}.wav"
            )
            wav_path = out_dir / fname
            try:
                _write_wav(wav_path, job.samples, sample_rate)
                clip_path_str = fname
            except OSError as e:
                print(f"click_logger: failed to write WAV: {e}", file=sys.stderr)

        log_ts = _events_log_timestamp(job.event_iso)
        line = f"{log_ts},{job.peak_dbfs:.3f},{clip_path_str}\n"
        with log_lock:
            if not header_written.is_set():
                idx = sd.default.device[0]
                dev = sd.query_devices(idx, "input")
                name = dev.get("name", "unknown")
                started = datetime.now().astimezone().isoformat()
                started_log = started.split("T", 1)[1]
                with log_path.open("a", encoding="utf-8") as lf:
                    lf.write(
                        f"# sample_rate={sample_rate} device_index={idx} "
                        f'device_name={name!r} started={started_log}\n'
                    )
                    lf.write("time_utc,peak_dbfs,wav_path\n")
                header_written.set()
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(line)
        msg = f"click_logger: {log_ts}  |  peak {job.peak_dbfs:.3f} dBFS"
        if clip_path_str:
            msg += f"  |  {clip_path_str}"
        print(msg, file=sys.stderr)
        q.task_done()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Log mic click/spike times; save short WAV per event unless disabled."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("click-logs"),
        help="Directory for events.log and click_*.wav (created if missing)",
    )
    parser.add_argument(
        "--no-wav",
        action="store_true",
        help="Log only; do not write per-event WAV files",
    )
    parser.add_argument(
        "--pre-ms",
        type=int,
        default=PRE_ROLL_MS,
        metavar="N",
        help=f"Pre-roll duration in ms (default: {PRE_ROLL_MS})",
    )
    parser.add_argument(
        "--post-ms",
        type=int,
        default=POST_ROLL_MS,
        metavar="N",
        help=f"Post-roll duration in ms (default: {POST_ROLL_MS})",
    )
    args = parser.parse_args()
    if args.pre_ms < 1:
        parser.error("--pre-ms must be >= 1")
    if args.post_ms < 1:
        parser.error("--post-ms must be >= 1")

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "events.log"
    rearm_below_db = THRESHOLD_DBFS - HYSTERESIS_DB

    try:
        dev = sd.query_devices(kind="input")
        sample_rate = int(round(float(dev["default_samplerate"])))
    except Exception as e:
        print(
            "click_logger: could not query default input device.\n"
            "  On macOS, allow Microphone access for this terminal/Python in\n"
            "  System Settings → Privacy & Security → Microphone.",
            file=sys.stderr,
        )
        print(f"  ({e})", file=sys.stderr)
        return 1

    blocksize = max(1, int(sample_rate * BLOCK_MS / 1000))
    pre_samples = max(1, int(sample_rate * args.pre_ms / 1000))
    post_samples = max(1, int(sample_rate * args.post_ms / 1000))

    clip_q: queue.Queue[ClipJob | None] = queue.Queue(maxsize=CLIP_QUEUE_MAX)
    header_written = threading.Event()
    log_lock = threading.Lock()
    writer = threading.Thread(
        target=_clip_writer,
        args=(clip_q, out_dir, sample_rate, log_path, header_written, log_lock),
        daemon=True,
    )
    writer.start()

    ring = RingBuffer(pre_samples)
    armed = True
    cooldown_until: float | None = None
    low_since: float | None = None
    capturing_post = False
    post_remaining = 0
    post_chunks: list[np.ndarray] = []
    pending_peak: float = THRESHOLD_DBFS
    pending_iso: str = ""

    lock = threading.Lock()

    def audio_callback(indata, frames, t, status) -> None:  # type: ignore[no-untyped-def]
        nonlocal armed, cooldown_until, low_since
        nonlocal capturing_post, post_remaining, post_chunks, pending_peak, pending_iso

        if status:
            print(f"click_logger: stream status: {status}", file=sys.stderr)

        mono = np.asarray(indata[:, 0], dtype=np.float32).copy()
        ring.push(mono)
        now = time.monotonic()
        db = peak_dbfs(mono)

        with lock:
            if capturing_post:
                take = min(post_remaining, mono.shape[0])
                if take > 0:
                    post_chunks.append(mono[:take].copy())
                    post_remaining -= take
                if post_remaining == 0:
                    pre = ring.ordered_copy()
                    post = (
                        np.concatenate(post_chunks)
                        if post_chunks
                        else np.zeros(0, dtype=np.float32)
                    )
                    clip = np.concatenate((pre, post))
                    post_chunks.clear()
                    capturing_post = False
                    job = ClipJob(
                        samples=clip,
                        peak_dbfs=pending_peak,
                        event_iso=pending_iso,
                        save_wav=not args.no_wav,
                    )
                    try:
                        clip_q.put_nowait(job)
                    except queue.Full:
                        print(
                            "click_logger: clip queue full; dropping one event "
                            "(disk may be slow)",
                            file=sys.stderr,
                        )
                return

            if not armed:
                if cooldown_until is not None and now < cooldown_until:
                    pass
                else:
                    cooldown_until = None
                    if db < rearm_below_db:
                        if low_since is None:
                            low_since = now
                    else:
                        low_since = None
                    if (
                        low_since is not None
                        and (now - low_since) * 1000.0 >= RELEASE_MS
                        and cooldown_until is None
                    ):
                        armed = True
                        low_since = None

            if armed and db >= THRESHOLD_DBFS:
                armed = False
                cooldown_until = now + COOLDOWN_MS / 1000.0
                low_since = None
                pending_peak = db
                pending_iso = datetime.now(timezone.utc).isoformat()
                capturing_post = True
                post_remaining = post_samples
                post_chunks.clear()

    try:
        with sd.InputStream(
            samplerate=sample_rate,
            blocksize=blocksize,
            dtype="float32",
            channels=CHANNELS,
            callback=audio_callback,
        ):
            print(
                f"click_logger: listening (threshold {THRESHOLD_DBFS} dBFS, "
                f"pre {args.pre_ms} ms / post {args.post_ms} ms, "
                f"log {log_path}) — Ctrl+C to stop",
                file=sys.stderr,
            )
            while True:
                time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nclick_logger: stopping…", file=sys.stderr)
    except sd.PortAudioError as e:
        print(
            "click_logger: audio error — check microphone permission and default input.\n"
            f"  {e}",
            file=sys.stderr,
        )
        clip_q.put(None)
        writer.join(timeout=2.0)
        return 1
    finally:
        clip_q.put(None)
        writer.join(timeout=5.0)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

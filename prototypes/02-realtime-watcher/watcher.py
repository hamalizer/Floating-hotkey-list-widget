#!/usr/bin/env python3
"""
Real-time File Watcher Daemon
=============================

A filesystem guardian that continuously monitors directories for common
hygiene issues inspired by Czkawka's detection capabilities. Runs as an
always-on daemon using only the Python standard library.

Detected issues
---------------
- Duplicate files        (SHA-256 hash comparison)
- Empty files/dirs       (zero-byte files, directories with no children)
- Extension mismatches   (magic-byte header vs. file extension)
- Temp / cache files     (common throwaway patterns)
- Problematic filenames  (special chars, excessive length)
- Suspiciously large     (configurable threshold, default 1 GiB)

Usage
-----
    python watcher.py /path/to/watch [/more/paths ...] \\
        [--interval SECONDS] [--quiet] [--log FILE] \\
        [--size-limit BYTES]

Press Ctrl+C to stop and print a summary report.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import logging
import os
import re
import signal
import struct
import sys
import threading
import time
from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# ANSI colour helpers
# ---------------------------------------------------------------------------

class _Ansi:
    """Thin wrapper around ANSI escape sequences for coloured terminal output."""

    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    RED     = "\033[91m"
    YELLOW  = "\033[93m"
    GREEN   = "\033[92m"
    CYAN    = "\033[96m"
    MAGENTA = "\033[95m"
    GREY    = "\033[90m"

    @staticmethod
    def supports_colour() -> bool:
        """Return *True* when the terminal likely supports ANSI colours."""
        if os.environ.get("NO_COLOR"):
            return False
        return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()

ANSI = _Ansi()
_USE_COLOUR: bool = ANSI.supports_colour()


def _c(code: str, text: str) -> str:
    """Wrap *text* in the given ANSI *code* if colour is supported."""
    if _USE_COLOUR:
        return f"{code}{text}{ANSI.RESET}"
    return text

# ---------------------------------------------------------------------------
# Severity levels
# ---------------------------------------------------------------------------

class Severity:
    """Simple severity levels with associated colour codes."""

    INFO     = "INFO"
    WARNING  = "WARNING"
    CRITICAL = "CRITICAL"

    _COLOURS = {
        "INFO":     ANSI.GREEN,
        "WARNING":  ANSI.YELLOW,
        "CRITICAL": ANSI.RED,
    }

    @classmethod
    def coloured(cls, level: str) -> str:
        return _c(cls._COLOURS.get(level, ""), level)

# ---------------------------------------------------------------------------
# Magic-byte signatures for extension-mismatch detection
# ---------------------------------------------------------------------------

# Each entry maps a human-readable type name to:
#   (offset, byte_signature, frozenset_of_valid_extensions)
#
# The detector reads the first N bytes of a file and checks whether any
# known signature matches.  If one does, it verifies that the file's actual
# extension is in the set of valid extensions for that type.

MAGIC_SIGNATURES: List[Tuple[str, int, bytes, frozenset]] = [
    # Images
    ("JPEG",  0, b"\xff\xd8\xff",              frozenset({".jpg", ".jpeg", ".jpe", ".jfif"})),
    ("PNG",   0, b"\x89PNG\r\n\x1a\n",         frozenset({".png"})),
    ("GIF",   0, b"GIF87a",                     frozenset({".gif"})),
    ("GIF",   0, b"GIF89a",                     frozenset({".gif"})),

    # Documents / archives
    ("PDF",   0, b"%PDF",                       frozenset({".pdf"})),
    ("ZIP",   0, b"PK\x03\x04",                frozenset({".zip", ".jar", ".docx", ".xlsx",
                                                           ".pptx", ".odt", ".epub", ".apk"})),

    # Audio / video
    ("MP3",   0, b"ID3",                        frozenset({".mp3"})),
    ("MP3",   0, b"\xff\xfb",                   frozenset({".mp3"})),
    ("MP3",   0, b"\xff\xf3",                   frozenset({".mp3"})),
    ("MP3",   0, b"\xff\xf2",                   frozenset({".mp3"})),
    ("MP4",   4, b"ftyp",                       frozenset({".mp4", ".m4a", ".m4v", ".mov"})),

    # Executables / scripts
    ("ELF",   0, b"\x7fELF",                    frozenset({".elf", ".so", ".o", ".bin", ""})),
    ("SHEBANG_PYTHON", 0, b"#!/usr/bin/env python", frozenset({".py"})),
    ("SHEBANG_PYTHON", 0, b"#!/usr/bin/python",     frozenset({".py"})),
    ("SHEBANG_SHELL",  0, b"#!/bin/bash",            frozenset({".sh", ".bash"})),
    ("SHEBANG_SHELL",  0, b"#!/bin/sh",              frozenset({".sh"})),
    ("SHEBANG_SHELL",  0, b"#!/usr/bin/env bash",    frozenset({".sh", ".bash"})),
    ("SHEBANG_SHELL",  0, b"#!/usr/bin/env sh",      frozenset({".sh"})),
]

# The maximum number of leading bytes we ever need to inspect.
_MAX_MAGIC_READ = max(offset + len(sig) for _, offset, sig, _ in MAGIC_SIGNATURES)

# ---------------------------------------------------------------------------
# Temp / cache filename patterns
# ---------------------------------------------------------------------------

_TEMP_PATTERNS: List[re.Pattern] = [
    re.compile(r"^\.~lock\."),          # LibreOffice lock files
    re.compile(r"~$"),                  # Editor backup / swap
    re.compile(r"\.swp$"),              # Vim swap
    re.compile(r"\.swo$"),              # Vim swap overflow
    re.compile(r"\.tmp$", re.I),        # Generic temp
    re.compile(r"\.temp$", re.I),       # Generic temp
    re.compile(r"\.bak$", re.I),        # Backup
    re.compile(r"\.cache$", re.I),      # Cache
    re.compile(r"^Thumbs\.db$", re.I),  # Windows thumbnails
    re.compile(r"^\.DS_Store$"),        # macOS metadata
    re.compile(r"^desktop\.ini$", re.I),# Windows folder config
    re.compile(r"\.pyc$"),              # Python bytecode
    re.compile(r"^__pycache__$"),       # Python cache dir name (used for dirs)
    re.compile(r"\.log$", re.I),        # Log files (often disposable)
    re.compile(r"^core\.\d+$"),         # Core dumps
]

# ---------------------------------------------------------------------------
# Problematic-filename patterns
# ---------------------------------------------------------------------------

_SPECIAL_CHAR_RE = re.compile(r"[^\w\s.\-]", re.UNICODE)
_MAX_FILENAME_LEN = 200  # bytes – conservative cross-platform limit

# ---------------------------------------------------------------------------
# Alert dataclass (plain dict for stdlib-only constraint)
# ---------------------------------------------------------------------------

def _make_alert(
    severity: str,
    category: str,
    message: str,
    path: str,
    details: str = "",
) -> dict:
    """Create an alert dictionary with a timestamp."""
    return {
        "time":     datetime.datetime.now().isoformat(timespec="seconds"),
        "severity": severity,
        "category": category,
        "message":  message,
        "path":     path,
        "details":  details,
    }

# ---------------------------------------------------------------------------
# Core: FileIndex  (in-memory hash-based file index)
# ---------------------------------------------------------------------------

class FileIndex:
    """Thread-safe in-memory index of file hashes for fast duplicate detection.

    The index maps SHA-256 hex digests to sets of absolute paths that share
    that hash.  A read-write lock (implemented with ``threading.Lock``) guards
    all mutations so that multiple watcher threads can update the index
    concurrently.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # hash  -> set of absolute paths
        self._hash_to_paths: Dict[str, Set[str]] = defaultdict(set)
        # path  -> hash  (reverse lookup for fast removal)
        self._path_to_hash: Dict[str, str] = {}

    # -- public API --------------------------------------------------------

    def add(self, path: str, file_hash: str) -> Optional[Set[str]]:
        """Register *path* with *file_hash*.

        Returns the set of **other** paths that share the same hash if a
        duplicate is detected, or ``None`` otherwise.
        """
        with self._lock:
            # If path was previously indexed with a different hash, remove it.
            old_hash = self._path_to_hash.get(path)
            if old_hash and old_hash != file_hash:
                self._hash_to_paths[old_hash].discard(path)

            self._path_to_hash[path] = file_hash
            bucket = self._hash_to_paths[file_hash]
            bucket.add(path)
            if len(bucket) > 1:
                return bucket - {path}
            return None

    def remove(self, path: str) -> None:
        """Remove *path* from the index (e.g. when deleted)."""
        with self._lock:
            h = self._path_to_hash.pop(path, None)
            if h:
                self._hash_to_paths[h].discard(path)
                if not self._hash_to_paths[h]:
                    del self._hash_to_paths[h]

    def known(self, path: str) -> bool:
        with self._lock:
            return path in self._path_to_hash

    def all_duplicates(self) -> List[Tuple[str, Set[str]]]:
        """Return a list of (hash, paths) for every group with >1 file."""
        with self._lock:
            return [
                (h, set(paths))
                for h, paths in self._hash_to_paths.items()
                if len(paths) > 1
            ]

    @property
    def total_files(self) -> int:
        with self._lock:
            return len(self._path_to_hash)

# ---------------------------------------------------------------------------
# Hashing helper
# ---------------------------------------------------------------------------

def _hash_file(path: str, block_size: int = 1 << 16) -> Optional[str]:
    """Return the SHA-256 hex digest for *path*, or None on error."""
    sha = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            while True:
                chunk = fh.read(block_size)
                if not chunk:
                    break
                sha.update(chunk)
    except (OSError, PermissionError):
        return None
    return sha.hexdigest()

# ---------------------------------------------------------------------------
# Detection helpers
# ---------------------------------------------------------------------------

def _is_temp_or_cache(name: str) -> bool:
    """Return True if *name* matches a known temp/cache pattern."""
    return any(p.search(name) for p in _TEMP_PATTERNS)


def _has_problematic_name(name: str) -> Optional[str]:
    """Return a human-readable reason if *name* is problematic, else None."""
    if len(name.encode("utf-8", errors="replace")) > _MAX_FILENAME_LEN:
        return f"Filename is {len(name.encode('utf-8'))} bytes (limit {_MAX_FILENAME_LEN})"
    special = _SPECIAL_CHAR_RE.findall(name)
    if special:
        chars = ", ".join(repr(c) for c in set(special))
        return f"Contains special characters: {chars}"
    return None


def _check_extension_mismatch(path: str) -> Optional[Tuple[str, str]]:
    """Check magic bytes vs. extension.

    Returns ``(detected_type, actual_ext)`` when there is a mismatch, or
    ``None`` when everything looks fine (or the file is unreadable / too
    small to determine).
    """
    try:
        with open(path, "rb") as fh:
            header = fh.read(_MAX_MAGIC_READ)
    except (OSError, PermissionError):
        return None

    if len(header) < 2:
        return None  # too small to match anything

    _, ext = os.path.splitext(path)
    ext = ext.lower()

    for type_name, offset, sig, valid_exts in MAGIC_SIGNATURES:
        end = offset + len(sig)
        if len(header) >= end and header[offset:end] == sig:
            if ext not in valid_exts:
                return (type_name, ext)
            # Matched a valid extension for this type; stop checking.
            return None

    return None

# ---------------------------------------------------------------------------
# AlertManager
# ---------------------------------------------------------------------------

class AlertManager:
    """Collects alerts, optionally writes to a log file, and prints to the
    terminal with colour-coded severity.

    In *quiet* mode alerts are only written to the log file (if configured)
    and stored internally for the summary report — nothing is printed to
    stdout.
    """

    def __init__(self, quiet: bool = False, log_path: Optional[str] = None) -> None:
        self._quiet = quiet
        self._lock = threading.Lock()
        self._alerts: List[dict] = []
        self._counts: Dict[str, int] = defaultdict(int)
        self._logger: Optional[logging.Logger] = None

        if log_path:
            self._logger = logging.getLogger("watcher")
            self._logger.setLevel(logging.DEBUG)
            handler = logging.FileHandler(log_path, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s"))
            self._logger.addHandler(handler)

    # -- public API --------------------------------------------------------

    def emit(self, alert: dict) -> None:
        """Record and optionally display an alert."""
        with self._lock:
            self._alerts.append(alert)
            self._counts[alert["severity"]] += 1

        line = self._format(alert)

        if self._logger:
            self._logger.info(line if not _USE_COLOUR else self._format_plain(alert))

        if not self._quiet:
            print(line, flush=True)

    @property
    def alerts(self) -> List[dict]:
        with self._lock:
            return list(self._alerts)

    @property
    def counts(self) -> Dict[str, int]:
        with self._lock:
            return dict(self._counts)

    # -- formatting --------------------------------------------------------

    @staticmethod
    def _format(alert: dict) -> str:
        sev = Severity.coloured(alert["severity"])
        ts  = _c(ANSI.GREY, alert["time"])
        cat = _c(ANSI.CYAN, f"[{alert['category']}]")
        msg = alert["message"]
        path = _c(ANSI.MAGENTA, alert["path"])
        det = ""
        if alert.get("details"):
            det = _c(ANSI.GREY, f"  ({alert['details']})")
        return f"{ts}  {sev:<20s}  {cat:<35s}  {msg}  {path}{det}"

    @staticmethod
    def _format_plain(alert: dict) -> str:
        return (
            f"{alert['severity']:<8s}  [{alert['category']}]  "
            f"{alert['message']}  {alert['path']}"
            + (f"  ({alert['details']})" if alert.get("details") else "")
        )

# ---------------------------------------------------------------------------
# DirectoryWatcher – one per watched root, runs in its own thread
# ---------------------------------------------------------------------------

class DirectoryWatcher:
    """Polls a single directory tree and emits alerts through *alert_mgr*.

    Parameters
    ----------
    root : str
        Absolute path of the directory to watch.
    index : FileIndex
        Shared in-memory file index for duplicate detection.
    alert_mgr : AlertManager
        Shared alert manager.
    interval : float
        Seconds between successive polls.
    size_limit : int
        Files larger than this (in bytes) trigger a CRITICAL alert.
    """

    def __init__(
        self,
        root: str,
        index: FileIndex,
        alert_mgr: AlertManager,
        interval: float = 2.0,
        size_limit: int = 1 << 30,  # 1 GiB
    ) -> None:
        self.root = os.path.abspath(root)
        self.index = index
        self.alerts = alert_mgr
        self.interval = interval
        self.size_limit = size_limit

        # Snapshot of known paths from the previous poll cycle.
        self._known_paths: Set[str] = set()
        # Tracks directories already alerted on (empty-dir, temp-cache dir)
        # so we only alert once per directory.
        self._alerted_dirs: Set[str] = set()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Start polling in a background daemon thread."""
        self._thread = threading.Thread(
            target=self._run,
            name=f"watcher-{self.root}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """Signal the polling loop to stop and wait for the thread."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=self.interval + 1)

    # -- main loop ---------------------------------------------------------

    def _run(self) -> None:
        """Polling loop executed in the watcher thread."""
        # Initial full scan (quiet – we only alert on *changes*).
        self._full_scan(initial=True)
        while not self._stop_event.is_set():
            self._stop_event.wait(self.interval)
            if self._stop_event.is_set():
                break
            self._full_scan(initial=False)

    # -- scanning ----------------------------------------------------------

    def _full_scan(self, initial: bool = False) -> None:
        """Walk the directory tree and run all detectors.

        On the *initial* scan we silently index everything.  Subsequent scans
        only alert on newly-appearing issues.
        """
        current_paths: Set[str] = set()

        for dirpath, dirnames, filenames in os.walk(self.root):
            # --- Check for empty directories ---------------------------------
            if not initial and not dirnames and not filenames:
                _key = ("empty-dir", dirpath)
                if _key not in self._alerted_dirs:
                    self._alerted_dirs.add(_key)
                    self.alerts.emit(_make_alert(
                        Severity.INFO,
                        "empty-dir",
                        "Empty directory detected",
                        dirpath,
                    ))

            # --- Check directory names themselves ----------------------------
            dirname = os.path.basename(dirpath)
            if _is_temp_or_cache(dirname) and not initial:
                _key = ("temp-dir", dirpath)
                if _key not in self._alerted_dirs:
                    self._alerted_dirs.add(_key)
                    self.alerts.emit(_make_alert(
                        Severity.WARNING,
                        "temp-cache",
                        "Temp/cache directory detected",
                        dirpath,
                    ))

            for fname in filenames:
                fpath = os.path.join(dirpath, fname)
                current_paths.add(fpath)

                # Skip if we already know this path from a prior cycle and
                # it hasn't been modified.
                if fpath in self._known_paths:
                    try:
                        st = os.stat(fpath)
                    except OSError:
                        continue
                    # We rely on mtime to decide whether to re-check.
                    # (A more advanced watcher could store mtime snapshots.)
                    # For simplicity we re-check everything each cycle
                    # -- the hash index makes duplicate detection cheap.
                    pass  # fall through to checks

                try:
                    st = os.stat(fpath)
                except OSError:
                    continue

                is_new = fpath not in self._known_paths

                # 1. Empty files ------------------------------------------
                if st.st_size == 0 and is_new and not initial:
                    self.alerts.emit(_make_alert(
                        Severity.INFO,
                        "empty-file",
                        "Empty file created",
                        fpath,
                    ))

                # 2. Suspiciously large files -----------------------------
                if st.st_size > self.size_limit and is_new and not initial:
                    human = _human_size(st.st_size)
                    self.alerts.emit(_make_alert(
                        Severity.CRITICAL,
                        "large-file",
                        f"Suspiciously large file ({human})",
                        fpath,
                    ))

                # 3. Temp / cache files -----------------------------------
                if _is_temp_or_cache(fname) and is_new and not initial:
                    self.alerts.emit(_make_alert(
                        Severity.WARNING,
                        "temp-cache",
                        "Temp/cache file detected",
                        fpath,
                    ))

                # 4. Problematic filenames --------------------------------
                reason = _has_problematic_name(fname)
                if reason and is_new and not initial:
                    self.alerts.emit(_make_alert(
                        Severity.WARNING,
                        "bad-name",
                        "Problematic filename",
                        fpath,
                        details=reason,
                    ))

                # 5. Extension mismatch -----------------------------------
                if is_new and not initial:
                    mismatch = _check_extension_mismatch(fpath)
                    if mismatch:
                        detected_type, actual_ext = mismatch
                        self.alerts.emit(_make_alert(
                            Severity.WARNING,
                            "ext-mismatch",
                            f"Extension mismatch: content is {detected_type}, "
                            f"extension is '{actual_ext or '(none)'}'",
                            fpath,
                        ))

                # 6. Duplicate detection ----------------------------------
                if st.st_size > 0:
                    fhash = _hash_file(fpath)
                    if fhash:
                        dupes = self.index.add(fpath, fhash)
                        if dupes and is_new and not initial:
                            other = next(iter(dupes))
                            self.alerts.emit(_make_alert(
                                Severity.CRITICAL,
                                "duplicate",
                                "Duplicate file detected",
                                fpath,
                                details=f"same content as {other}",
                            ))

        # Detect deletions and clean up the index.
        removed = self._known_paths - current_paths
        for rpath in removed:
            self.index.remove(rpath)

        self._known_paths = current_paths

# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def _human_size(n: int) -> str:
    """Return a human-friendly string for *n* bytes."""
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024  # type: ignore[assignment]
    return f"{n:.1f} PiB"

# ---------------------------------------------------------------------------
# Summary report (printed on SIGINT)
# ---------------------------------------------------------------------------

def _print_summary(
    alert_mgr: AlertManager,
    index: FileIndex,
    start_time: float,
    watched_dirs: List[str],
) -> None:
    elapsed = time.time() - start_time
    hrs, rem = divmod(int(elapsed), 3600)
    mins, secs = divmod(rem, 60)

    print()
    print(_c(ANSI.BOLD, "=" * 72))
    print(_c(ANSI.BOLD, "  WATCHER SUMMARY REPORT"))
    print(_c(ANSI.BOLD, "=" * 72))
    print()
    print(f"  Uptime .............. {hrs:02d}:{mins:02d}:{secs:02d}")
    print(f"  Watched directories . {len(watched_dirs)}")
    for d in watched_dirs:
        print(f"                        - {d}")
    print(f"  Indexed files ....... {index.total_files}")
    print()

    counts = alert_mgr.counts
    total = sum(counts.values())
    print(f"  Total alerts ........ {total}")
    for sev in (Severity.CRITICAL, Severity.WARNING, Severity.INFO):
        cnt = counts.get(sev, 0)
        print(f"    {Severity.coloured(sev):<20s}  {cnt}")
    print()

    dup_groups = index.all_duplicates()
    if dup_groups:
        print(_c(ANSI.BOLD, "  Duplicate groups:"))
        for h, paths in dup_groups[:20]:  # cap output
            print(f"    SHA-256 {h[:16]}...  ({len(paths)} files)")
            for p in sorted(paths):
                print(f"      {p}")
        if len(dup_groups) > 20:
            print(f"    ... and {len(dup_groups) - 20} more groups")
        print()

    # Category breakdown
    cat_counts: Dict[str, int] = defaultdict(int)
    for a in alert_mgr.alerts:
        cat_counts[a["category"]] += 1
    if cat_counts:
        print(_c(ANSI.BOLD, "  Alerts by category:"))
        for cat, cnt in sorted(cat_counts.items(), key=lambda x: -x[1]):
            print(f"    {cat:<20s}  {cnt}")
        print()

    print(_c(ANSI.BOLD, "=" * 72))
    print()

# ---------------------------------------------------------------------------
# Startup banner
# ---------------------------------------------------------------------------

_BANNER = r"""
  _____ _ _       __        __    _       _
 |  ___(_) | ___  \ \      / /_ _| |_ ___| |__   ___ _ __
 | |_  | | |/ _ \  \ \ /\ / / _` | __/ __| '_ \ / _ \ '__|
 |  _| | | |  __/   \ V  V / (_| | || (__| | | |  __/ |
 |_|   |_|_|\___|    \_/\_/ \__,_|\__\___|_| |_|\___|_|

 Real-time Filesystem Guardian
 Inspired by Czkawka  |  stdlib-only  |  Ctrl+C for summary
"""

# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Real-time File Watcher daemon — an always-on filesystem guardian.",
    )
    p.add_argument(
        "directories",
        nargs="+",
        metavar="DIR",
        help="One or more directories to watch.",
    )
    p.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="Polling interval in seconds (default: 2).",
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Quiet-hours mode: log only, suppress terminal output.",
    )
    p.add_argument(
        "--log",
        metavar="FILE",
        default=None,
        help="Path to a log file (optional).",
    )
    p.add_argument(
        "--size-limit",
        type=int,
        default=1 << 30,
        metavar="BYTES",
        help="Alert on files larger than this many bytes (default: 1 GiB).",
    )
    return p


def main(argv: Optional[List[str]] = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    # Validate directories.
    watch_dirs: List[str] = []
    for d in args.directories:
        d = os.path.abspath(d)
        if not os.path.isdir(d):
            parser.error(f"Not a directory: {d}")
        watch_dirs.append(d)

    # Print startup banner.
    print(_c(ANSI.CYAN, _BANNER))
    print(f"  Watching {len(watch_dirs)} director{'y' if len(watch_dirs) == 1 else 'ies'}:")
    for d in watch_dirs:
        print(f"    {_c(ANSI.MAGENTA, d)}")
    print(f"  Polling interval: {args.interval}s")
    if args.quiet:
        print(f"  Mode: {_c(ANSI.YELLOW, 'QUIET (log-only)')}")
    if args.log:
        print(f"  Log file: {args.log}")
    print()
    print(_c(ANSI.GREY, "  Press Ctrl+C to stop and print summary report."))
    print()

    # Shared state.
    index = FileIndex()
    alert_mgr = AlertManager(quiet=args.quiet, log_path=args.log)
    start_time = time.time()

    # Spin up one watcher thread per directory.
    watchers: List[DirectoryWatcher] = []
    for d in watch_dirs:
        w = DirectoryWatcher(
            root=d,
            index=index,
            alert_mgr=alert_mgr,
            interval=args.interval,
            size_limit=args.size_limit,
        )
        w.start()
        watchers.append(w)

    # Handle SIGINT (Ctrl+C) gracefully.
    shutdown = threading.Event()

    def _on_sigint(signum, frame):  # noqa: ANN001, ANN201
        shutdown.set()

    signal.signal(signal.SIGINT, _on_sigint)

    # Block the main thread until shutdown is requested.
    try:
        while not shutdown.is_set():
            shutdown.wait(timeout=0.5)
    except KeyboardInterrupt:
        pass

    # Stop all watchers.
    for w in watchers:
        w.stop()

    # Print summary.
    _print_summary(alert_mgr, index, start_time, watch_dirs)


if __name__ == "__main__":
    main()

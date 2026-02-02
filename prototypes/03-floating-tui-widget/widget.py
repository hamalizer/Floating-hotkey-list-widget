#!/usr/bin/env python3
"""
Floating TUI Widget - A curses-based terminal overlay for filesystem analysis.
Reimagines Czkawka as a floating terminal panel with multiple views.

Usage: python3 widget.py [optional-path]
"""

import curses
import hashlib
import itertools
import os
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def fmt_size(n):
    """Return a human-friendly file-size string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024.0:
            if unit == "B":
                return f"{int(n)} {unit}"
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} PB"


def short_path(p, max_len=60):
    """Truncate a path to *max_len* characters with an ellipsis."""
    s = str(p)
    if len(s) <= max_len:
        return s
    return "..." + s[-(max_len - 3):]


def file_preview(path, max_bytes=256):
    """Return a best-effort textual preview of a file's first bytes."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(max_bytes)
        try:
            text = raw.decode("utf-8", errors="replace")
        except Exception:
            text = raw.decode("latin-1", errors="replace")
        # Replace non-printable chars with dots
        cleaned = []
        for ch in text:
            if ch in ("\n", "\r", "\t") or (32 <= ord(ch) < 127):
                cleaned.append(ch)
            else:
                cleaned.append(".")
        return "".join(cleaned)
    except Exception as exc:
        return f"(cannot preview: {exc})"


# ---------------------------------------------------------------------------
# Scanner - runs in a background thread
# ---------------------------------------------------------------------------

class ScanResult:
    """Container for everything the scanner discovers."""

    def __init__(self):
        self.total_files = 0
        self.total_dirs = 0
        self.total_size = 0
        self.duplicates = []          # list of (hash, size, [paths])
        self.big_files = []           # list of (path, size)
        self.empty_files = []         # list of path
        self.empty_dirs = []          # list of path
        self.recent_files = []        # list of (path, mtime, size)
        self.ext_stats = defaultdict(lambda: [0, 0])  # ext -> [count, size]
        self.scan_dir = ""
        self.errors = 0


class Scanner:
    """Walks a directory tree and populates a ScanResult."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.result = ScanResult()
        self.result.scan_dir = str(self.root)
        self.progress_text = "Preparing..."
        self.scanning = False
        self.done = False
        self._thread = None

    def start(self):
        self.scanning = True
        self.done = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    # ---- internal -----------------------------------------------------------

    def _run(self):
        res = self.result
        hash_map = defaultdict(list)   # (size, partial_hash) -> [paths]
        all_files = []

        # Phase 1: walk
        self.progress_text = "Walking directory tree..."
        try:
            for dirpath, dirnames, filenames in os.walk(self.root, followlinks=False):
                res.total_dirs += 1
                if not filenames and not dirnames:
                    res.empty_dirs.append(dirpath)
                for fn in filenames:
                    fp = os.path.join(dirpath, fn)
                    try:
                        st = os.lstat(fp)
                    except OSError:
                        res.errors += 1
                        continue
                    if not (st.st_mode & 0o170000 == 0o100000):  # regular file
                        continue
                    size = st.st_size
                    mtime = st.st_mtime
                    res.total_files += 1
                    res.total_size += size

                    ext = os.path.splitext(fn)[1].lower() or "(none)"
                    res.ext_stats[ext][0] += 1
                    res.ext_stats[ext][1] += size

                    all_files.append((fp, size, mtime))

                    if size == 0:
                        res.empty_files.append(fp)
                    else:
                        hash_map[size].append(fp)

                    self.progress_text = f"Scanning: {short_path(fp, 50)}"
        except PermissionError:
            res.errors += 1

        # Phase 2: find duplicates by hashing files that share the same size
        self.progress_text = "Detecting duplicates..."
        dup_groups = {}
        candidates = {sz: paths for sz, paths in hash_map.items() if len(paths) > 1}
        for sz, paths in candidates.items():
            by_hash = defaultdict(list)
            for p in paths:
                h = self._hash_file(p)
                if h:
                    by_hash[h].append(p)
            for h, group in by_hash.items():
                if len(group) > 1:
                    dup_groups[(h, sz)] = group

        res.duplicates = sorted(
            [(h, sz, grp) for (h, sz), grp in dup_groups.items()],
            key=lambda x: x[1] * len(x[2]),
            reverse=True,
        )

        # Phase 3: big files
        self.progress_text = "Ranking files..."
        all_files.sort(key=lambda x: x[1], reverse=True)
        res.big_files = [(p, s) for p, s, _ in all_files[:50]]

        # Phase 4: recent files (last 7 days)
        now = time.time()
        week_ago = now - 7 * 86400
        recents = [(p, m, s) for p, s, m in all_files if m >= week_ago]
        recents.sort(key=lambda x: x[1], reverse=True)
        res.recent_files = recents[:100]

        self.progress_text = "Scan complete."
        self.scanning = False
        self.done = True

    def _hash_file(self, path, chunk=8192):
        try:
            h = hashlib.md5()
            with open(path, "rb") as fh:
                while True:
                    data = fh.read(chunk)
                    if not data:
                        break
                    h.update(data)
            return h.hexdigest()
        except Exception:
            self.result.errors += 1
            return None


# ---------------------------------------------------------------------------
# Curses UI
# ---------------------------------------------------------------------------

PANELS = ["Dashboard", "Duplicates", "Big Files", "Empty", "Recent", "Actions"]

ACTIONS = [
    ("Remove empty files", "empty_files"),
    ("Remove empty directories", "empty_dirs"),
    ("Delete selected duplicate group", "dup_selected"),
    ("Rescan directory", "rescan"),
]

SPINNER = list("|/-\\")


class TUI:
    """Main curses application."""

    def __init__(self, stdscr, scan_root):
        self.stdscr = stdscr
        self.scan_root = scan_root
        self.scanner = Scanner(scan_root)
        self.scanner.start()

        self.panel_idx = 0
        self.scroll = {}          # panel -> scroll offset
        self.cursor = {}          # panel -> cursor position (relative to data)
        for p in PANELS:
            self.scroll[p] = 0
            self.cursor[p] = 0

        self.show_help = False
        self.show_preview = False
        self.preview_path = None
        self.message = ""
        self.message_time = 0
        self.tick = 0

        self._init_colors()

    # ---- colour setup -------------------------------------------------------

    def _init_colors(self):
        curses.start_color()
        curses.use_default_colors()
        # 1=cyan border, 2=green stats, 3=red warning, 4=yellow highlight,
        # 5=white on blue (status), 6=black on cyan (tab active), 7=dim
        try:
            curses.init_pair(1, curses.COLOR_CYAN, -1)
            curses.init_pair(2, curses.COLOR_GREEN, -1)
            curses.init_pair(3, curses.COLOR_RED, -1)
            curses.init_pair(4, curses.COLOR_YELLOW, -1)
            curses.init_pair(5, curses.COLOR_WHITE, curses.COLOR_BLUE)
            curses.init_pair(6, curses.COLOR_BLACK, curses.COLOR_CYAN)
            curses.init_pair(7, curses.COLOR_WHITE, -1)
        except Exception:
            pass
        self.C_BORDER = curses.color_pair(1) | curses.A_BOLD
        self.C_STAT = curses.color_pair(2)
        self.C_WARN = curses.color_pair(3) | curses.A_BOLD
        self.C_HIGH = curses.color_pair(4)
        self.C_STATUS = curses.color_pair(5)
        self.C_TAB_ACT = curses.color_pair(6) | curses.A_BOLD
        self.C_DIM = curses.color_pair(7) | curses.A_DIM

    # ---- geometry -----------------------------------------------------------

    def _box(self):
        """Return (y, x, h, w) for the floating window, respecting terminal size."""
        rows, cols = self.stdscr.getmaxyx()
        margin_y = max(1, rows // 12)
        margin_x = max(2, cols // 10)
        h = rows - margin_y * 2
        w = cols - margin_x * 2
        if h < 10:
            h = min(rows, 10)
            margin_y = max(0, (rows - h) // 2)
        if w < 40:
            w = min(cols, 40)
            margin_x = max(0, (cols - w) // 2)
        return margin_y, margin_x, h, w

    # ---- drawing primitives -------------------------------------------------

    def _safe(self, y, x, text, attr=0, max_w=None):
        rows, cols = self.stdscr.getmaxyx()
        if y < 0 or y >= rows or x < 0 or x >= cols:
            return
        if max_w is not None:
            text = text[:max_w]
        avail = cols - x
        if avail <= 0:
            return
        text = text[:avail]
        try:
            self.stdscr.addnstr(y, x, text, avail, attr)
        except curses.error:
            pass

    def _hline(self, y, x, ch, n, attr=0):
        for i in range(n):
            self._safe(y, x + i, ch, attr)

    def _vline(self, y, x, ch, n, attr=0):
        for i in range(n):
            self._safe(y + i, x, ch, attr)

    def _draw_box(self, by, bx, bh, bw):
        """Draw the outer floating frame."""
        a = self.C_BORDER
        # corners
        self._safe(by, bx, "+", a)
        self._safe(by, bx + bw - 1, "+", a)
        self._safe(by + bh - 1, bx, "+", a)
        self._safe(by + bh - 1, bx + bw - 1, "+", a)
        # edges
        self._hline(by, bx + 1, "-", bw - 2, a)
        self._hline(by + bh - 1, bx + 1, "-", bw - 2, a)
        self._vline(by + 1, bx, "|", bh - 2, a)
        self._vline(by + 1, bx + bw - 1, "|", bh - 2, a)
        # title
        title = " Floating TUI Widget "
        tx = bx + (bw - len(title)) // 2
        self._safe(by, tx, title, a)

    # ---- tab bar ------------------------------------------------------------

    def _draw_tabs(self, y, x, w):
        cx = x
        for i, name in enumerate(PANELS):
            label = f" {name} "
            if i == self.panel_idx:
                self._safe(y, cx, label, self.C_TAB_ACT)
            else:
                self._safe(y, cx, label, self.C_DIM)
            cx += len(label)
            if cx - x >= w - 2:
                break

    # ---- status bar ---------------------------------------------------------

    def _draw_status(self, y, x, w):
        spin = ""
        if self.scanner.scanning:
            spin = SPINNER[self.tick % len(SPINNER)] + " "
        left = f" {spin}{self.scanner.progress_text}"

        # Transient message
        if self.message and time.time() - self.message_time < 3:
            left = f" {self.message}"

        right = f"Dir: {short_path(self.scan_root, w // 3)} "
        pad = w - len(left) - len(right)
        if pad < 0:
            pad = 0
        bar = left + " " * pad + right
        self._safe(y, x, bar[:w], self.C_STATUS)

    # ---- helper: bar chart --------------------------------------------------

    def _bar(self, fraction, width):
        filled = int(fraction * width)
        return "#" * filled + "-" * (width - filled)

    # ---- panel renderers ----------------------------------------------------

    def _content_area(self, by, bx, bh, bw):
        """Return (y_start, x_start, height, width) of the inner content area."""
        return by + 3, bx + 2, bh - 5, bw - 4

    def _draw_dashboard(self, cy, cx, ch, cw):
        res = self.scanner.result
        lines = []
        lines.append(("OVERVIEW", self.C_HIGH))
        lines.append((f"  Total files : {res.total_files:,}", self.C_STAT))
        lines.append((f"  Total dirs  : {res.total_dirs:,}", self.C_STAT))
        lines.append((f"  Total size  : {fmt_size(res.total_size)}", self.C_STAT))
        lines.append((f"  Errors      : {res.errors}", self.C_WARN if res.errors else self.C_DIM))
        lines.append(("", 0))

        # Storage bar
        lines.append(("STORAGE", self.C_HIGH))
        if res.total_size > 0:
            bar_w = max(10, cw - 30)
            lines.append((f"  [{self._bar(1.0, bar_w)}] {fmt_size(res.total_size)}", self.C_STAT))
        lines.append(("", 0))

        # Top extensions
        lines.append(("TOP FILE TYPES", self.C_HIGH))
        exts = sorted(res.ext_stats.items(), key=lambda x: x[1][1], reverse=True)[:8]
        if exts and res.total_size > 0:
            bar_w = max(10, cw - 40)
            for ext, (cnt, sz) in exts:
                frac = sz / res.total_size
                lines.append(
                    (f"  {ext:>8s} [{self._bar(frac, bar_w)}] {fmt_size(sz):>10s} ({cnt})", self.C_STAT)
                )
        lines.append(("", 0))

        # Issues summary
        lines.append(("ISSUES FOUND", self.C_HIGH))
        n_dup = sum(len(g) - 1 for _, _, g in res.duplicates)
        dup_waste = sum(sz * (len(g) - 1) for _, sz, g in res.duplicates)
        lines.append((f"  Duplicate copies : {n_dup:,}  (wasted {fmt_size(dup_waste)})", self.C_WARN if n_dup else self.C_DIM))
        lines.append((f"  Empty files      : {len(res.empty_files):,}", self.C_WARN if res.empty_files else self.C_DIM))
        lines.append((f"  Empty dirs       : {len(res.empty_dirs):,}", self.C_WARN if res.empty_dirs else self.C_DIM))

        self._render_lines(lines, cy, cx, ch, cw, "Dashboard")

    def _draw_duplicates(self, cy, cx, ch, cw):
        res = self.scanner.result
        lines = []
        if not res.duplicates:
            lines.append(("No duplicates detected." if self.scanner.done else "Scanning...", self.C_DIM))
        else:
            for idx, (h, sz, group) in enumerate(res.duplicates):
                prefix = ">> " if idx == self.cursor["Duplicates"] else "   "
                attr = self.C_HIGH if idx == self.cursor["Duplicates"] else self.C_STAT
                lines.append((f"{prefix}Group #{idx+1}  size={fmt_size(sz)}  copies={len(group)}  hash={h[:12]}", attr))
                for p in group:
                    lines.append((f"      {short_path(p, cw - 8)}", self.C_DIM))
                lines.append(("", 0))
        self._render_lines(lines, cy, cx, ch, cw, "Duplicates")

    def _draw_big_files(self, cy, cx, ch, cw):
        res = self.scanner.result
        lines = []
        top = res.big_files[:20]
        if not top:
            lines.append(("No files found yet." if not self.scanner.done else "Directory is empty.", self.C_DIM))
        else:
            max_sz = top[0][1] if top else 1
            bar_w = max(5, cw - 50)
            for idx, (p, sz) in enumerate(top):
                prefix = ">> " if idx == self.cursor["Big Files"] else "   "
                attr = self.C_HIGH if idx == self.cursor["Big Files"] else self.C_STAT
                frac = sz / max_sz if max_sz else 0
                lines.append((f"{prefix}{fmt_size(sz):>10s} [{self._bar(frac, bar_w)}] {short_path(p, cw - bar_w - 18)}", attr))
        self._render_lines(lines, cy, cx, ch, cw, "Big Files")

    def _draw_empty(self, cy, cx, ch, cw):
        res = self.scanner.result
        lines = []
        lines.append(("EMPTY FILES", self.C_HIGH))
        if res.empty_files:
            for idx, p in enumerate(res.empty_files[:50]):
                prefix = ">> " if idx == self.cursor["Empty"] else "   "
                attr = self.C_HIGH if idx == self.cursor["Empty"] else self.C_DIM
                lines.append((f"{prefix}{short_path(p, cw - 6)}", attr))
        else:
            lines.append(("  (none)", self.C_DIM))
        lines.append(("", 0))
        lines.append(("EMPTY DIRECTORIES", self.C_HIGH))
        ef_count = len(res.empty_files)
        if res.empty_dirs:
            for idx, p in enumerate(res.empty_dirs[:50]):
                real_idx = ef_count + 1 + idx  # offset past the files section header
                lines.append((f"   {short_path(p, cw - 6)}", self.C_DIM))
        else:
            lines.append(("  (none)", self.C_DIM))
        self._render_lines(lines, cy, cx, ch, cw, "Empty")

    def _draw_recent(self, cy, cx, ch, cw):
        res = self.scanner.result
        lines = []
        if not res.recent_files:
            lines.append(("No recently modified files." if self.scanner.done else "Scanning...", self.C_DIM))
        else:
            now = time.time()
            for idx, (p, mt, sz) in enumerate(res.recent_files[:40]):
                prefix = ">> " if idx == self.cursor["Recent"] else "   "
                attr = self.C_HIGH if idx == self.cursor["Recent"] else self.C_STAT
                age = now - mt
                if age < 3600:
                    ago = f"{int(age/60)}m ago"
                elif age < 86400:
                    ago = f"{int(age/3600)}h ago"
                else:
                    ago = f"{int(age/86400)}d ago"
                lines.append((f"{prefix}{ago:>8s}  {fmt_size(sz):>10s}  {short_path(p, cw - 26)}", attr))
        self._render_lines(lines, cy, cx, ch, cw, "Recent")

    def _draw_actions(self, cy, cx, ch, cw):
        lines = []
        lines.append(("QUICK ACTIONS", self.C_HIGH))
        lines.append(("", 0))
        for idx, (label, _key) in enumerate(ACTIONS):
            prefix = ">> " if idx == self.cursor["Actions"] else "   "
            attr = self.C_HIGH if idx == self.cursor["Actions"] else self.C_STAT
            lines.append((f"{prefix}[{idx+1}] {label}", attr))
        lines.append(("", 0))
        lines.append(("Press Enter to execute the selected action.", self.C_DIM))
        self._render_lines(lines, cy, cx, ch, cw, "Actions")

    # ---- generic scrollable line renderer -----------------------------------

    def _render_lines(self, lines, cy, cx, ch, cw, panel):
        offset = self.scroll[panel]
        for i in range(ch):
            li = offset + i
            if li < len(lines):
                text, attr = lines[li]
                self._safe(cy + i, cx, text[:cw], attr)

    # ---- help overlay -------------------------------------------------------

    def _draw_help(self, by, bx, bh, bw):
        lines = [
            "KEYBOARD SHORTCUTS",
            "",
            "  Tab / Shift+Tab   Switch panels",
            "  Up / Down         Move cursor / scroll",
            "  Enter             Select / execute action",
            "  s                 Rescan directory",
            "  d                 Delete selected item",
            "  p                 Toggle file preview",
            "  ?                 Toggle this help",
            "  q                 Quit",
            "",
            "Press any key to close.",
        ]
        hy = by + (bh - len(lines)) // 2
        hw = max(len(l) for l in lines) + 4
        hx = bx + (bw - hw) // 2
        # background
        for i in range(len(lines) + 2):
            self._safe(hy + i, hx, " " * hw, self.C_STATUS)
        for i, l in enumerate(lines):
            self._safe(hy + 1 + i, hx + 2, l, self.C_STATUS)

    # ---- file preview overlay -----------------------------------------------

    def _draw_preview(self, by, bx, bh, bw):
        if not self.preview_path:
            return
        pw = min(bw - 8, 70)
        ph = min(bh - 6, 16)
        px = bx + (bw - pw) // 2
        py = by + (bh - ph) // 2
        # frame
        self._safe(py, px, "+" + "-" * (pw - 2) + "+", self.C_BORDER)
        for i in range(1, ph - 1):
            self._safe(py + i, px, "|" + " " * (pw - 2) + "|", self.C_BORDER)
        self._safe(py + ph - 1, px, "+" + "-" * (pw - 2) + "+", self.C_BORDER)
        title = f" Preview: {short_path(self.preview_path, pw - 14)} "
        self._safe(py, px + 2, title, self.C_HIGH)
        # content
        content = file_preview(self.preview_path)
        content_lines = content.split("\n")
        for i, line in enumerate(content_lines[:ph - 3]):
            self._safe(py + 1 + i, px + 2, line[:pw - 4], self.C_DIM)

    # ---- main draw ----------------------------------------------------------

    def draw(self):
        self.stdscr.erase()
        by, bx, bh, bw = self._box()
        if bh < 8 or bw < 30:
            self._safe(0, 0, "Terminal too small!", self.C_WARN)
            self.stdscr.noutrefresh()
            curses.doupdate()
            return

        self._draw_box(by, bx, bh, bw)
        self._draw_tabs(by + 1, bx + 1, bw - 2)
        # separator after tabs
        self._hline(by + 2, bx + 1, "-", bw - 2, self.C_BORDER)
        self._draw_status(by + bh - 2, bx + 1, bw - 2)

        cy, cx, ch, cw = self._content_area(by, bx, bh, bw)
        panel = PANELS[self.panel_idx]
        draw_fn = {
            "Dashboard": self._draw_dashboard,
            "Duplicates": self._draw_duplicates,
            "Big Files": self._draw_big_files,
            "Empty": self._draw_empty,
            "Recent": self._draw_recent,
            "Actions": self._draw_actions,
        }[panel]
        draw_fn(cy, cx, ch, cw)

        if self.show_preview and self.preview_path:
            self._draw_preview(by, bx, bh, bw)

        if self.show_help:
            self._draw_help(by, bx, bh, bw)

        self.stdscr.noutrefresh()
        curses.doupdate()

    # ---- data length for current panel --------------------------------------

    def _data_len(self, panel):
        res = self.scanner.result
        if panel == "Duplicates":
            return len(res.duplicates)
        if panel == "Big Files":
            return min(20, len(res.big_files))
        if panel == "Empty":
            return len(res.empty_files)
        if panel == "Recent":
            return min(40, len(res.recent_files))
        if panel == "Actions":
            return len(ACTIONS)
        return 0

    # ---- resolve selected file path -----------------------------------------

    def _selected_path(self):
        panel = PANELS[self.panel_idx]
        res = self.scanner.result
        idx = self.cursor[panel]
        if panel == "Big Files" and idx < len(res.big_files):
            return res.big_files[idx][0]
        if panel == "Recent" and idx < len(res.recent_files):
            return res.recent_files[idx][0]
        if panel == "Empty" and idx < len(res.empty_files):
            return res.empty_files[idx]
        if panel == "Duplicates" and idx < len(res.duplicates):
            return res.duplicates[idx][2][0]  # first file of group
        return None

    # ---- actions ------------------------------------------------------------

    def _execute_action(self, action_key):
        res = self.scanner.result
        if action_key == "empty_files":
            count = 0
            for p in list(res.empty_files):
                try:
                    os.remove(p)
                    count += 1
                except OSError:
                    pass
            res.empty_files.clear()
            self._set_msg(f"Removed {count} empty files.")
        elif action_key == "empty_dirs":
            count = 0
            for p in sorted(res.empty_dirs, key=len, reverse=True):
                try:
                    os.rmdir(p)
                    count += 1
                except OSError:
                    pass
            res.empty_dirs.clear()
            self._set_msg(f"Removed {count} empty directories.")
        elif action_key == "dup_selected":
            if res.duplicates:
                idx = self.cursor["Duplicates"]
                if idx < len(res.duplicates):
                    _, _, group = res.duplicates[idx]
                    # keep first, remove rest
                    removed = 0
                    for p in group[1:]:
                        try:
                            os.remove(p)
                            removed += 1
                        except OSError:
                            pass
                    del res.duplicates[idx]
                    self._set_msg(f"Removed {removed} duplicate copies (kept first).")
            else:
                self._set_msg("No duplicates selected.")
        elif action_key == "rescan":
            self._rescan()

    def _delete_selected(self):
        panel = PANELS[self.panel_idx]
        path = self._selected_path()
        if not path:
            self._set_msg("Nothing selected.")
            return
        try:
            if os.path.isfile(path):
                os.remove(path)
                self._set_msg(f"Deleted: {os.path.basename(path)}")
            elif os.path.isdir(path):
                os.rmdir(path)
                self._set_msg(f"Removed dir: {os.path.basename(path)}")
        except OSError as e:
            self._set_msg(f"Error: {e}")

    def _rescan(self):
        self.scanner = Scanner(self.scan_root)
        self.scanner.start()
        for p in PANELS:
            self.scroll[p] = 0
            self.cursor[p] = 0
        self._set_msg("Rescanning...")

    def _set_msg(self, text):
        self.message = text
        self.message_time = time.time()

    # ---- input handling -----------------------------------------------------

    def handle_input(self, key):
        panel = PANELS[self.panel_idx]

        if self.show_help:
            self.show_help = False
            return True

        if key == ord("q"):
            return False
        elif key == ord("?"):
            self.show_help = True
        elif key == ord("\t") or key == curses.KEY_RIGHT and not self.show_preview:
            self.panel_idx = (self.panel_idx + 1) % len(PANELS)
        elif key == curses.KEY_BTAB:
            self.panel_idx = (self.panel_idx - 1) % len(PANELS)
        elif key == curses.KEY_DOWN:
            dlen = self._data_len(panel)
            if dlen > 0:
                self.cursor[panel] = min(self.cursor[panel] + 1, dlen - 1)
                _, _, ch, _ = self._content_area(*self._box())
                if self.cursor[panel] - self.scroll[panel] >= ch - 1:
                    self.scroll[panel] += 1
                self.preview_path = self._selected_path()
        elif key == curses.KEY_UP:
            self.cursor[panel] = max(self.cursor[panel] - 1, 0)
            if self.cursor[panel] < self.scroll[panel]:
                self.scroll[panel] = self.cursor[panel]
            self.preview_path = self._selected_path()
        elif key == ord("\n") or key == curses.KEY_ENTER:
            if panel == "Actions":
                idx = self.cursor["Actions"]
                if idx < len(ACTIONS):
                    self._execute_action(ACTIONS[idx][1])
        elif key == ord("s"):
            self._rescan()
        elif key == ord("d"):
            self._delete_selected()
        elif key == ord("p"):
            self.show_preview = not self.show_preview
            if self.show_preview:
                self.preview_path = self._selected_path()
        elif key == curses.KEY_RESIZE:
            pass  # handled automatically by redraw

        return True

    # ---- main loop ----------------------------------------------------------

    def run(self):
        self.stdscr.nodelay(True)
        curses.curs_set(0)
        running = True
        while running:
            self.tick += 1
            self.draw()
            # Poll for input (non-blocking with short sleep to keep spinner moving)
            try:
                key = self.stdscr.getch()
            except curses.error:
                key = -1
            if key != -1:
                running = self.handle_input(key)
            else:
                curses.napms(80)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(stdscr, scan_root):
    tui = TUI(stdscr, scan_root)
    tui.run()


if __name__ == "__main__":
    scan_root = sys.argv[1] if len(sys.argv) > 1 else "."
    scan_root = str(Path(scan_root).resolve())
    curses.wrapper(lambda scr: main(scr, scan_root))

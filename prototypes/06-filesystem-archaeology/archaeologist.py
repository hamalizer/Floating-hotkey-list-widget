#!/usr/bin/env python3
"""
Filesystem Archaeology Tool
============================
Reimagines filesystem analysis as digital archaeology -- not just finding junk,
but understanding the history and evolution of a filesystem.

Lead Archaeologist: Digital Czkawka
"""

import os
import sys
import json
import argparse
import time
import re
import math
import stat
from collections import defaultdict, Counter
from datetime import datetime, timedelta
from pathlib import Path


# ──────────────────────────────────────────────
#  ANSI Color Palette
# ──────────────────────────────────────────────

class C:
    """ANSI color codes for terminal output."""
    RESET      = "\033[0m"
    BOLD       = "\033[1m"
    DIM        = "\033[2m"
    ITALIC     = "\033[3m"
    UNDERLINE  = "\033[4m"

    BLACK      = "\033[30m"
    RED        = "\033[31m"
    GREEN      = "\033[32m"
    YELLOW     = "\033[33m"
    BLUE       = "\033[34m"
    MAGENTA    = "\033[35m"
    CYAN       = "\033[36m"
    WHITE      = "\033[37m"

    BG_BLACK   = "\033[40m"
    BG_RED     = "\033[41m"
    BG_GREEN   = "\033[42m"
    BG_YELLOW  = "\033[43m"
    BG_BLUE    = "\033[44m"
    BG_MAGENTA = "\033[45m"
    BG_CYAN    = "\033[46m"
    BG_WHITE   = "\033[47m"

    BRIGHT_BLACK   = "\033[90m"
    BRIGHT_RED     = "\033[91m"
    BRIGHT_GREEN   = "\033[92m"
    BRIGHT_YELLOW  = "\033[93m"
    BRIGHT_BLUE    = "\033[94m"
    BRIGHT_MAGENTA = "\033[95m"
    BRIGHT_CYAN    = "\033[96m"
    BRIGHT_WHITE   = "\033[97m"

    SAND       = "\033[38;5;180m"
    TERRACOTTA = "\033[38;5;173m"
    BONE       = "\033[38;5;230m"
    DUST       = "\033[38;5;245m"
    AMBER      = "\033[38;5;214m"
    BRONZE     = "\033[38;5;136m"
    COPPER     = "\033[38;5;166m"
    JADE       = "\033[38;5;72m"
    FOSSIL     = "\033[38;5;94m"
    SLATE      = "\033[38;5;103m"


def _no_color():
    """Strip all color attributes if output is not a TTY."""
    for attr in dir(C):
        if not attr.startswith("_"):
            setattr(C, attr, "")


if not sys.stdout.isatty():
    _no_color()


# ──────────────────────────────────────────────
#  Constants & Epoch Definitions
# ──────────────────────────────────────────────

NOW = time.time()
NOW_DT = datetime.now()

EPOCHS = [
    ("Ancient",       5 * 365.25 * 86400, None,                  C.FOSSIL,     "Predates living memory. Digital cuneiform."),
    ("Classical",     2 * 365.25 * 86400, 5 * 365.25 * 86400,    C.TERRACOTTA, "A settled era of structured creation."),
    ("Medieval",      1 * 365.25 * 86400, 2 * 365.25 * 86400,    C.BRONZE,     "Dark ages -- scattered and fragmented."),
    ("Renaissance",   180 * 86400,        1 * 365.25 * 86400,    C.AMBER,      "A rebirth of activity and ambition."),
    ("Modern",        30 * 86400,         180 * 86400,            C.CYAN,       "Industrial-scale file production."),
    ("Contemporary",  0,                  30 * 86400,             C.BRIGHT_GREEN, "The living layer. Still evolving."),
]

EPOCH_NAMES = [e[0] for e in EPOCHS]

VERSION_PATTERNS = [
    re.compile(r'^(.+?)[-_ ]?v(\d+)(\.\w+)?$', re.IGNORECASE),
    re.compile(r'^(.+?)[-_ ]?\((\d+)\)(\.\w+)?$'),
    re.compile(r'^(.+?)[-_ ]?copy(?:[-_ ]?(\d+))?(\.\w+)?$', re.IGNORECASE),
    re.compile(r'^(.+?)[-_ ]?backup(?:[-_ ]?(\d+))?(\.\w+)?$', re.IGNORECASE),
    re.compile(r'^(.+?)[-_ ]?(?:FINAL|final)(?:[-_ ]?v?(\d+))?(\.\w+)?$'),
    re.compile(r'^(.+?)[-_ ]?(?:old|OLD)(?:[-_ ]?(\d+))?(\.\w+)?$'),
    re.compile(r'^(.+?)[-_ ]?(?:new|NEW)(?:[-_ ]?(\d+))?(\.\w+)?$'),
    re.compile(r'^(.+?)[-_ ]?(?:draft|DRAFT)(?:[-_ ]?(\d+))?(\.\w+)?$'),
    re.compile(r'^(.+?)[-_ ]?(?:rev|REV)[-_ ]?(\d+)(\.\w+)?$', re.IGNORECASE),
]

YEAR_IN_NAME = re.compile(r'((?:19|20)\d{2})')
DATE_IN_NAME = re.compile(r'((?:19|20)\d{2})[-_.]?(\d{2})[-_.]?(\d{2})')

PROJECT_INDICATORS = {
    "python":     [".py", "requirements.txt", "setup.py", "pyproject.toml", "Pipfile"],
    "javascript": [".js", ".jsx", "package.json", "node_modules"],
    "typescript":  [".ts", ".tsx", "tsconfig.json"],
    "rust":       [".rs", "Cargo.toml", "Cargo.lock"],
    "go":         [".go", "go.mod", "go.sum"],
    "java":       [".java", "pom.xml", "build.gradle"],
    "c_cpp":      [".c", ".cpp", ".h", ".hpp", "Makefile", "CMakeLists.txt"],
    "ruby":       [".rb", "Gemfile", "Rakefile"],
    "web":        [".html", ".css", ".scss"],
    "docker":     ["Dockerfile", "docker-compose.yml", "docker-compose.yaml"],
    "git_repo":   [".git"],
    "docs":       [".md", ".rst", ".txt", ".pdf", ".doc", ".docx"],
    "data":       [".csv", ".json", ".xml", ".yaml", ".yml", ".sql"],
    "images":     [".png", ".jpg", ".jpeg", ".gif", ".svg", ".bmp", ".webp"],
    "config":     [".ini", ".cfg", ".conf", ".env", ".toml"],
}


# ──────────────────────────────────────────────
#  Data Collection (The Dig)
# ──────────────────────────────────────────────

class FileRecord:
    """A single unearthed artifact."""
    __slots__ = (
        "path", "name", "ext", "size", "mtime", "ctime", "atime",
        "depth", "parent", "is_hidden", "age_seconds",
    )

    def __init__(self, path, root_depth):
        self.path = path
        self.name = os.path.basename(path)
        self.ext = os.path.splitext(self.name)[1].lower()
        try:
            st = os.stat(path)
            self.size = st.st_size
            self.mtime = st.st_mtime
            self.ctime = st.st_ctime
            self.atime = st.st_atime
        except OSError:
            self.size = 0
            self.mtime = NOW
            self.ctime = NOW
            self.atime = NOW
        self.depth = path.count(os.sep) - root_depth
        self.parent = os.path.dirname(path)
        self.is_hidden = self.name.startswith(".")
        self.age_seconds = NOW - self.mtime

    @property
    def epoch(self):
        for name, min_age, max_age, _, _ in EPOCHS:
            if max_age is None:
                if self.age_seconds >= min_age:
                    return name
            elif min_age <= self.age_seconds < max_age:
                return name
        return "Contemporary"

    @property
    def age_human(self):
        s = self.age_seconds
        if s < 60:
            return "moments ago"
        if s < 3600:
            return f"{int(s/60)}m ago"
        if s < 86400:
            return f"{int(s/3600)}h ago"
        if s < 365.25 * 86400:
            return f"{int(s/86400)}d ago"
        return f"{s / (365.25*86400):.1f}yr ago"


def excavate(root, deep=False):
    """Walk the filesystem and collect file records."""
    root = os.path.abspath(root)
    root_depth = root.count(os.sep)
    records = []
    dir_records = defaultdict(list)
    errors = []

    for dirpath, dirnames, filenames in os.walk(root):
        # Skip hidden dirs unless deep
        if not deep:
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]

        for fname in filenames:
            if not deep and fname.startswith("."):
                continue
            fpath = os.path.join(dirpath, fname)
            try:
                rec = FileRecord(fpath, root_depth)
                records.append(rec)
                dir_records[rec.parent].append(rec)
            except Exception as e:
                errors.append((fpath, str(e)))

    return records, dir_records, errors


# ──────────────────────────────────────────────
#  Analysis Layer 1: Stratigraphy
# ──────────────────────────────────────────────

def analyze_stratigraphy(records):
    """Map files into geological-style age layers."""
    layers = {name: [] for name in EPOCH_NAMES}
    for rec in records:
        layers[rec.epoch].append(rec)
    return layers


def render_stratigraphy(layers):
    """Render the stratigraphic column."""
    total = sum(len(v) for v in layers.values())
    if total == 0:
        return "  No strata detected. The site appears barren.\n"

    lines = []
    max_bar = 40

    lines.append(f"  {C.BOLD}{'Epoch':<16} {'Count':>7}  {'%':>6}  Distribution{C.RESET}")
    lines.append(f"  {C.DIM}{'─' * 76}{C.RESET}")

    for name, min_age, max_age, color, desc in EPOCHS:
        count = len(layers[name])
        pct = (count / total * 100) if total else 0
        bar_len = int(pct / 100 * max_bar)
        bar = "\u2593" * bar_len + "\u2591" * (max_bar - bar_len)
        total_size = sum(r.size for r in layers[name])
        size_str = _human_size(total_size)

        lines.append(
            f"  {color}{name:<16}{C.RESET} "
            f"{count:>7}  {pct:>5.1f}%  {color}{bar}{C.RESET}  {C.DIM}{size_str}{C.RESET}"
        )
        if count > 0:
            lines.append(f"  {C.DIM}  {desc}{C.RESET}")

    lines.append("")
    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Analysis Layer 2: Fossil Record
# ──────────────────────────────────────────────

def analyze_fossils(records):
    """Find digital fossils -- files untouched for ages."""
    fossils = {
        "petrified":  [],   # >5 years, never accessed recently
        "amber":      [],   # 2-5 years, small and forgotten
        "trace":      [],   # Orphaned configs, empty files
        "extinction": [],   # Abandoned project directories
    }

    for rec in records:
        access_age = NOW - rec.atime
        mod_age = rec.age_seconds

        # Petrified: very old and not accessed recently
        if mod_age > 5 * 365.25 * 86400 and access_age > 365.25 * 86400:
            fossils["petrified"].append(rec)
        # Amber: preserved in time, 2-5 years
        elif mod_age > 2 * 365.25 * 86400 and rec.size < 10240:
            fossils["amber"].append(rec)

        # Trace fossils: empty or near-empty files
        if rec.size == 0 and mod_age > 180 * 86400:
            fossils["trace"].append(rec)

        # Orphaned configs
        orphan_exts = {".ini", ".cfg", ".conf", ".env", ".bak", ".tmp", ".swp", ".swo"}
        if rec.ext in orphan_exts and mod_age > 365.25 * 86400:
            fossils["trace"].append(rec)

    return fossils


def render_fossils(fossils):
    lines = []
    categories = [
        ("petrified", "Petrified Files",  C.FOSSIL,
         "Unchanged for 5+ years, unvisited for 1+ year. True digital stone."),
        ("amber",     "Amber Specimens",  C.AMBER,
         "Small files preserved for 2-5 years. Frozen in time."),
        ("trace",     "Trace Fossils",    C.DUST,
         "Empty files, orphaned configs. Evidence of vanished activity."),
    ]

    for key, title, color, desc in categories:
        items = fossils[key]
        lines.append(f"  {color}{C.BOLD}{title}{C.RESET} ({len(items)} specimens)")
        lines.append(f"  {C.DIM}{desc}{C.RESET}")
        if items:
            shown = sorted(items, key=lambda r: r.age_seconds, reverse=True)[:5]
            for rec in shown:
                lines.append(
                    f"    {C.DIM}\u2022{C.RESET} {color}{rec.name}{C.RESET}"
                    f"  {C.DIM}({rec.age_human}, {_human_size(rec.size)}){C.RESET}"
                    f"  {C.DIM}{_truncate_path(rec.path, 50)}{C.RESET}"
                )
            if len(items) > 5:
                lines.append(f"    {C.DIM}  ...and {len(items)-5} more specimens{C.RESET}")
        else:
            lines.append(f"    {C.DIM}(No specimens found in this category){C.RESET}")
        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Analysis Layer 3: Evolution Tracker
# ──────────────────────────────────────────────

def analyze_evolution(records):
    """Find version chains among files."""
    by_dir = defaultdict(list)
    for rec in records:
        by_dir[rec.parent].append(rec)

    chains = []

    for directory, files in by_dir.items():
        # Group by base name via version patterns
        base_groups = defaultdict(list)

        for rec in files:
            matched = False
            for pat in VERSION_PATTERNS:
                m = pat.match(rec.name)
                if m:
                    base = m.group(1).rstrip("_- ")
                    base_groups[base.lower()].append(rec)
                    matched = True
                    break
            if not matched:
                # Also include the original (non-versioned) name
                stem = os.path.splitext(rec.name)[0].rstrip("_- ")
                base_groups[stem.lower()].append(rec)

        for base, group in base_groups.items():
            if len(group) >= 2:
                group.sort(key=lambda r: r.mtime)
                chains.append({
                    "base": base,
                    "directory": directory,
                    "versions": group,
                    "span_days": (group[-1].mtime - group[0].mtime) / 86400,
                })

    # Deduplicate: keep chains with 3+ versions, or 2 if at least one is a versioned name
    notable = [ch for ch in chains if len(ch["versions"]) >= 2]
    notable.sort(key=lambda ch: len(ch["versions"]), reverse=True)
    return notable[:30]


def render_evolution(chains):
    lines = []
    if not chains:
        lines.append(f"  {C.DIM}No evolutionary lineages detected.{C.RESET}")
        return "\n".join(lines)

    for ch in chains[:10]:
        versions = ch["versions"]
        span = ch["span_days"]
        lines.append(
            f"  {C.JADE}{C.BOLD}{ch['base']}{C.RESET}"
            f"  {C.DIM}({len(versions)} variants, span: {span:.0f} days){C.RESET}"
        )
        for i, rec in enumerate(versions):
            connector = "\u251c\u2500" if i < len(versions) - 1 else "\u2514\u2500"
            age = rec.age_human
            lines.append(
                f"    {C.DIM}{connector}{C.RESET} {rec.name}"
                f"  {C.DIM}[{age}, {_human_size(rec.size)}]{C.RESET}"
            )
        lines.append("")

    if len(chains) > 10:
        lines.append(f"  {C.DIM}...and {len(chains)-10} more lineages{C.RESET}")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Analysis Layer 4: Civilization Detector
# ──────────────────────────────────────────────

def analyze_civilizations(records, dir_records):
    """Identify project clusters (civilizations) by file co-occurrence."""
    civilizations = []

    for directory, files in dir_records.items():
        if len(files) < 2:
            continue

        # Identify what technology "civilization" lives here
        ext_counts = Counter(r.ext for r in files)
        techs_found = []

        all_names = {r.name for r in files}
        all_exts = set(ext_counts.keys())

        for tech, indicators in PROJECT_INDICATORS.items():
            score = 0
            for ind in indicators:
                if ind.startswith("."):
                    if ind in all_exts:
                        score += ext_counts[ind]
                else:
                    if ind in all_names:
                        score += 5
            if score > 0:
                techs_found.append((tech, score))

        if not techs_found:
            continue

        techs_found.sort(key=lambda x: x[1], reverse=True)
        primary_tech = techs_found[0][0]

        # Determine era of this civilization
        if files:
            avg_age = sum(r.age_seconds for r in files) / len(files)
            newest = min(r.age_seconds for r in files)
            oldest = max(r.age_seconds for r in files)
        else:
            avg_age = newest = oldest = 0

        active = newest < 90 * 86400
        total_size = sum(r.size for r in files)

        civilizations.append({
            "directory": directory,
            "tech": primary_tech,
            "all_techs": [t[0] for t in techs_found[:3]],
            "file_count": len(files),
            "total_size": total_size,
            "avg_age": avg_age,
            "newest": newest,
            "oldest": oldest,
            "active": active,
            "dominant_ext": ext_counts.most_common(1)[0] if ext_counts else ("", 0),
        })

    civilizations.sort(key=lambda c: c["file_count"], reverse=True)
    return civilizations[:20]


def render_civilizations(civs):
    lines = []
    if not civs:
        lines.append(f"  {C.DIM}No civilizations detected. Uninhabited territory.{C.RESET}")
        return "\n".join(lines)

    for civ in civs[:12]:
        status = f"{C.BRIGHT_GREEN}ACTIVE{C.RESET}" if civ["active"] else f"{C.RED}RUINS{C.RESET}"
        tech_str = ", ".join(civ["all_techs"])
        lines.append(
            f"  {C.COPPER}{C.BOLD}{os.path.basename(civ['directory'])}{C.RESET}"
            f"  [{status}]"
            f"  {C.DIM}Tech: {tech_str}{C.RESET}"
        )
        lines.append(
            f"    {C.DIM}Population: {civ['file_count']} files"
            f"  |  Territory: {_human_size(civ['total_size'])}"
            f"  |  Founded: {_age_to_human(civ['oldest'])}{C.RESET}"
        )
        lines.append(
            f"    {C.DIM}{_truncate_path(civ['directory'], 70)}{C.RESET}"
        )
        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Analysis Layer 5: Entropy Analysis
# ──────────────────────────────────────────────

def analyze_entropy(records, dir_records):
    """Measure directory disorder."""
    results = []

    for directory, files in dir_records.items():
        if len(files) < 3:
            continue

        # Extension entropy (Shannon)
        ext_counts = Counter(r.ext for r in files)
        ext_entropy = _shannon_entropy(ext_counts, len(files))

        # Naming consistency: avg length variance, case mixing
        names = [r.name for r in files]
        lengths = [len(n) for n in names]
        avg_len = sum(lengths) / len(lengths)
        len_variance = sum((l - avg_len) ** 2 for l in lengths) / len(lengths)

        has_upper = sum(1 for n in names if any(c.isupper() for c in n))
        has_lower = sum(1 for n in names if any(c.islower() for c in n))
        case_mix = min(has_upper, has_lower) / max(len(names), 1)

        # Depth variance among children
        depths = [r.depth for r in files]
        depth_set = set(depths)

        # Combined entropy score (0-10)
        entropy_score = min(10, (
            ext_entropy * 3.0 +
            min(math.sqrt(len_variance) / 10, 2.0) +
            case_mix * 2.0 +
            min(len(depth_set) / 3, 2.0)
        ))

        results.append({
            "directory": directory,
            "file_count": len(files),
            "ext_entropy": ext_entropy,
            "entropy_score": entropy_score,
            "unique_exts": len(ext_counts),
            "len_variance": len_variance,
        })

    results.sort(key=lambda r: r["entropy_score"], reverse=True)
    return results[:15]


def render_entropy(results):
    lines = []
    if not results:
        lines.append(f"  {C.DIM}Insufficient data for entropy analysis.{C.RESET}")
        return "\n".join(lines)

    lines.append(f"  {C.BOLD}{'Directory':<40} {'Score':>6} {'Exts':>5} {'Files':>6}  Disorder{C.RESET}")
    lines.append(f"  {C.DIM}{'─' * 76}{C.RESET}")

    for r in results[:12]:
        score = r["entropy_score"]
        if score > 7:
            color = C.RED
            label = "CHAOTIC"
        elif score > 4:
            color = C.YELLOW
            label = "DISORDERED"
        else:
            color = C.GREEN
            label = "ORDERED"

        bar_len = int(score / 10 * 20)
        filled = "\u2588" * bar_len
        empty = "\u2591" * (20 - bar_len)
        bar = f"{color}{filled}{C.DIM}{empty}{C.RESET}"
        dirname = os.path.basename(r["directory"]) or "/"

        lines.append(
            f"  {dirname:<40} {score:>5.1f} {r['unique_exts']:>5} {r['file_count']:>6}  {bar}  {color}{label}{C.RESET}"
        )

    lines.append("")
    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Analysis Layer 6: Migration Patterns
# ──────────────────────────────────────────────

def analyze_migrations(records):
    """Analyze where files likely originated based on naming and structure."""
    migrations = []

    path_hints = {
        "Desktop":    "Surface deposit -- dropped here temporarily",
        "Downloads":  "Imported artifact -- arrived from external source",
        "tmp":        "Transient camp -- should not have persisted",
        "backup":     "Evacuation site -- fled from original location",
        "old":        "Retirement colony -- banished from active duty",
        "archive":    "Museum storage -- deliberately preserved",
        "copy":       "Clone laboratory -- duplicated from elsewhere",
        "temp":       "Temporary shelter -- displaced file",
        "misc":       "Refugee camp -- no clear homeland",
        "stuff":      "Undocumented settlement -- origin unknown",
        "New folder":  "Unnamed territory -- hastily claimed land",
        "Untitled":   "Lost identity -- name erased by time",
    }

    for rec in records:
        parts = rec.path.split(os.sep)
        for part in parts:
            for hint_key, hint_desc in path_hints.items():
                if hint_key.lower() in part.lower():
                    migrations.append({
                        "file": rec,
                        "indicator": hint_key,
                        "description": hint_desc,
                        "path_segment": part,
                    })
                    break

    # Group by indicator
    grouped = defaultdict(list)
    for m in migrations:
        grouped[m["indicator"]].append(m)

    return dict(grouped)


def render_migrations(grouped):
    lines = []
    if not grouped:
        lines.append(f"  {C.DIM}No migration patterns detected. Files appear indigenous.{C.RESET}")
        return "\n".join(lines)

    for indicator, items in sorted(grouped.items(), key=lambda x: len(x[1]), reverse=True):
        desc = items[0]["description"]
        lines.append(
            f"  {C.SLATE}{C.BOLD}{indicator}{C.RESET}"
            f"  {C.DIM}({len(items)} files) -- {desc}{C.RESET}"
        )
        shown = items[:3]
        for m in shown:
            lines.append(
                f"    {C.DIM}\u2022 {m['file'].name}  ({m['file'].age_human}){C.RESET}"
            )
        if len(items) > 3:
            lines.append(f"    {C.DIM}  ...and {len(items)-3} more{C.RESET}")
        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Analysis Layer 7: Carbon Dating
# ──────────────────────────────────────────────

def analyze_carbon_dating(records):
    """Estimate true file age using multiple signals."""
    dated = []

    for rec in records:
        signals = {}

        # Signal 1: mtime
        signals["mtime"] = rec.mtime

        # Signal 2: ctime
        signals["ctime"] = rec.ctime

        # Signal 3: Date patterns in filename
        date_match = DATE_IN_NAME.search(rec.name)
        if date_match:
            try:
                y, m, d = int(date_match.group(1)), int(date_match.group(2)), int(date_match.group(3))
                if 1 <= m <= 12 and 1 <= d <= 31:
                    name_dt = datetime(y, m, d)
                    signals["name_date"] = name_dt.timestamp()
            except (ValueError, OSError):
                pass

        if "name_date" not in signals:
            year_match = YEAR_IN_NAME.search(rec.name)
            if year_match:
                try:
                    y = int(year_match.group(1))
                    if 1990 <= y <= NOW_DT.year:
                        name_dt = datetime(y, 6, 15)  # mid-year estimate
                        signals["name_year"] = name_dt.timestamp()
                except (ValueError, OSError):
                    pass

        # Discrepancy detection
        timestamps = list(signals.values())
        if len(timestamps) >= 2:
            spread = max(timestamps) - min(timestamps)
            if spread > 365.25 * 86400:  # More than a year discrepancy
                estimated_true_age = min(timestamps)  # oldest signal
                dated.append({
                    "file": rec,
                    "signals": signals,
                    "estimated_origin": estimated_true_age,
                    "discrepancy_days": spread / 86400,
                    "suspicious": True,
                })
                continue

        # Normal case: use oldest signal
        estimated = min(timestamps)
        dated.append({
            "file": rec,
            "signals": signals,
            "estimated_origin": estimated,
            "discrepancy_days": 0,
            "suspicious": False,
        })

    # Return only suspicious ones (interesting finds)
    suspicious = [d for d in dated if d["suspicious"]]
    suspicious.sort(key=lambda d: d["discrepancy_days"], reverse=True)
    return suspicious[:20]


def render_carbon_dating(dated):
    lines = []
    if not dated:
        lines.append(f"  {C.DIM}All files have consistent dating. No anomalies detected.{C.RESET}")
        return "\n".join(lines)

    lines.append(f"  {C.BOLD}Temporal Anomalies Detected:{C.RESET}")
    lines.append(f"  {C.DIM}Files whose names suggest a different age than their metadata.{C.RESET}")
    lines.append("")

    for d in dated[:10]:
        rec = d["file"]
        disc = d["discrepancy_days"]
        lines.append(
            f"  {C.BRIGHT_YELLOW}\u26a0 {rec.name}{C.RESET}"
            f"  {C.DIM}Discrepancy: {disc:.0f} days{C.RESET}"
        )
        for sig_name, sig_val in d["signals"].items():
            dt = datetime.fromtimestamp(sig_val)
            lines.append(
                f"    {C.DIM}{sig_name:<12} => {dt.strftime('%Y-%m-%d')}{C.RESET}"
            )
        origin_dt = datetime.fromtimestamp(d["estimated_origin"])
        lines.append(
            f"    {C.SAND}Estimated true origin: {origin_dt.strftime('%Y-%m-%d')}{C.RESET}"
        )
        lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  ASCII Timeline Visualization
# ──────────────────────────────────────────────

def render_timeline(layers):
    """Create an ASCII art timeline of file creation over epochs."""
    lines = []
    lines.append(f"  {C.BOLD}Temporal Distribution (files over time){C.RESET}")
    lines.append("")

    # Build month buckets for the last 6 years
    buckets = defaultdict(int)
    all_records = []
    for recs in layers.values():
        all_records.extend(recs)

    if not all_records:
        lines.append(f"  {C.DIM}(empty timeline){C.RESET}")
        return "\n".join(lines)

    for rec in all_records:
        dt = datetime.fromtimestamp(rec.mtime)
        key = (dt.year, dt.month)
        buckets[key] += 1

    if not buckets:
        return ""

    # Get range
    min_key = min(buckets.keys())
    max_key = max(buckets.keys())

    # Generate all months in range
    all_months = []
    y, m = min_key
    while (y, m) <= max_key:
        all_months.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1

    # Limit to last 72 months (6 years) for display
    if len(all_months) > 72:
        all_months = all_months[-72:]

    max_count = max(buckets.get(k, 0) for k in all_months) if all_months else 1
    max_count = max(max_count, 1)

    # Render as sparkline
    spark_chars = " \u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588"
    spark = []
    for k in all_months:
        count = buckets.get(k, 0)
        idx = int(count / max_count * (len(spark_chars) - 1))
        spark.append(spark_chars[idx])

    # Show year markers
    year_line = []
    for i, (y, m) in enumerate(all_months):
        if m == 1:
            year_line.append(str(y))
            # skip chars for the year label
        elif m <= 4 and any(mm == 1 for yy, mm in all_months[max(0,i-3):i]):
            year_line.append("")
        else:
            year_line.append(" ")

    lines.append(f"  {C.CYAN}{''.join(spark)}{C.RESET}")

    # Simplified year markers
    marker_line = list(" " * len(all_months))
    for i, (y, m) in enumerate(all_months):
        if m == 1 and i + 4 <= len(marker_line):
            label = str(y)
            for j, ch in enumerate(label):
                if i + j < len(marker_line):
                    marker_line[i + j] = ch

    lines.append(f"  {C.DIM}{''.join(marker_line)}{C.RESET}")
    lines.append(f"  {C.DIM}Peak: {max_count} files/month{C.RESET}")
    lines.append("")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Artifacts of Interest
# ──────────────────────────────────────────────

def find_artifacts(records):
    """Highlight unusual or noteworthy finds."""
    artifacts = []

    for rec in records:
        # Largest files
        if rec.size > 100 * 1024 * 1024:  # > 100MB
            artifacts.append(("MONOLITH", rec, f"Massive artifact: {_human_size(rec.size)}"))

        # Very deeply nested
        if rec.depth > 10:
            artifacts.append(("CATACOMB", rec, f"Buried {rec.depth} layers deep"))

        # Extremely old
        if rec.age_seconds > 10 * 365.25 * 86400:
            artifacts.append(("RELIC", rec, f"Over a decade old: {rec.age_human}"))

        # Suspicious names
        sus_patterns = ["todo", "fixme", "hack", "temp", "delete_me", "remove", "asdf", "test123"]
        for pat in sus_patterns:
            if pat in rec.name.lower():
                artifacts.append(("GRAFFITI", rec, f"Contains suspicious marker: '{pat}'"))
                break

        # Empty files that are old
        if rec.size == 0 and rec.age_seconds > 365.25 * 86400:
            artifacts.append(("HOLLOW", rec, "Empty vessel from a bygone era"))

    # Deduplicate by file path
    seen = set()
    unique = []
    for kind, rec, desc in artifacts:
        if rec.path not in seen:
            seen.add(rec.path)
            unique.append((kind, rec, desc))

    unique.sort(key=lambda x: x[1].age_seconds, reverse=True)
    return unique[:20]


def render_artifacts(artifacts):
    lines = []
    if not artifacts:
        lines.append(f"  {C.DIM}No remarkable artifacts uncovered at this site.{C.RESET}")
        return "\n".join(lines)

    kind_colors = {
        "MONOLITH": C.BRIGHT_RED,
        "CATACOMB": C.BRIGHT_MAGENTA,
        "RELIC":    C.FOSSIL,
        "GRAFFITI": C.BRIGHT_YELLOW,
        "HOLLOW":   C.DUST,
    }

    kind_icons = {
        "MONOLITH": "\u25c6",
        "CATACOMB": "\u25bf",
        "RELIC":    "\u2666",
        "GRAFFITI": "\u270e",
        "HOLLOW":   "\u25cb",
    }

    for kind, rec, desc in artifacts:
        color = kind_colors.get(kind, C.WHITE)
        icon = kind_icons.get(kind, "\u2022")
        lines.append(
            f"  {color}{icon} [{kind}]{C.RESET} {C.BOLD}{rec.name}{C.RESET}"
            f"  {C.DIM}-- {desc}{C.RESET}"
        )
        lines.append(f"    {C.DIM}{_truncate_path(rec.path, 65)}{C.RESET}")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Preservation vs Archive Recommendations
# ──────────────────────────────────────────────

def recommend(records, layers, fossils, civs):
    """Generate preservation vs safe-to-archive recommendations."""
    preserve = []
    archive = []

    active_dirs = set()
    for civ in civs:
        if civ["active"]:
            active_dirs.add(civ["directory"])

    for rec in records:
        # Preserve: recent, in active projects, or large and accessed recently
        if rec.age_seconds < 90 * 86400:
            preserve.append((rec, "Recently modified"))
            continue
        if rec.parent in active_dirs:
            preserve.append((rec, "Part of active project"))
            continue
        if (NOW - rec.atime) < 30 * 86400 and rec.size > 1024:
            preserve.append((rec, "Recently accessed"))
            continue

        # Archive candidates
        if rec.age_seconds > 2 * 365.25 * 86400 and (NOW - rec.atime) > 365.25 * 86400:
            archive.append((rec, "Untouched for years"))
        elif rec.size == 0 and rec.age_seconds > 180 * 86400:
            archive.append((rec, "Empty and old"))
        elif rec.ext in {".bak", ".tmp", ".swp", ".swo", ".pyc", ".o", ".class"}:
            archive.append((rec, f"Temporary/build artifact ({rec.ext})"))

    return preserve, archive


def render_recommendations(preserve, archive):
    lines = []

    lines.append(f"  {C.GREEN}{C.BOLD}Recommended for Preservation{C.RESET} ({len(preserve)} files)")
    if preserve:
        by_reason = defaultdict(int)
        for _, reason in preserve:
            by_reason[reason] += 1
        for reason, count in sorted(by_reason.items(), key=lambda x: x[1], reverse=True):
            lines.append(f"    {C.GREEN}\u2713{C.RESET} {reason}: {count} files")
    else:
        lines.append(f"    {C.DIM}(No specific preservation recommendations){C.RESET}")

    lines.append("")
    lines.append(f"  {C.YELLOW}{C.BOLD}Safe to Archive{C.RESET} ({len(archive)} files)")
    if archive:
        by_reason = defaultdict(list)
        for rec, reason in archive:
            by_reason[reason].append(rec)
        for reason, recs in sorted(by_reason.items(), key=lambda x: len(x[1]), reverse=True):
            total_size = sum(r.size for r in recs)
            lines.append(
                f"    {C.YELLOW}\u2690{C.RESET} {reason}: {len(recs)} files ({_human_size(total_size)})"
            )
            for rec in recs[:2]:
                lines.append(f"      {C.DIM}\u2022 {rec.name}{C.RESET}")
            if len(recs) > 2:
                lines.append(f"      {C.DIM}...and {len(recs)-2} more{C.RESET}")
    else:
        lines.append(f"    {C.DIM}(No archival candidates found){C.RESET}")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Field Notes (Summary Statistics)
# ──────────────────────────────────────────────

def render_field_notes(records, layers, errors):
    lines = []

    total_files = len(records)
    total_size = sum(r.size for r in records)
    if records:
        oldest = max(records, key=lambda r: r.age_seconds)
        newest = min(records, key=lambda r: r.age_seconds)
        largest = max(records, key=lambda r: r.size)
        deepest = max(records, key=lambda r: r.depth)
        avg_age_days = sum(r.age_seconds for r in records) / len(records) / 86400
    else:
        oldest = newest = largest = deepest = None
        avg_age_days = 0

    ext_counts = Counter(r.ext for r in records)
    unique_exts = len(ext_counts)
    top_exts = ext_counts.most_common(5)
    unique_dirs = len(set(r.parent for r in records))

    lines.append(f"  {C.SAND}Total Artifacts Catalogued:{C.RESET}  {total_files:,}")
    lines.append(f"  {C.SAND}Total Site Volume:{C.RESET}          {_human_size(total_size)}")
    lines.append(f"  {C.SAND}Unique Chambers (dirs):{C.RESET}     {unique_dirs:,}")
    lines.append(f"  {C.SAND}Distinct Material Types:{C.RESET}    {unique_exts} extensions")
    lines.append(f"  {C.SAND}Average Artifact Age:{C.RESET}       {avg_age_days:.0f} days")

    if oldest:
        lines.append(
            f"  {C.SAND}Oldest Artifact:{C.RESET}            "
            f"{oldest.name} ({oldest.age_human})"
        )
    if newest:
        lines.append(
            f"  {C.SAND}Most Recent:{C.RESET}                "
            f"{newest.name} ({newest.age_human})"
        )
    if largest:
        lines.append(
            f"  {C.SAND}Largest Artifact:{C.RESET}           "
            f"{largest.name} ({_human_size(largest.size)})"
        )
    if deepest:
        lines.append(
            f"  {C.SAND}Deepest Burial:{C.RESET}             "
            f"{deepest.name} (depth {deepest.depth})"
        )

    if top_exts:
        ext_str = ", ".join(f"{ext or '(none)'}: {cnt}" for ext, cnt in top_exts)
        lines.append(f"  {C.SAND}Dominant Materials:{C.RESET}         {ext_str}")

    if errors:
        lines.append(f"  {C.RED}Excavation Errors:{C.RESET}          {len(errors)} files inaccessible")

    return "\n".join(lines)


# ──────────────────────────────────────────────
#  Utility Functions
# ──────────────────────────────────────────────

def _human_size(nbytes):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(nbytes) < 1024:
            return f"{nbytes:.1f}{unit}"
        nbytes /= 1024
    return f"{nbytes:.1f}PB"


def _age_to_human(seconds):
    if seconds < 86400:
        return "today"
    days = seconds / 86400
    if days < 365.25:
        return f"{int(days)}d ago"
    return f"{days/365.25:.1f}yr ago"


def _truncate_path(path, maxlen):
    if len(path) <= maxlen:
        return path
    return "..." + path[-(maxlen - 3):]


def _shannon_entropy(counter, total):
    if total == 0:
        return 0
    entropy = 0
    for count in counter.values():
        if count > 0:
            p = count / total
            entropy -= p * math.log2(p)
    return entropy


# ──────────────────────────────────────────────
#  Report Rendering
# ──────────────────────────────────────────────

HEADER_ART = r"""
{bone}
    ___                __                __                  __
   /   |  _________  / /_  ____ ____  / /___  ____ ___  __/ /
  / /| | / ___/ ___/ / __ \/ __ `/ _ \/ / __ \/ __ `/ / / / /
 / ___ |/ /  / /__  / / / / /_/ /  __/ / /_/ / /_/ / /_/ /_/
/_/  |_/_/   \___/ /_/ /_/\__,_/\___/_/\____/\__, /\__, (_)
                                             /____//____/
{reset}
{terracotta}    ╔══════════════════════════════════════════════════════════════╗
    ║       F I L E S Y S T E M   A R C H A E O L O G Y         ║
    ║              D I G I T A L   E X C A V A T I O N           ║
    ╚══════════════════════════════════════════════════════════════╝{reset}
"""

def section_header(title, icon=""):
    width = 66
    return (
        f"\n  {C.TERRACOTTA}{'━' * width}{C.RESET}\n"
        f"  {C.BOLD}{C.SAND}{icon}  {title}{C.RESET}\n"
        f"  {C.TERRACOTTA}{'─' * width}{C.RESET}\n"
    )


def render_full_report(site, records, dir_records, errors, deep):
    """Compose the full excavation report."""
    parts = []

    # Header
    parts.append(HEADER_ART.format(
        bone=C.BONE, terracotta=C.TERRACOTTA, reset=C.RESET
    ))

    parts.append(f"  {C.BOLD}{C.SAND}EXCAVATION REPORT{C.RESET}")
    parts.append(f"  {C.DIM}{'═' * 50}{C.RESET}")
    parts.append(f"  {C.SAND}Site:{C.RESET}               {site}")
    parts.append(f"  {C.SAND}Lead Archaeologist:{C.RESET}  Digital Czkawka")
    parts.append(f"  {C.SAND}Date of Excavation:{C.RESET} {NOW_DT.strftime('%Y-%m-%d %H:%M:%S')}")
    parts.append(f"  {C.SAND}Depth Mode:{C.RESET}          {'Deep (includes hidden)' if deep else 'Surface'}")
    parts.append(f"  {C.SAND}Artifacts Found:{C.RESET}     {len(records):,}")
    parts.append("")

    # Layer 1: Stratigraphy
    layers = analyze_stratigraphy(records)
    parts.append(section_header("STRATIGRAPHY -- Geological Age Layers", "\u2592"))
    parts.append(render_stratigraphy(layers))

    # Timeline
    parts.append(section_header("TEMPORAL SURVEY -- Timeline of Activity", "\u2503"))
    parts.append(render_timeline(layers))

    # Layer 2: Fossil Record
    fossils = analyze_fossils(records)
    parts.append(section_header("FOSSIL RECORD -- Digital Fossils", "\u2620"))
    parts.append(render_fossils(fossils))

    # Layer 3: Evolution
    chains = analyze_evolution(records)
    parts.append(section_header("EVOLUTION TRACKER -- Version Lineages", "\u21c9"))
    parts.append(render_evolution(chains))

    # Layer 4: Civilizations
    civs = analyze_civilizations(records, dir_records)
    parts.append(section_header("CIVILIZATION DETECTOR -- Project Clusters", "\u2302"))
    parts.append(render_civilizations(civs))

    # Layer 5: Entropy
    entropy = analyze_entropy(records, dir_records)
    parts.append(section_header("ENTROPY ANALYSIS -- Directory Disorder", "\u2248"))
    parts.append(render_entropy(entropy))

    # Layer 6: Migration
    migrations = analyze_migrations(records)
    parts.append(section_header("MIGRATION PATTERNS -- File Movement", "\u2794"))
    parts.append(render_migrations(migrations))

    # Layer 7: Carbon Dating
    dated = analyze_carbon_dating(records)
    parts.append(section_header("CARBON DATING -- Temporal Anomalies", "\u231a"))
    parts.append(render_carbon_dating(dated))

    # Artifacts of Interest
    artifacts = find_artifacts(records)
    parts.append(section_header("ARTIFACTS OF INTEREST -- Notable Finds", "\u2605"))
    parts.append(render_artifacts(artifacts))

    # Recommendations
    preserve, archive = recommend(records, layers, fossils, civs)
    parts.append(section_header("SITE RECOMMENDATIONS", "\u2691"))
    parts.append(render_recommendations(preserve, archive))

    # Field Notes
    parts.append(section_header("FIELD NOTES -- Summary Statistics", "\u270d"))
    parts.append(render_field_notes(records, layers, errors))

    # Footer
    parts.append("")
    parts.append(f"  {C.TERRACOTTA}{'━' * 66}{C.RESET}")
    parts.append(f"  {C.DIM}End of Excavation Report.{C.RESET}")
    parts.append(f"  {C.DIM}\"Every filesystem tells a story.\" -- Digital Czkawka{C.RESET}")
    parts.append(f"  {C.TERRACOTTA}{'━' * 66}{C.RESET}")
    parts.append("")

    return "\n".join(parts)


# ──────────────────────────────────────────────
#  JSON Export
# ──────────────────────────────────────────────

def export_json(site, records, dir_records, deep):
    """Export analysis data as structured JSON."""
    layers = analyze_stratigraphy(records)
    fossils = analyze_fossils(records)
    chains = analyze_evolution(records)
    civs = analyze_civilizations(records, dir_records)
    entropy = analyze_entropy(records, dir_records)
    migrations = analyze_migrations(records)
    dated = analyze_carbon_dating(records)
    artifacts = find_artifacts(records)
    preserve, archive = recommend(records, layers, fossils, civs)

    def file_to_dict(rec):
        return {
            "path": rec.path,
            "name": rec.name,
            "ext": rec.ext,
            "size": rec.size,
            "mtime": rec.mtime,
            "age_human": rec.age_human,
            "epoch": rec.epoch,
            "depth": rec.depth,
        }

    data = {
        "excavation_report": {
            "site": site,
            "lead_archaeologist": "Digital Czkawka",
            "date": NOW_DT.isoformat(),
            "deep_mode": deep,
            "total_artifacts": len(records),
            "total_size": sum(r.size for r in records),
        },
        "stratigraphy": {
            name: {
                "count": len(recs),
                "total_size": sum(r.size for r in recs),
                "files": [file_to_dict(r) for r in recs[:50]],
            }
            for name, recs in layers.items()
        },
        "fossils": {
            category: [file_to_dict(r) for r in recs[:50]]
            for category, recs in fossils.items()
        },
        "evolution_chains": [
            {
                "base": ch["base"],
                "directory": ch["directory"],
                "span_days": ch["span_days"],
                "versions": [file_to_dict(r) for r in ch["versions"]],
            }
            for ch in chains
        ],
        "civilizations": civs,
        "entropy": entropy,
        "migrations": {
            indicator: [{"file": file_to_dict(m["file"]), "description": m["description"]}
                        for m in items[:20]]
            for indicator, items in migrations.items()
        },
        "carbon_dating_anomalies": [
            {
                "file": file_to_dict(d["file"]),
                "signals": {k: datetime.fromtimestamp(v).isoformat() for k, v in d["signals"].items()},
                "discrepancy_days": d["discrepancy_days"],
            }
            for d in dated
        ],
        "artifacts_of_interest": [
            {"kind": kind, "file": file_to_dict(rec), "description": desc}
            for kind, rec, desc in artifacts
        ],
        "recommendations": {
            "preserve_count": len(preserve),
            "archive_count": len(archive),
            "archive_candidates": [
                {"file": file_to_dict(rec), "reason": reason}
                for rec, reason in archive[:100]
            ],
        },
    }

    return json.dumps(data, indent=2, default=str)


# ──────────────────────────────────────────────
#  Main Entry Point
# ──────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Filesystem Archaeology Tool -- Excavate the history of your files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python archaeologist.py /home/user/Documents\n"
            "  python archaeologist.py /home/user --deep\n"
            "  python archaeologist.py /projects --export json > report.json\n"
            "\n"
            '"Every filesystem tells a story." -- Digital Czkawka'
        ),
    )
    parser.add_argument(
        "path",
        help="Path to the excavation site (directory to analyze)",
    )
    parser.add_argument(
        "--deep",
        action="store_true",
        help="Deep excavation: include hidden files and directories",
    )
    parser.add_argument(
        "--export",
        choices=["json"],
        help="Export report in specified format (prints to stdout)",
    )

    args = parser.parse_args()

    site = os.path.abspath(args.path)
    if not os.path.isdir(site):
        print(f"Error: '{site}' is not a valid directory.", file=sys.stderr)
        sys.exit(1)

    # Perform the excavation
    if args.export != "json":
        print(f"\n  {C.SAND}Excavating site: {site}{C.RESET}")
        print(f"  {C.DIM}Brushing away dust...{C.RESET}\n")

    records, dir_records, errors = excavate(site, deep=args.deep)

    if not records:
        print(f"  {C.YELLOW}No artifacts found at this site. The ground is barren.{C.RESET}")
        sys.exit(0)

    if args.export == "json":
        # Disable colors for JSON mode
        _no_color()
        print(export_json(site, records, dir_records, args.deep))
    else:
        report = render_full_report(site, records, dir_records, errors, args.deep)
        print(report)


if __name__ == "__main__":
    main()

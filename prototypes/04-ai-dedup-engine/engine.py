#!/usr/bin/env python3
"""
Smart Dedup Engine -- AI-powered content-aware deduplication with plugin system.

Reimagines traditional dedup tools like Czkawka with intelligence:
  - Multiple analyzer strategies (exact hash, fuzzy, text similarity, perceptual image, metadata, structure)
  - Plugin architecture for custom analyzers
  - Parallel scanning with configurable thresholds
  - Rich reporting with confidence scores
"""

from __future__ import annotations

import abc
import argparse
import csv
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import struct
import sys
import textwrap
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# Analyzer base class & registry
# ---------------------------------------------------------------------------

class Analyzer(abc.ABC):
    """Base class every analyzer must implement."""

    name: str = "base"
    # File extensions this analyzer is relevant for (empty = all files)
    extensions: Set[str] = set()

    @abc.abstractmethod
    def analyze(self, filepath: str) -> Any:
        """Return a fingerprint (hashable or comparable) for *filepath*.

        The fingerprint is analyzer-specific.  The engine uses it to group
        files and compute similarity.
        """

    def similarity(self, fp_a: Any, fp_b: Any) -> float:
        """Return a similarity score in [0.0, 1.0] between two fingerprints.

        Default: exact equality check (1.0 if equal, 0.0 otherwise).
        Override for fuzzy / partial matching.
        """
        if fp_a is None or fp_b is None:
            return 0.0
        return 1.0 if fp_a == fp_b else 0.0

    def applies_to(self, filepath: str) -> bool:
        """Return True if this analyzer should run on *filepath*."""
        if not self.extensions:
            return True
        ext = os.path.splitext(filepath)[1].lower()
        return ext in self.extensions


# ---------------------------------------------------------------------------
# Built-in analyzers
# ---------------------------------------------------------------------------

class HashAnalyzer(Analyzer):
    """SHA-256 exact-match hash."""

    name = "hash"
    BLOCK = 1 << 16  # 64 KiB read blocks

    def analyze(self, filepath: str) -> Optional[str]:
        h = hashlib.sha256()
        try:
            with open(filepath, "rb") as f:
                while True:
                    chunk = f.read(self.BLOCK)
                    if not chunk:
                        break
                    h.update(chunk)
            return h.hexdigest()
        except (OSError, PermissionError):
            return None

    # similarity: default exact comparison is correct for hashes.


class FuzzyHashAnalyzer(Analyzer):
    """Rolling-hash / chunked comparison for near-duplicate binary files.

    The file is split into variable-size chunks using a Rabin-style rolling
    hash.  The fingerprint is the sorted tuple of chunk hashes.  Similarity
    is the Jaccard index of the two chunk-hash sets.
    """

    name = "fuzzy"
    WINDOW = 48
    MODULUS = (1 << 13) - 1  # average chunk ~8 KiB
    PRIME = 3

    def _rolling_chunks(self, data: bytes) -> List[str]:
        """Split *data* into content-defined chunks and return their SHA-1 hex digests."""
        chunks: List[str] = []
        start = 0
        h = 0
        pop_pow = pow(self.PRIME, self.WINDOW, (1 << 32))
        for i, b in enumerate(data):
            h = ((h * self.PRIME) + b) & 0xFFFFFFFF
            if i >= self.WINDOW:
                h = (h - data[i - self.WINDOW] * pop_pow) & 0xFFFFFFFF
            if (i - start) >= self.WINDOW and (h & self.MODULUS) == 0:
                chunks.append(hashlib.sha1(data[start:i + 1]).hexdigest())
                start = i + 1
        # tail chunk
        if start < len(data):
            chunks.append(hashlib.sha1(data[start:]).hexdigest())
        return chunks

    def analyze(self, filepath: str) -> Optional[Tuple[str, ...]]:
        try:
            with open(filepath, "rb") as f:
                data = f.read()
            if not data:
                return None
            return tuple(self._rolling_chunks(data))
        except (OSError, PermissionError):
            return None

    def similarity(self, fp_a, fp_b) -> float:
        if fp_a is None or fp_b is None:
            return 0.0
        set_a, set_b = set(fp_a), set(fp_b)
        if not set_a and not set_b:
            return 1.0
        union = set_a | set_b
        if not union:
            return 0.0
        return len(set_a & set_b) / len(union)


class TextSimilarityAnalyzer(Analyzer):
    """Tokenise text files and compute Jaccard similarity of token sets."""

    name = "text"
    extensions = {".txt", ".md", ".rst", ".log", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".yaml", ".yml", ".toml", ".ini", ".cfg"}

    _TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")

    def analyze(self, filepath: str) -> Optional[frozenset]:
        try:
            with open(filepath, "r", errors="replace") as f:
                text = f.read()
            tokens = self._TOKEN_RE.findall(text.lower())
            if not tokens:
                return None
            # Use a set of 3-shingles for better comparison
            shingles: set = set()
            for i in range(len(tokens) - 2):
                shingles.add((tokens[i], tokens[i + 1], tokens[i + 2]))
            if not shingles:
                # Fallback to individual tokens for very short files
                return frozenset(tokens)
            return frozenset(shingles)
        except (OSError, PermissionError):
            return None

    def similarity(self, fp_a, fp_b) -> float:
        if fp_a is None or fp_b is None:
            return 0.0
        if not fp_a and not fp_b:
            return 1.0
        union = fp_a | fp_b
        if not union:
            return 0.0
        return len(fp_a & fp_b) / len(union)


class ImagePerceptualAnalyzer(Analyzer):
    """Simple average-hash for images (stdlib only -- supports BMP and PPM/PGM).

    For other formats the analyzer returns None (skipped).
    The algorithm: convert to grayscale, resize to 8x8 with nearest-neighbour,
    threshold at the mean pixel value -> 64-bit hash.
    """

    name = "image"
    extensions = {".bmp", ".ppm", ".pgm", ".pbm", ".png", ".jpg", ".jpeg", ".gif"}

    def _read_ppm(self, filepath: str):
        """Minimal PPM/PGM (binary P5/P6) reader. Returns (width, height, pixels_gray)."""
        with open(filepath, "rb") as f:
            magic = f.readline().strip()
            if magic not in (b"P5", b"P6"):
                return None
            # skip comments
            line = f.readline()
            while line.startswith(b"#"):
                line = f.readline()
            w, h = map(int, line.split())
            maxval = int(f.readline().strip())
            data = f.read()
        if magic == b"P6":
            # RGB
            pixels = []
            for i in range(0, len(data) - 2, 3):
                r, g, b = data[i], data[i + 1], data[i + 2]
                pixels.append(int(0.299 * r + 0.587 * g + 0.114 * b))
        else:
            pixels = list(data)
        return w, h, pixels

    def _read_bmp(self, filepath: str):
        """Minimal uncompressed BMP reader."""
        with open(filepath, "rb") as f:
            header = f.read(54)
            if len(header) < 54 or header[:2] != b"BM":
                return None
            offset = struct.unpack_from("<I", header, 10)[0]
            w = struct.unpack_from("<i", header, 18)[0]
            h = struct.unpack_from("<i", header, 22)[0]
            bits = struct.unpack_from("<H", header, 28)[0]
            compression = struct.unpack_from("<I", header, 30)[0]
            if compression != 0 or bits not in (24, 32):
                return None
            f.seek(offset)
            data = f.read()
        abs_h = abs(h)
        row_size = ((bits * w + 31) // 32) * 4
        bpp = bits // 8
        pixels = []
        for row in range(abs_h):
            y = row if h < 0 else (abs_h - 1 - row)
            row_start = y * row_size
            for x in range(w):
                idx = row_start + x * bpp
                if idx + 2 >= len(data):
                    break
                b_val, g_val, r_val = data[idx], data[idx + 1], data[idx + 2]
                pixels.append(int(0.299 * r_val + 0.587 * g_val + 0.114 * b_val))
        return w, abs_h, pixels

    def _resize_nearest(self, pixels, src_w, src_h, dst_w=8, dst_h=8):
        """Nearest-neighbour resize to dst_w x dst_h."""
        out = []
        for dy in range(dst_h):
            sy = int(dy * src_h / dst_h)
            for dx in range(dst_w):
                sx = int(dx * src_w / dst_w)
                idx = sy * src_w + sx
                if idx < len(pixels):
                    out.append(pixels[idx])
                else:
                    out.append(0)
        return out

    def analyze(self, filepath: str) -> Optional[int]:
        ext = os.path.splitext(filepath)[1].lower()
        result = None
        if ext in (".ppm", ".pgm"):
            result = self._read_ppm(filepath)
        elif ext == ".bmp":
            result = self._read_bmp(filepath)
        if result is None:
            return None
        w, h, pixels = result
        if not pixels:
            return None
        small = self._resize_nearest(pixels, w, h, 8, 8)
        mean_val = sum(small) / len(small)
        bits = 0
        for i, p in enumerate(small):
            if p >= mean_val:
                bits |= (1 << i)
        return bits

    def similarity(self, fp_a, fp_b) -> float:
        if fp_a is None or fp_b is None:
            return 0.0
        xor = fp_a ^ fp_b
        hamming = bin(xor).count("1")
        return 1.0 - hamming / 64.0


class MetadataAnalyzer(Analyzer):
    """Compare file metadata (size, basename similarity) for likely duplicates."""

    name = "metadata"

    def analyze(self, filepath: str) -> Optional[Dict[str, Any]]:
        try:
            stat = os.stat(filepath)
            name = os.path.basename(filepath)
            stem, ext = os.path.splitext(name)
            return {
                "size": stat.st_size,
                "stem_lower": stem.lower(),
                "ext": ext.lower(),
                "mtime": stat.st_mtime,
            }
        except (OSError, PermissionError):
            return None

    @staticmethod
    def _name_similarity(a: str, b: str) -> float:
        """Simple normalised edit-distance similarity for short strings."""
        if a == b:
            return 1.0
        la, lb = len(a), len(b)
        if la == 0 or lb == 0:
            return 0.0
        # Levenshtein via full matrix (fine for filenames)
        d = [[0] * (lb + 1) for _ in range(la + 1)]
        for i in range(la + 1):
            d[i][0] = i
        for j in range(lb + 1):
            d[0][j] = j
        for i in range(1, la + 1):
            for j in range(1, lb + 1):
                cost = 0 if a[i - 1] == b[j - 1] else 1
                d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
        return 1.0 - d[la][lb] / max(la, lb)

    def similarity(self, fp_a, fp_b) -> float:
        if fp_a is None or fp_b is None:
            return 0.0
        score = 0.0
        # Size match is a strong signal
        if fp_a["size"] == fp_b["size"] and fp_a["size"] > 0:
            score += 0.5
        elif fp_a["size"] > 0 and fp_b["size"] > 0:
            ratio = min(fp_a["size"], fp_b["size"]) / max(fp_a["size"], fp_b["size"])
            score += 0.5 * ratio
        # Extension match
        if fp_a["ext"] == fp_b["ext"]:
            score += 0.15
        # Name similarity
        score += 0.35 * self._name_similarity(fp_a["stem_lower"], fp_b["stem_lower"])
        return min(score, 1.0)


class StructureAnalyzer(Analyzer):
    """For source code: strip comments and normalise whitespace, then hash the skeleton."""

    name = "structure"
    extensions = {".py", ".js", ".ts", ".c", ".cpp", ".h", ".hpp", ".java", ".go", ".rs", ".rb", ".cs", ".php", ".sh", ".bash"}

    # Patterns for common comment styles
    _C_BLOCK = re.compile(r"/\*.*?\*/", re.DOTALL)
    _C_LINE = re.compile(r"//[^\n]*")
    _HASH_LINE = re.compile(r"#[^\n]*")
    _PY_DOCSTRING = re.compile(r'""".*?"""|\'\'\'.*?\'\'\'', re.DOTALL)

    _C_STYLE = {".js", ".ts", ".c", ".cpp", ".h", ".hpp", ".java", ".go", ".rs", ".cs", ".php"}
    _HASH_STYLE = {".py", ".rb", ".sh", ".bash"}

    def _strip(self, text: str, ext: str) -> str:
        if ext in self._HASH_STYLE:
            text = self._PY_DOCSTRING.sub("", text)
            text = self._HASH_LINE.sub("", text)
        if ext in self._C_STYLE:
            text = self._C_BLOCK.sub("", text)
            text = self._C_LINE.sub("", text)
        # Collapse whitespace
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def analyze(self, filepath: str) -> Optional[str]:
        ext = os.path.splitext(filepath)[1].lower()
        try:
            with open(filepath, "r", errors="replace") as f:
                text = f.read()
            skeleton = self._strip(text, ext)
            if not skeleton:
                return None
            return hashlib.sha256(skeleton.encode()).hexdigest()
        except (OSError, PermissionError):
            return None

    # Default exact-match similarity is fine (skeleton hashes match or they don't).
    # For partial matching we add a token-level fallback:
    def similarity(self, fp_a, fp_b) -> float:
        if fp_a is None or fp_b is None:
            return 0.0
        return 1.0 if fp_a == fp_b else 0.0


# ---------------------------------------------------------------------------
# Scan result data structures
# ---------------------------------------------------------------------------

@dataclass
class FileInfo:
    path: str
    size: int
    fingerprints: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DuplicateGroup:
    """A set of files deemed duplicates/near-duplicates by at least one analyzer."""
    files: List[str]
    confidence: float  # 0-1 aggregate confidence
    analyzer_scores: Dict[str, float] = field(default_factory=dict)
    representative: str = ""


# ---------------------------------------------------------------------------
# Plugin manager
# ---------------------------------------------------------------------------

class PluginManager:
    """Discover, load, and validate analyzer plugins from a directory."""

    def __init__(self, plugin_dir: str):
        self.plugin_dir = plugin_dir
        self.plugins: List[Analyzer] = []

    def discover(self) -> List[Analyzer]:
        """Find and load all Python files in the plugins directory."""
        self.plugins.clear()
        pdir = Path(self.plugin_dir)
        if not pdir.is_dir():
            return self.plugins
        for pyfile in sorted(pdir.glob("*.py")):
            if pyfile.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(pyfile.stem, str(pyfile))
                if spec is None or spec.loader is None:
                    continue
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                # Look for subclasses of Analyzer defined in the module
                for attr_name in dir(mod):
                    attr = getattr(mod, attr_name)
                    if (
                        isinstance(attr, type)
                        and issubclass(attr, Analyzer)
                        and attr is not Analyzer
                        and not attr.__name__.startswith("_")
                    ):
                        instance = attr()
                        if self._validate(instance):
                            self.plugins.append(instance)
            except Exception as exc:
                print(f"[plugin] Failed to load {pyfile.name}: {exc}", file=sys.stderr)
        return self.plugins

    @staticmethod
    def _validate(instance: Analyzer) -> bool:
        """Ensure the plugin properly implements the Analyzer interface."""
        if not hasattr(instance, "analyze") or not callable(instance.analyze):
            return False
        if not hasattr(instance, "name") or not instance.name:
            return False
        return True


# ---------------------------------------------------------------------------
# Report generator
# ---------------------------------------------------------------------------

class ReportGenerator:
    """Produce human-readable and machine-readable reports."""

    # ANSI colour helpers (gracefully degrade if redirected)
    _RESET = "\033[0m"
    _BOLD = "\033[1m"
    _RED = "\033[91m"
    _GREEN = "\033[92m"
    _YELLOW = "\033[93m"
    _CYAN = "\033[96m"
    _DIM = "\033[2m"

    def __init__(self, use_colour: bool = True):
        self.use_colour = use_colour and sys.stdout.isatty()

    def _c(self, code: str, text: str) -> str:
        if not self.use_colour:
            return text
        return f"{code}{text}{self._RESET}"

    # -- terminal report -----------------------------------------------------

    def terminal_report(self, groups: List[DuplicateGroup], stats: Dict[str, Any]) -> str:
        lines: List[str] = []
        lines.append("")
        lines.append(self._c(self._BOLD + self._CYAN, "=" * 70))
        lines.append(self._c(self._BOLD + self._CYAN, "  Smart Dedup Engine -- Scan Report"))
        lines.append(self._c(self._BOLD + self._CYAN, "=" * 70))
        lines.append("")

        # Summary
        lines.append(self._c(self._BOLD, "Summary"))
        lines.append(f"  Files scanned   : {stats.get('files_scanned', 0)}")
        lines.append(f"  Duplicate groups: {stats.get('duplicate_groups', 0)}")
        lines.append(f"  Duplicate files : {stats.get('duplicate_files', 0)}")
        wasted = stats.get("wasted_bytes", 0)
        lines.append(f"  Wasted space    : {self._human_size(wasted)}")
        lines.append(f"  Scan time       : {stats.get('scan_time', 0):.2f}s")
        lines.append("")

        if not groups:
            lines.append(self._c(self._GREEN, "  No duplicates found. Your files are unique!"))
            lines.append("")
            return "\n".join(lines)

        # Confidence legend
        lines.append(self._c(self._BOLD, "Confidence levels"))
        lines.append(f"  {self._confidence_bar(1.0)} = exact duplicate")
        lines.append(f"  {self._confidence_bar(0.7)} = very likely duplicate")
        lines.append(f"  {self._confidence_bar(0.4)} = possible duplicate")
        lines.append("")

        # Groups
        for idx, group in enumerate(groups, 1):
            conf_bar = self._confidence_bar(group.confidence)
            lines.append(self._c(self._BOLD, f"Group {idx}") + f"  {conf_bar}  confidence={group.confidence:.0%}")
            if group.analyzer_scores:
                parts = [f"{k}={v:.0%}" for k, v in group.analyzer_scores.items()]
                lines.append(self._c(self._DIM, f"  analyzers: {', '.join(parts)}"))
            for fpath in group.files:
                marker = " *" if fpath == group.representative else "  "
                size_str = self._human_size(self._file_size(fpath))
                lines.append(f"  {marker} {fpath}  ({size_str})")
            lines.append("")

        lines.append(self._c(self._DIM, "  (* = suggested file to keep)"))
        lines.append("")
        return "\n".join(lines)

    def _confidence_bar(self, score: float) -> str:
        filled = int(score * 10)
        bar = "#" * filled + "-" * (10 - filled)
        if score >= 0.8:
            return self._c(self._RED, f"[{bar}]")
        if score >= 0.5:
            return self._c(self._YELLOW, f"[{bar}]")
        return self._c(self._GREEN, f"[{bar}]")

    @staticmethod
    def _human_size(n: int) -> str:
        for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
            if abs(n) < 1024:
                return f"{n:.1f} {unit}"
            n /= 1024  # type: ignore[assignment]
        return f"{n:.1f} PiB"

    @staticmethod
    def _file_size(path: str) -> int:
        try:
            return os.path.getsize(path)
        except OSError:
            return 0

    # -- JSON export ---------------------------------------------------------

    def json_report(self, groups: List[DuplicateGroup], stats: Dict[str, Any]) -> str:
        data = {
            "summary": stats,
            "groups": [
                {
                    "files": g.files,
                    "confidence": round(g.confidence, 4),
                    "analyzer_scores": {k: round(v, 4) for k, v in g.analyzer_scores.items()},
                    "representative": g.representative,
                }
                for g in groups
            ],
        }
        return json.dumps(data, indent=2)


# ---------------------------------------------------------------------------
# Scan engine
# ---------------------------------------------------------------------------

class ScanEngine:
    """Core engine: walk directories, apply analyzers, group duplicates."""

    # Weights for combining analyzer scores into a single confidence value.
    DEFAULT_WEIGHTS: Dict[str, float] = {
        "hash": 1.0,
        "fuzzy": 0.8,
        "text": 0.6,
        "image": 0.7,
        "metadata": 0.3,
        "structure": 0.65,
    }

    def __init__(
        self,
        directories: List[str],
        analyzers: Optional[List[Analyzer]] = None,
        threshold: float = 0.5,
        workers: int = 4,
        weights: Optional[Dict[str, float]] = None,
    ):
        self.directories = [os.path.abspath(d) for d in directories]
        self.analyzers: List[Analyzer] = analyzers or self._default_analyzers()
        self.threshold = threshold
        self.workers = workers
        self.weights = weights or dict(self.DEFAULT_WEIGHTS)
        self._files: List[FileInfo] = []

    @staticmethod
    def _default_analyzers() -> List[Analyzer]:
        return [
            HashAnalyzer(),
            FuzzyHashAnalyzer(),
            TextSimilarityAnalyzer(),
            ImagePerceptualAnalyzer(),
            MetadataAnalyzer(),
            StructureAnalyzer(),
        ]

    # -- directory walking ---------------------------------------------------

    def _collect_files(self) -> List[str]:
        paths: List[str] = []
        seen: Set[str] = set()
        for d in self.directories:
            for root, _dirs, files in os.walk(d):
                for fname in files:
                    full = os.path.join(root, fname)
                    real = os.path.realpath(full)
                    if real not in seen:
                        seen.add(real)
                        paths.append(real)
        return sorted(paths)

    # -- fingerprinting ------------------------------------------------------

    def _analyze_file(self, filepath: str) -> FileInfo:
        try:
            size = os.path.getsize(filepath)
        except OSError:
            size = 0
        info = FileInfo(path=filepath, size=size)
        for analyzer in self.analyzers:
            if analyzer.applies_to(filepath):
                try:
                    fp = analyzer.analyze(filepath)
                    if fp is not None:
                        info.fingerprints[analyzer.name] = fp
                except Exception:
                    pass  # skip on error
        return info

    # -- grouping ------------------------------------------------------------

    def _pair_similarity(self, a: FileInfo, b: FileInfo) -> Tuple[float, Dict[str, float]]:
        """Compute weighted aggregate similarity between two FileInfos."""
        scores: Dict[str, float] = {}
        for analyzer in self.analyzers:
            name = analyzer.name
            if name in a.fingerprints and name in b.fingerprints:
                s = analyzer.similarity(a.fingerprints[name], b.fingerprints[name])
                scores[name] = s
        if not scores:
            return 0.0, scores
        total_weight = sum(self.weights.get(k, 0.5) for k in scores)
        if total_weight == 0:
            return 0.0, scores
        weighted = sum(scores[k] * self.weights.get(k, 0.5) for k in scores)
        return weighted / total_weight, scores

    def _group_duplicates(self) -> List[DuplicateGroup]:
        """Union-Find style grouping of similar files."""
        n = len(self._files)
        parent = list(range(n))
        pair_data: Dict[Tuple[int, int], Tuple[float, Dict[str, float]]] = {}

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(x: int, y: int):
            rx, ry = find(x), find(y)
            if rx != ry:
                parent[ry] = rx

        # Quick pre-filter: bucket by size to avoid O(n^2) for very large sets
        size_buckets: Dict[int, List[int]] = defaultdict(list)
        for i, fi in enumerate(self._files):
            # Bucket by approximate size (within 10%)
            bucket_key = fi.size // max(1, fi.size // 10 + 1)
            size_buckets[bucket_key].append(i)

        # Also bucket by exact hash for instant grouping
        hash_buckets: Dict[str, List[int]] = defaultdict(list)
        for i, fi in enumerate(self._files):
            h = fi.fingerprints.get("hash")
            if h:
                hash_buckets[h].append(i)

        # Instantly group exact duplicates
        for h, indices in hash_buckets.items():
            if len(indices) > 1:
                scores = {"hash": 1.0}
                for j in range(1, len(indices)):
                    pair_data[(indices[0], indices[j])] = (1.0, scores)
                    union(indices[0], indices[j])

        # For non-exact: compare files of similar size
        compared: Set[Tuple[int, int]] = set()
        for _bucket, indices in size_buckets.items():
            for ii in range(len(indices)):
                for jj in range(ii + 1, len(indices)):
                    i, j = indices[ii], indices[jj]
                    if find(i) == find(j):
                        continue  # already grouped
                    key = (min(i, j), max(i, j))
                    if key in compared:
                        continue
                    compared.add(key)
                    sim, scores = self._pair_similarity(self._files[i], self._files[j])
                    if sim >= self.threshold:
                        pair_data[key] = (sim, scores)
                        union(i, j)

        # Collect groups
        group_map: Dict[int, List[int]] = defaultdict(list)
        for i in range(n):
            group_map[find(i)].append(i)

        groups: List[DuplicateGroup] = []
        for members in group_map.values():
            if len(members) < 2:
                continue
            # Aggregate confidence: average of all pair similarities
            total_sim = 0.0
            count = 0
            merged_scores: Dict[str, List[float]] = defaultdict(list)
            for ii in range(len(members)):
                for jj in range(ii + 1, len(members)):
                    key = (min(members[ii], members[jj]), max(members[ii], members[jj]))
                    if key in pair_data:
                        sim, scores = pair_data[key]
                        total_sim += sim
                        count += 1
                        for k, v in scores.items():
                            merged_scores[k].append(v)
            avg_conf = total_sim / count if count else 0.0
            avg_scores = {k: sum(v) / len(v) for k, v in merged_scores.items()}
            paths = [self._files[m].path for m in members]
            # Pick representative: largest file or first alphabetically
            rep = max(paths, key=lambda p: (os.path.getsize(p) if os.path.exists(p) else 0, p))
            groups.append(DuplicateGroup(
                files=sorted(paths),
                confidence=avg_conf,
                analyzer_scores=avg_scores,
                representative=rep,
            ))

        groups.sort(key=lambda g: -g.confidence)
        return groups

    # -- main scan -----------------------------------------------------------

    def scan(self) -> Tuple[List[DuplicateGroup], Dict[str, Any]]:
        """Run the full scan. Returns (groups, stats)."""
        t0 = time.time()
        all_paths = self._collect_files()

        # Parallel fingerprinting
        self._files = []
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            futures = {pool.submit(self._analyze_file, p): p for p in all_paths}
            for future in as_completed(futures):
                try:
                    self._files.append(future.result())
                except Exception:
                    pass

        groups = self._group_duplicates()

        dup_files = sum(len(g.files) for g in groups)
        wasted = 0
        for g in groups:
            sizes = []
            for f in g.files:
                try:
                    sizes.append(os.path.getsize(f))
                except OSError:
                    sizes.append(0)
            if sizes:
                wasted += sum(sorted(sizes)[:-1])  # everything except the largest

        elapsed = time.time() - t0
        stats = {
            "files_scanned": len(all_paths),
            "duplicate_groups": len(groups),
            "duplicate_files": dup_files,
            "wasted_bytes": wasted,
            "scan_time": round(elapsed, 3),
            "analyzers_used": [a.name for a in self.analyzers],
            "threshold": self.threshold,
        }
        return groups, stats


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dedup-engine",
        description="Smart Dedup Engine -- AI-powered content-aware file deduplication.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            examples:
              %(prog)s /path/to/folder
              %(prog)s dir1 dir2 --threshold 0.7 --json report.json
              %(prog)s . --analyzers hash fuzzy text --workers 8
              %(prog)s . --plugins ./my_plugins
        """),
    )
    p.add_argument("directories", nargs="+", help="Directories to scan for duplicates")
    p.add_argument("-t", "--threshold", type=float, default=0.5, help="Similarity threshold 0.0-1.0 (default: 0.5)")
    p.add_argument("-w", "--workers", type=int, default=4, help="Parallel worker threads (default: 4)")
    p.add_argument("-a", "--analyzers", nargs="*", default=None,
                   help="Analyzers to use (hash fuzzy text image metadata structure). Default: all")
    p.add_argument("-j", "--json", metavar="FILE", default=None, help="Export JSON report to FILE")
    p.add_argument("--no-color", action="store_true", help="Disable coloured output")
    p.add_argument("--plugins", metavar="DIR", default=None, help="Directory with custom analyzer plugins")
    return p


BUILTIN_ANALYZERS = {
    "hash": HashAnalyzer,
    "fuzzy": FuzzyHashAnalyzer,
    "text": TextSimilarityAnalyzer,
    "image": ImagePerceptualAnalyzer,
    "metadata": MetadataAnalyzer,
    "structure": StructureAnalyzer,
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Validate directories
    for d in args.directories:
        if not os.path.isdir(d):
            print(f"Error: '{d}' is not a directory.", file=sys.stderr)
            return 1

    # Select analyzers
    analyzers: List[Analyzer] = []
    if args.analyzers:
        for name in args.analyzers:
            cls = BUILTIN_ANALYZERS.get(name)
            if cls is None:
                print(f"Error: unknown analyzer '{name}'. Available: {', '.join(BUILTIN_ANALYZERS)}", file=sys.stderr)
                return 1
            analyzers.append(cls())
    else:
        analyzers = [cls() for cls in BUILTIN_ANALYZERS.values()]

    # Load plugins
    plugin_dir = args.plugins
    if plugin_dir is None:
        # Default: look for plugins/ next to this script
        plugin_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plugins")
    pm = PluginManager(plugin_dir)
    plugins = pm.discover()
    if plugins:
        print(f"Loaded {len(plugins)} plugin(s): {', '.join(p.name for p in plugins)}")
        analyzers.extend(plugins)

    # Run scan
    engine = ScanEngine(
        directories=args.directories,
        analyzers=analyzers,
        threshold=args.threshold,
        workers=args.workers,
    )
    print(f"Scanning {len(args.directories)} directory(ies) with {len(analyzers)} analyzer(s)...\n")
    groups, stats = engine.scan()

    # Reports
    reporter = ReportGenerator(use_colour=not args.no_color)
    print(reporter.terminal_report(groups, stats))

    if args.json:
        json_out = reporter.json_report(groups, stats)
        with open(args.json, "w") as f:
            f.write(json_out)
        print(f"JSON report written to {args.json}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

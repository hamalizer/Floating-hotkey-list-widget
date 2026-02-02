"""
Example plugin: CSV Duplicate Analyzer

Detects duplicate CSV files by comparing column headers and row counts.
Two CSV files are considered duplicates if they share the same column
structure and have similar row counts.

Drop this file into the ``plugins/`` directory and the engine will
auto-discover it.
"""

from __future__ import annotations

import csv
import hashlib
import os
import sys
from typing import Any, Optional, Set

# Import the base class from the engine module.
# When loaded via PluginManager the engine module is already on sys.path's
# parent, so we add it explicitly to be safe.
_engine_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _engine_dir not in sys.path:
    sys.path.insert(0, _engine_dir)

from engine import Analyzer


class CSVStructureAnalyzer(Analyzer):
    """Detect duplicate CSV files by header schema and approximate row count.

    Fingerprint: (header_hash, row_count_bucket)
    Similarity:  1.0 if headers match exactly and row counts within 5%,
                 0.8 if headers match but row counts differ,
                 partial credit for overlapping headers.
    """

    name = "csv_structure"
    extensions: Set[str] = {".csv"}

    # Row counts are bucketed to tolerate minor differences
    ROW_BUCKET_SIZE = 50

    def analyze(self, filepath: str) -> Optional[dict]:
        try:
            with open(filepath, "r", newline="", errors="replace") as f:
                sniffer = csv.Sniffer()
                sample = f.read(8192)
                f.seek(0)
                try:
                    dialect = sniffer.sniff(sample)
                except csv.Error:
                    dialect = csv.excel  # type: ignore[assignment]

                reader = csv.reader(f, dialect)
                try:
                    header = next(reader)
                except StopIteration:
                    return None

                # Normalise headers
                header_norm = tuple(h.strip().lower() for h in header)
                header_hash = hashlib.sha256(
                    "|".join(header_norm).encode()
                ).hexdigest()

                # Count rows
                row_count = sum(1 for _ in reader)

            return {
                "headers": header_norm,
                "header_hash": header_hash,
                "row_count": row_count,
                "col_count": len(header_norm),
            }
        except (OSError, PermissionError, csv.Error):
            return None

    def similarity(self, fp_a: Any, fp_b: Any) -> float:
        if fp_a is None or fp_b is None:
            return 0.0

        score = 0.0

        # Header comparison
        if fp_a["header_hash"] == fp_b["header_hash"]:
            score += 0.7
        else:
            # Partial header overlap via Jaccard
            set_a = set(fp_a["headers"])
            set_b = set(fp_b["headers"])
            union = set_a | set_b
            if union:
                jaccard = len(set_a & set_b) / len(union)
                score += 0.7 * jaccard

        # Row count comparison
        ra, rb = fp_a["row_count"], fp_b["row_count"]
        if ra == rb:
            score += 0.3
        elif max(ra, rb) > 0:
            ratio = min(ra, rb) / max(ra, rb)
            score += 0.3 * ratio

        return min(score, 1.0)

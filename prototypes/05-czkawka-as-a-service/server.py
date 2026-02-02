#!/usr/bin/env python3
"""
Czkawka-as-a-Service: A REST API microservice reimagining Czkawka's
file analysis capabilities as a network service.

Usage:
    python server.py [--port PORT] [--host HOST]

Requires only Python stdlib.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------
START_TIME = time.time()
scans: dict = {}            # scan_id -> scan dict
scans_lock = threading.Lock()
active_scan_count = 0
active_scan_lock = threading.Lock()
MAX_CONCURRENT_SCANS = 5
request_log: list = []      # list of {timestamp, method, path}
request_log_lock = threading.Lock()

VALID_SCAN_TYPES = {"duplicates", "empty", "big", "temp", "bad_ext"}

KNOWN_TEMP_EXTENSIONS = {
    ".tmp", ".temp", ".bak", ".swp", ".swo", ".~",
    ".cache", ".log", ".old", ".orig", ".pyc", ".pyo",
}

KNOWN_EXTENSIONS_FOR_TYPES = {
    ".jpg": "image", ".jpeg": "image", ".png": "image", ".gif": "image",
    ".bmp": "image", ".tiff": "image", ".webp": "image", ".svg": "image",
    ".mp3": "audio", ".wav": "audio", ".flac": "audio", ".ogg": "audio",
    ".aac": "audio", ".wma": "audio", ".m4a": "audio",
    ".mp4": "video", ".avi": "video", ".mkv": "video", ".mov": "video",
    ".wmv": "video", ".flv": "video", ".webm": "video",
    ".txt": "text", ".md": "text", ".rst": "text", ".csv": "text",
    ".pdf": "document", ".doc": "document", ".docx": "document",
    ".xls": "document", ".xlsx": "document",
    ".py": "code", ".js": "code", ".ts": "code", ".java": "code",
    ".c": "code", ".cpp": "code", ".h": "code", ".rs": "code",
    ".go": "code", ".rb": "code", ".sh": "code",
    ".zip": "archive", ".tar": "archive", ".gz": "archive",
    ".bz2": "archive", ".xz": "archive", ".7z": "archive", ".rar": "archive",
}

BIG_FILE_THRESHOLD = 10 * 1024 * 1024  # 10 MB


# ---------------------------------------------------------------------------
# Scanning engine
# ---------------------------------------------------------------------------

def _hash_file(path: str, block_size: int = 65536) -> str | None:
    """Return SHA-256 hex digest of a file, or None on error."""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                buf = f.read(block_size)
                if not buf:
                    break
                h.update(buf)
        return h.hexdigest()
    except (OSError, PermissionError):
        return None


def _walk_files(root: str):
    """Yield (filepath, stat) for every regular file under *root*."""
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            try:
                st = os.stat(fp)
                if not os.path.isfile(fp):
                    continue
                yield fp, st
            except (OSError, PermissionError):
                continue


def _scan_duplicates(root: str, progress_cb):
    """Find duplicate files by size then SHA-256."""
    size_map: dict[int, list[str]] = defaultdict(list)
    file_count = 0
    for fp, st in _walk_files(root):
        size_map[st.st_size].append(fp)
        file_count += 1
        if file_count % 200 == 0:
            progress_cb(f"Indexed {file_count} files...")

    candidates = {sz: paths for sz, paths in size_map.items() if len(paths) > 1 and sz > 0}
    progress_cb(f"Hashing {sum(len(p) for p in candidates.values())} candidate files...")

    groups: list[dict] = []
    hashed = 0
    hash_map: dict[str, list[str]] = defaultdict(list)
    for _sz, paths in candidates.items():
        for fp in paths:
            digest = _hash_file(fp)
            if digest:
                hash_map[digest].append(fp)
            hashed += 1
            if hashed % 100 == 0:
                progress_cb(f"Hashed {hashed} files...")

    for digest, paths in hash_map.items():
        if len(paths) > 1:
            groups.append({
                "hash": digest,
                "size": os.path.getsize(paths[0]) if os.path.exists(paths[0]) else 0,
                "files": paths,
            })

    return {
        "total_files_scanned": file_count,
        "duplicate_groups": len(groups),
        "total_duplicates": sum(len(g["files"]) - 1 for g in groups),
        "wasted_space": sum(g["size"] * (len(g["files"]) - 1) for g in groups),
        "groups": groups,
    }


def _scan_empty(root: str, progress_cb):
    """Find empty files and empty directories."""
    empty_files: list[str] = []
    empty_dirs: list[str] = []
    count = 0
    for fp, st in _walk_files(root):
        if st.st_size == 0:
            empty_files.append(fp)
        count += 1
        if count % 500 == 0:
            progress_cb(f"Checked {count} files...")

    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        if not dirnames and not filenames:
            empty_dirs.append(dirpath)

    return {
        "empty_files": empty_files,
        "empty_dirs": empty_dirs,
        "total_empty_files": len(empty_files),
        "total_empty_dirs": len(empty_dirs),
    }


def _scan_big(root: str, progress_cb):
    """Find files larger than the threshold."""
    big: list[dict] = []
    count = 0
    for fp, st in _walk_files(root):
        if st.st_size >= BIG_FILE_THRESHOLD:
            big.append({"path": fp, "size": st.st_size})
        count += 1
        if count % 500 == 0:
            progress_cb(f"Checked {count} files...")

    big.sort(key=lambda x: x["size"], reverse=True)
    return {
        "threshold_bytes": BIG_FILE_THRESHOLD,
        "big_files": big,
        "total": len(big),
        "total_size": sum(f["size"] for f in big),
    }


def _scan_temp(root: str, progress_cb):
    """Find temporary / cache files."""
    temps: list[dict] = []
    count = 0
    for fp, st in _walk_files(root):
        ext = os.path.splitext(fp)[1].lower()
        if ext in KNOWN_TEMP_EXTENSIONS:
            temps.append({"path": fp, "size": st.st_size, "ext": ext})
        count += 1
        if count % 500 == 0:
            progress_cb(f"Checked {count} files...")

    return {
        "temp_files": temps,
        "total": len(temps),
        "total_size": sum(f["size"] for f in temps),
    }


def _scan_bad_ext(root: str, progress_cb):
    """Find files whose extension may not match content type heuristic."""
    # Very basic: read first few bytes for magic numbers and compare.
    MAGIC = {
        b"\x89PNG": "image",
        b"\xff\xd8\xff": "image",
        b"GIF8": "image",
        b"PK\x03\x04": "archive",
        b"PK\x05\x06": "archive",
        b"\x1f\x8b": "archive",
        b"Rar!": "archive",
        b"%PDF": "document",
        b"ID3": "audio",
        b"\xff\xfb": "audio",
        b"\x00\x00\x00\x1cftyp": "video",
        b"\x00\x00\x00\x18ftyp": "video",
        b"\x00\x00\x00\x20ftyp": "video",
    }

    bad: list[dict] = []
    count = 0
    for fp, st in _walk_files(root):
        ext = os.path.splitext(fp)[1].lower()
        expected_type = KNOWN_EXTENSIONS_FOR_TYPES.get(ext)
        if expected_type:
            try:
                with open(fp, "rb") as f:
                    header = f.read(16)
                detected = None
                for magic, mtype in MAGIC.items():
                    if header.startswith(magic):
                        detected = mtype
                        break
                if detected and detected != expected_type:
                    bad.append({
                        "path": fp,
                        "extension": ext,
                        "expected_type": expected_type,
                        "detected_type": detected,
                    })
            except (OSError, PermissionError):
                pass
        count += 1
        if count % 500 == 0:
            progress_cb(f"Checked {count} files...")

    return {
        "bad_extension_files": bad,
        "total": len(bad),
    }


SCAN_RUNNERS = {
    "duplicates": _scan_duplicates,
    "empty": _scan_empty,
    "big": _scan_big,
    "temp": _scan_temp,
    "bad_ext": _scan_bad_ext,
}


def _run_scan(scan_id: str, path: str, scan_types: list[str]):
    """Background worker for a scan."""
    global active_scan_count

    def progress_cb(msg: str):
        with scans_lock:
            scans[scan_id]["progress"] = msg

    try:
        with scans_lock:
            scans[scan_id]["status"] = "running"
            scans[scan_id]["started_at"] = _now_iso()

        results = {}
        for i, stype in enumerate(scan_types):
            with scans_lock:
                scans[scan_id]["current_type"] = stype
                scans[scan_id]["progress"] = f"Running {stype} scan ({i+1}/{len(scan_types)})..."
            runner = SCAN_RUNNERS.get(stype)
            if runner:
                results[stype] = runner(path, progress_cb)

        with scans_lock:
            scans[scan_id]["status"] = "completed"
            scans[scan_id]["completed_at"] = _now_iso()
            scans[scan_id]["results"] = results
            scans[scan_id]["progress"] = "Done"
            scans[scan_id]["current_type"] = None
    except Exception as exc:
        with scans_lock:
            scans[scan_id]["status"] = "error"
            scans[scan_id]["error"] = str(exc)
            scans[scan_id]["completed_at"] = _now_iso()
    finally:
        with active_scan_lock:
            active_scan_count -= 1


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _human_size(n: int | float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def _format_report(scan: dict) -> str:
    """Build a plain-text report for a completed scan."""
    lines = []
    lines.append(f"Czkawka-as-a-Service Scan Report")
    lines.append(f"================================")
    lines.append(f"Scan ID  : {scan['id']}")
    lines.append(f"Path     : {scan['path']}")
    lines.append(f"Types    : {', '.join(scan['scan_types'])}")
    lines.append(f"Status   : {scan['status']}")
    lines.append(f"Created  : {scan['created_at']}")
    if scan.get("started_at"):
        lines.append(f"Started  : {scan['started_at']}")
    if scan.get("completed_at"):
        lines.append(f"Completed: {scan['completed_at']}")
    lines.append("")

    results = scan.get("results", {})

    if "duplicates" in results:
        d = results["duplicates"]
        lines.append(f"--- Duplicates ---")
        lines.append(f"Files scanned     : {d['total_files_scanned']}")
        lines.append(f"Duplicate groups  : {d['duplicate_groups']}")
        lines.append(f"Total duplicates  : {d['total_duplicates']}")
        lines.append(f"Wasted space      : {_human_size(d['wasted_space'])}")
        for g in d["groups"][:20]:
            lines.append(f"  [{g['hash'][:12]}...] {_human_size(g['size'])}")
            for fp in g["files"]:
                lines.append(f"    - {fp}")
        if len(d["groups"]) > 20:
            lines.append(f"  ... and {len(d['groups']) - 20} more groups")
        lines.append("")

    if "empty" in results:
        e = results["empty"]
        lines.append(f"--- Empty Files/Dirs ---")
        lines.append(f"Empty files : {e['total_empty_files']}")
        lines.append(f"Empty dirs  : {e['total_empty_dirs']}")
        for fp in e["empty_files"][:30]:
            lines.append(f"  [file] {fp}")
        for dp in e["empty_dirs"][:30]:
            lines.append(f"  [dir]  {dp}")
        lines.append("")

    if "big" in results:
        b = results["big"]
        lines.append(f"--- Big Files (>{_human_size(b['threshold_bytes'])}) ---")
        lines.append(f"Count      : {b['total']}")
        lines.append(f"Total size : {_human_size(b['total_size'])}")
        for f in b["big_files"][:30]:
            lines.append(f"  {_human_size(f['size']):>12s}  {f['path']}")
        lines.append("")

    if "temp" in results:
        t = results["temp"]
        lines.append(f"--- Temporary Files ---")
        lines.append(f"Count      : {t['total']}")
        lines.append(f"Total size : {_human_size(t['total_size'])}")
        for f in t["temp_files"][:30]:
            lines.append(f"  {f['ext']:>8s}  {_human_size(f['size']):>10s}  {f['path']}")
        lines.append("")

    if "bad_ext" in results:
        bx = results["bad_ext"]
        lines.append(f"--- Bad Extensions ---")
        lines.append(f"Count : {bx['total']}")
        for f in bx["bad_extension_files"][:30]:
            lines.append(f"  {f['path']}  (ext says {f['expected_type']}, content looks like {f['detected_type']})")
        lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Embedded Web UI
# ---------------------------------------------------------------------------

WEB_UI_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Czkawka-as-a-Service</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  background:#0f172a;color:#e2e8f0;line-height:1.6;padding:20px}
.container{max-width:960px;margin:0 auto}
h1{font-size:1.8rem;margin-bottom:.3rem;color:#38bdf8}
.subtitle{color:#94a3b8;margin-bottom:1.5rem;font-size:.9rem}
.card{background:#1e293b;border:1px solid #334155;border-radius:8px;padding:20px;margin-bottom:16px}
.card h2{font-size:1.1rem;color:#38bdf8;margin-bottom:12px}
label{display:block;font-size:.85rem;color:#94a3b8;margin-bottom:4px}
input[type=text]{width:100%;padding:8px 12px;border:1px solid #475569;border-radius:6px;
  background:#0f172a;color:#e2e8f0;font-size:.9rem;margin-bottom:12px}
input[type=text]:focus{outline:none;border-color:#38bdf8}
.checks{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:14px}
.checks label{display:flex;align-items:center;gap:6px;cursor:pointer;color:#e2e8f0;font-size:.9rem}
button{padding:8px 18px;border:none;border-radius:6px;font-size:.9rem;cursor:pointer;
  background:#38bdf8;color:#0f172a;font-weight:600;transition:background .15s}
button:hover{background:#7dd3fc}
button.danger{background:#ef4444;color:#fff}
button.danger:hover{background:#f87171}
button:disabled{opacity:.5;cursor:not-allowed}
table{width:100%;border-collapse:collapse;font-size:.85rem;margin-top:8px}
th,td{padding:8px 10px;text-align:left;border-bottom:1px solid #334155}
th{color:#94a3b8;font-weight:600;font-size:.8rem;text-transform:uppercase;letter-spacing:.5px}
.badge{display:inline-block;padding:2px 8px;border-radius:10px;font-size:.75rem;font-weight:600}
.badge.running{background:#854d0e;color:#fbbf24}
.badge.completed{background:#14532d;color:#4ade80}
.badge.pending{background:#1e3a5f;color:#60a5fa}
.badge.error{background:#7f1d1d;color:#fca5a5}
.result-section{margin-top:10px;padding:10px;background:#0f172a;border-radius:6px;font-size:.82rem}
.result-section h3{font-size:.9rem;color:#38bdf8;margin-bottom:6px}
.file-list{max-height:200px;overflow-y:auto;padding-left:16px}
.file-list li{padding:2px 0;word-break:break-all}
.status-bar{display:flex;gap:20px;font-size:.85rem;color:#94a3b8;margin-bottom:10px}
.status-bar span{color:#e2e8f0;font-weight:600}
#msg{padding:10px;border-radius:6px;margin-bottom:12px;display:none;font-size:.85rem}
#msg.ok{display:block;background:#14532d;color:#4ade80}
#msg.err{display:block;background:#7f1d1d;color:#fca5a5}
</style>
</head>
<body>
<div class="container">
<h1>Czkawka-as-a-Service</h1>
<p class="subtitle">File analysis microservice &mdash; find duplicates, empties, big files, and more.</p>

<div id="msg"></div>

<div class="card" id="status-card">
  <h2>Server Status</h2>
  <div class="status-bar">
    Uptime: <span id="s-uptime">-</span> &nbsp;|&nbsp;
    Total scans: <span id="s-total">-</span> &nbsp;|&nbsp;
    Active: <span id="s-active">-</span>
  </div>
</div>

<div class="card">
  <h2>New Scan</h2>
  <label for="scan-path">Directory Path</label>
  <input type="text" id="scan-path" placeholder="/home/user/Documents">
  <label>Scan Types</label>
  <div class="checks">
    <label><input type="checkbox" value="duplicates" checked> Duplicates</label>
    <label><input type="checkbox" value="empty" checked> Empty</label>
    <label><input type="checkbox" value="big"> Big Files</label>
    <label><input type="checkbox" value="temp"> Temp Files</label>
    <label><input type="checkbox" value="bad_ext"> Bad Extensions</label>
  </div>
  <button id="btn-scan" onclick="startScan()">Start Scan</button>
</div>

<div class="card">
  <h2>Scans</h2>
  <div id="scans-list"><p style="color:#64748b">No scans yet.</p></div>
</div>

<div class="card" id="detail-card" style="display:none">
  <h2>Scan Details</h2>
  <div id="detail-content"></div>
</div>
</div>

<script>
const API = "";
let refreshTimer = null;

function msg(text, ok) {
  const el = document.getElementById("msg");
  el.textContent = text;
  el.className = ok ? "ok" : "err";
  setTimeout(() => el.style.display === "block" && (el.style.display = "none"), 4000);
}

async function api(method, path, body) {
  const opts = {method, headers: {"Content-Type": "application/json"}};
  if (body) opts.body = JSON.stringify(body);
  const r = await fetch(API + path, opts);
  return r.json();
}

function humanSize(b) {
  for (const u of ["B","KB","MB","GB","TB"]) {
    if (Math.abs(b) < 1024) return b.toFixed(1) + " " + u;
    b /= 1024;
  }
  return b.toFixed(1) + " PB";
}

async function refreshStatus() {
  try {
    const d = await api("GET", "/api/status");
    document.getElementById("s-uptime").textContent = d.uptime_human;
    document.getElementById("s-total").textContent = d.total_scans;
    document.getElementById("s-active").textContent = d.active_scans;
  } catch(e) {}
}

async function refreshScans() {
  try {
    const d = await api("GET", "/api/scans");
    const el = document.getElementById("scans-list");
    if (!d.scans || d.scans.length === 0) {
      el.innerHTML = '<p style="color:#64748b">No scans yet.</p>';
      return;
    }
    let html = '<table><tr><th>ID</th><th>Path</th><th>Types</th><th>Status</th><th>Actions</th></tr>';
    for (const s of d.scans) {
      const short = s.id.slice(0,8);
      html += `<tr>
        <td title="${s.id}">${short}...</td>
        <td>${s.path}</td>
        <td>${s.scan_types.join(", ")}</td>
        <td><span class="badge ${s.status}">${s.status}</span></td>
        <td><button onclick="viewScan('${s.id}')">View</button></td>
      </tr>`;
    }
    html += "</table>";
    el.innerHTML = html;

    // keep refreshing if any scan is still running
    const anyRunning = d.scans.some(s => s.status === "running" || s.status === "pending");
    if (anyRunning && !refreshTimer) {
      refreshTimer = setInterval(() => { refreshScans(); refreshStatus(); }, 2000);
    } else if (!anyRunning && refreshTimer) {
      clearInterval(refreshTimer);
      refreshTimer = null;
    }
  } catch(e) {}
}

async function startScan() {
  const path = document.getElementById("scan-path").value.trim();
  if (!path) { msg("Enter a directory path", false); return; }
  const types = [...document.querySelectorAll(".checks input:checked")].map(c => c.value);
  if (types.length === 0) { msg("Select at least one scan type", false); return; }
  try {
    const d = await api("POST", "/api/scan", {path, scan_types: types});
    if (d.error) { msg(d.error, false); return; }
    msg("Scan started: " + d.scan_id, true);
    refreshScans();
    refreshStatus();
    if (!refreshTimer) refreshTimer = setInterval(() => { refreshScans(); refreshStatus(); }, 2000);
  } catch(e) { msg("Failed: " + e, false); }
}

async function viewScan(id) {
  try {
    const d = await api("GET", "/api/scan/" + id);
    const card = document.getElementById("detail-card");
    const content = document.getElementById("detail-content");
    card.style.display = "block";
    let html = `<p><strong>ID:</strong> ${d.id}<br>
      <strong>Path:</strong> ${d.path}<br>
      <strong>Types:</strong> ${d.scan_types.join(", ")}<br>
      <strong>Status:</strong> <span class="badge ${d.status}">${d.status}</span><br>
      <strong>Progress:</strong> ${d.progress || "-"}</p>`;

    const r = d.results || {};

    if (r.duplicates) {
      html += `<div class="result-section"><h3>Duplicates</h3>
        <p>Groups: ${r.duplicates.duplicate_groups} | Wasted: ${humanSize(r.duplicates.wasted_space)}</p>
        <ul class="file-list">`;
      for (const g of (r.duplicates.groups || []).slice(0,15)) {
        html += `<li><strong>${g.hash.slice(0,10)}...</strong> (${humanSize(g.size)})`;
        for (const f of g.files) html += `<br>&nbsp;&nbsp;${f}`;
        html += `</li>`;
      }
      html += `</ul></div>`;
    }
    if (r.empty) {
      html += `<div class="result-section"><h3>Empty</h3>
        <p>Files: ${r.empty.total_empty_files} | Dirs: ${r.empty.total_empty_dirs}</p>
        <ul class="file-list">`;
      for (const f of r.empty.empty_files.slice(0,20)) html += `<li>${f}</li>`;
      for (const f of r.empty.empty_dirs.slice(0,20)) html += `<li>[dir] ${f}</li>`;
      html += `</ul></div>`;
    }
    if (r.big) {
      html += `<div class="result-section"><h3>Big Files</h3>
        <p>Count: ${r.big.total} | Total: ${humanSize(r.big.total_size)}</p>
        <ul class="file-list">`;
      for (const f of r.big.big_files.slice(0,20)) html += `<li>${humanSize(f.size)} - ${f.path}</li>`;
      html += `</ul></div>`;
    }
    if (r.temp) {
      html += `<div class="result-section"><h3>Temp Files</h3>
        <p>Count: ${r.temp.total} | Size: ${humanSize(r.temp.total_size)}</p>
        <ul class="file-list">`;
      for (const f of r.temp.temp_files.slice(0,20)) html += `<li>${f.ext} - ${f.path}</li>`;
      html += `</ul></div>`;
    }
    if (r.bad_ext) {
      html += `<div class="result-section"><h3>Bad Extensions</h3>
        <p>Count: ${r.bad_ext.total}</p>
        <ul class="file-list">`;
      for (const f of r.bad_ext.bad_extension_files.slice(0,20))
        html += `<li>${f.path} (${f.expected_type} -> ${f.detected_type})</li>`;
      html += `</ul></div>`;
    }

    content.innerHTML = html;
    card.scrollIntoView({behavior: "smooth"});
  } catch(e) { msg("Failed to load scan: " + e, false); }
}

refreshStatus();
refreshScans();
setInterval(refreshStatus, 10000);
</script>
</body>
</html>"""


# ---------------------------------------------------------------------------
# HTTP Handler
# ---------------------------------------------------------------------------

class CzkawkaHandler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        ts = _now_iso()
        msg = fmt % args
        with request_log_lock:
            request_log.append({"timestamp": ts, "message": msg})
            if len(request_log) > 500:
                del request_log[:100]
        sys.stderr.write(f"[{ts}] {msg}\n")

    # -- helpers --
    def _set_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _json_response(self, data, status=200):
        body = json.dumps(data, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self._set_cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _text_response(self, text, status=200):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self._set_cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _html_response(self, html, status=200):
        body = html.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self._set_cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw)

    def _route(self, path: str):
        """Return (handler_name, match_groups)."""
        routes = [
            (r"^/$", "index"),
            (r"^/api/health$", "health"),
            (r"^/api/status$", "status"),
            (r"^/api/scans$", "scans_list"),
            (r"^/api/scan$", "scan_create"),
            (r"^/api/scan/([a-f0-9\-]+)$", "scan_detail"),
            (r"^/api/scan/([a-f0-9\-]+)/files$", "scan_delete_files"),
            (r"^/api/report/([a-f0-9\-]+)$", "scan_report"),
        ]
        for pattern, name in routes:
            m = re.match(pattern, path)
            if m:
                return name, m.groups()
        return None, ()

    # -- verbs --

    def do_OPTIONS(self):
        self.send_response(204)
        self._set_cors()
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        route, args = self._route(parsed.path)

        if route == "index":
            self._html_response(WEB_UI_HTML)
        elif route == "health":
            self._json_response({"status": "ok", "timestamp": _now_iso()})
        elif route == "status":
            self._handle_status()
        elif route == "scans_list":
            self._handle_scans_list()
        elif route == "scan_detail":
            self._handle_scan_detail(args[0])
        elif route == "scan_report":
            self._handle_report(args[0])
        else:
            self._json_response({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        route, args = self._route(parsed.path)

        if route == "scan_create":
            self._handle_scan_create()
        else:
            self._json_response({"error": "Not found"}, 404)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        route, args = self._route(parsed.path)

        if route == "scan_delete_files":
            self._handle_delete_files(args[0])
        else:
            self._json_response({"error": "Not found"}, 404)

    # -- handlers --

    def _handle_status(self):
        uptime = time.time() - START_TIME
        h, rem = divmod(int(uptime), 3600)
        m, s = divmod(rem, 60)
        with scans_lock:
            total = len(scans)
            completed = sum(1 for s in scans.values() if s["status"] == "completed")
            running = sum(1 for s in scans.values() if s["status"] == "running")
            recent = []
            with request_log_lock:
                recent = list(request_log[-10:])
        self._json_response({
            "status": "ok",
            "uptime_seconds": round(uptime, 1),
            "uptime_human": f"{h}h {m}m {s}s",
            "total_scans": total,
            "completed_scans": completed,
            "active_scans": running,
            "max_concurrent": MAX_CONCURRENT_SCANS,
            "recent_requests": recent,
        })

    def _handle_scans_list(self):
        with scans_lock:
            summaries = []
            for s in scans.values():
                summaries.append({
                    "id": s["id"],
                    "path": s["path"],
                    "scan_types": s["scan_types"],
                    "status": s["status"],
                    "progress": s.get("progress", ""),
                    "created_at": s["created_at"],
                    "completed_at": s.get("completed_at"),
                })
        summaries.sort(key=lambda x: x["created_at"], reverse=True)
        self._json_response({"scans": summaries})

    def _handle_scan_detail(self, scan_id: str):
        with scans_lock:
            scan = scans.get(scan_id)
        if not scan:
            self._json_response({"error": "Scan not found"}, 404)
            return
        self._json_response(scan)

    def _handle_scan_create(self):
        global active_scan_count
        try:
            body = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_response({"error": "Invalid JSON body"}, 400)
            return

        path = body.get("path", "").strip()
        scan_types = body.get("scan_types", [])

        if not path:
            self._json_response({"error": "Missing 'path' field"}, 400)
            return
        if not os.path.isdir(path):
            self._json_response({"error": f"Directory not found: {path}"}, 400)
            return
        if not scan_types:
            self._json_response({"error": "Missing 'scan_types' field"}, 400)
            return
        invalid = set(scan_types) - VALID_SCAN_TYPES
        if invalid:
            self._json_response({"error": f"Invalid scan types: {invalid}"}, 400)
            return

        with active_scan_lock:
            if active_scan_count >= MAX_CONCURRENT_SCANS:
                self._json_response({"error": "Too many concurrent scans. Try again later."}, 429)
                return
            active_scan_count += 1

        scan_id = str(uuid.uuid4())
        scan = {
            "id": scan_id,
            "path": path,
            "scan_types": scan_types,
            "status": "pending",
            "progress": "Queued",
            "current_type": None,
            "created_at": _now_iso(),
            "started_at": None,
            "completed_at": None,
            "results": {},
            "error": None,
        }
        with scans_lock:
            scans[scan_id] = scan

        t = threading.Thread(target=_run_scan, args=(scan_id, path, scan_types), daemon=True)
        t.start()

        self._json_response({"scan_id": scan_id, "status": "pending"}, 202)

    def _handle_delete_files(self, scan_id: str):
        with scans_lock:
            scan = scans.get(scan_id)
        if not scan:
            self._json_response({"error": "Scan not found"}, 404)
            return

        try:
            body = self._read_body()
        except (json.JSONDecodeError, ValueError):
            self._json_response({"error": "Invalid JSON body"}, 400)
            return

        file_paths = body.get("file_paths", [])
        if not file_paths:
            self._json_response({"error": "No file_paths provided"}, 400)
            return

        deleted = []
        errors = []
        for fp in file_paths:
            try:
                if os.path.isfile(fp):
                    os.remove(fp)
                    deleted.append(fp)
                else:
                    errors.append({"path": fp, "error": "File not found"})
            except OSError as e:
                errors.append({"path": fp, "error": str(e)})

        self._json_response({
            "deleted": deleted,
            "errors": errors,
            "total_deleted": len(deleted),
            "total_errors": len(errors),
        })

    def _handle_report(self, scan_id: str):
        with scans_lock:
            scan = scans.get(scan_id)
        if not scan:
            self._json_response({"error": "Scan not found"}, 404)
            return
        self._text_response(_format_report(scan))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Czkawka-as-a-Service REST API")
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8080, help="Bind port (default: 8080)")
    args = parser.parse_args()

    server = HTTPServer((args.host, args.port), CzkawkaHandler)
    print(f"Czkawka-as-a-Service running on http://{args.host}:{args.port}")
    print(f"  Web UI : http://localhost:{args.port}/")
    print(f"  API    : http://localhost:{args.port}/api/")
    print(f"  Health : http://localhost:{args.port}/api/health")
    print()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()

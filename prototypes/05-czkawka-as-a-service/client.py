#!/usr/bin/env python3
"""
CLI client for the Czkawka-as-a-Service REST API.

Usage:
    python client.py status
    python client.py scan /path/to/dir --types duplicates,empty
    python client.py results <scan-id>
    python client.py report <scan-id>
    python client.py list
    python client.py delete <scan-id> --files file1,file2
    python client.py health

Requires only Python stdlib.
"""

import argparse
import json
import sys
import urllib.request
import urllib.error

# ---------------------------------------------------------------------------
# ANSI colors
# ---------------------------------------------------------------------------

class C:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    DIM     = "\033[2m"
    RED     = "\033[31m"
    GREEN   = "\033[32m"
    YELLOW  = "\033[33m"
    BLUE    = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN    = "\033[36m"
    WHITE   = "\033[37m"

    @staticmethod
    def disable():
        for attr in ("RESET", "BOLD", "DIM", "RED", "GREEN", "YELLOW",
                      "BLUE", "MAGENTA", "CYAN", "WHITE"):
            setattr(C, attr, "")


def _no_color():
    """Check if color should be disabled."""
    import os
    return os.environ.get("NO_COLOR") is not None or not sys.stdout.isatty()


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _request(method: str, url: str, data: dict | None = None) -> dict:
    body = None
    if data is not None:
        body = json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            raw = resp.read().decode()
            if resp.headers.get("Content-Type", "").startswith("text/plain"):
                return {"_text": raw}
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"error": f"HTTP {e.code}: {raw[:200]}"}
    except urllib.error.URLError as e:
        return {"error": f"Connection failed: {e.reason}"}


def _get(url):
    return _request("GET", url)

def _post(url, data):
    return _request("POST", url, data)

def _delete(url, data):
    return _request("DELETE", url, data)


# ---------------------------------------------------------------------------
# Pretty printing
# ---------------------------------------------------------------------------

def _human_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def _header(text):
    print(f"\n{C.CYAN}{C.BOLD}{text}{C.RESET}")
    print(f"{C.DIM}{'=' * len(text)}{C.RESET}")


def _kv(key, value, color=C.WHITE):
    print(f"  {C.DIM}{key:18s}{C.RESET} {color}{value}{C.RESET}")


def _error(msg):
    print(f"{C.RED}{C.BOLD}Error:{C.RESET} {C.RED}{msg}{C.RESET}")


def _success(msg):
    print(f"{C.GREEN}{C.BOLD}OK:{C.RESET} {C.GREEN}{msg}{C.RESET}")


def _badge(status):
    colors = {
        "running": C.YELLOW,
        "completed": C.GREEN,
        "pending": C.BLUE,
        "error": C.RED,
    }
    c = colors.get(status, C.WHITE)
    return f"{c}{C.BOLD}[{status}]{C.RESET}"


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_health(base_url):
    d = _get(f"{base_url}/api/health")
    if "error" in d:
        _error(d["error"])
        return 1
    _header("Health")
    _kv("Status", d.get("status", "?"), C.GREEN)
    _kv("Timestamp", d.get("timestamp", "?"))
    return 0


def cmd_status(base_url):
    d = _get(f"{base_url}/api/status")
    if "error" in d:
        _error(d["error"])
        return 1
    _header("Server Status")
    _kv("Status", d.get("status", "?"), C.GREEN)
    _kv("Uptime", d.get("uptime_human", "?"))
    _kv("Total scans", str(d.get("total_scans", "?")))
    _kv("Completed", str(d.get("completed_scans", "?")))
    _kv("Active", str(d.get("active_scans", "?")))
    _kv("Max concurrent", str(d.get("max_concurrent", "?")))
    return 0


def cmd_scan(base_url, path, types):
    d = _post(f"{base_url}/api/scan", {"path": path, "scan_types": types})
    if "error" in d:
        _error(d["error"])
        return 1
    _success(f"Scan started")
    _kv("Scan ID", d.get("scan_id", "?"), C.CYAN)
    _kv("Status", d.get("status", "?"))
    print(f"\n  {C.DIM}Track with:{C.RESET}  python client.py results {d.get('scan_id', '<id>')}")
    return 0


def cmd_list(base_url):
    d = _get(f"{base_url}/api/scans")
    if "error" in d:
        _error(d["error"])
        return 1
    scans_list = d.get("scans", [])
    _header(f"Scans ({len(scans_list)} total)")
    if not scans_list:
        print(f"  {C.DIM}No scans found.{C.RESET}")
        return 0
    for s in scans_list:
        sid = s["id"][:8]
        badge = _badge(s["status"])
        types_str = ", ".join(s.get("scan_types", []))
        print(f"  {C.BOLD}{sid}...{C.RESET}  {badge}  {C.WHITE}{s['path']}{C.RESET}  {C.DIM}({types_str}){C.RESET}")
    return 0


def cmd_results(base_url, scan_id):
    d = _get(f"{base_url}/api/scan/{scan_id}")
    if "error" in d:
        _error(d["error"])
        return 1

    _header(f"Scan {d['id'][:12]}...")
    _kv("Full ID", d["id"])
    _kv("Path", d["path"])
    _kv("Types", ", ".join(d.get("scan_types", [])))
    _kv("Status", d.get("status", "?"))
    _kv("Progress", d.get("progress", "-"))
    _kv("Created", d.get("created_at", "?"))
    if d.get("started_at"):
        _kv("Started", d["started_at"])
    if d.get("completed_at"):
        _kv("Completed", d["completed_at"])
    if d.get("error"):
        _kv("Error", d["error"], C.RED)

    results = d.get("results", {})

    if "duplicates" in results:
        dup = results["duplicates"]
        _header("Duplicates")
        _kv("Files scanned", str(dup["total_files_scanned"]))
        _kv("Groups", str(dup["duplicate_groups"]))
        _kv("Total dupes", str(dup["total_duplicates"]))
        _kv("Wasted space", _human_size(dup["wasted_space"]))
        for i, g in enumerate(dup.get("groups", [])[:15], 1):
            print(f"\n  {C.YELLOW}Group {i}{C.RESET} ({_human_size(g['size'])}, hash: {g['hash'][:12]}...)")
            for fp in g["files"]:
                print(f"    {C.DIM}-{C.RESET} {fp}")

    if "empty" in results:
        emp = results["empty"]
        _header("Empty Files/Dirs")
        _kv("Empty files", str(emp["total_empty_files"]))
        _kv("Empty dirs", str(emp["total_empty_dirs"]))
        for fp in emp.get("empty_files", [])[:20]:
            print(f"    {C.DIM}[file]{C.RESET} {fp}")
        for dp in emp.get("empty_dirs", [])[:20]:
            print(f"    {C.DIM}[dir] {C.RESET} {dp}")

    if "big" in results:
        big = results["big"]
        _header(f"Big Files (>{_human_size(big['threshold_bytes'])})")
        _kv("Count", str(big["total"]))
        _kv("Total size", _human_size(big["total_size"]))
        for f in big.get("big_files", [])[:20]:
            print(f"    {C.MAGENTA}{_human_size(f['size']):>12s}{C.RESET}  {f['path']}")

    if "temp" in results:
        tmp = results["temp"]
        _header("Temporary Files")
        _kv("Count", str(tmp["total"]))
        _kv("Total size", _human_size(tmp["total_size"]))
        for f in tmp.get("temp_files", [])[:20]:
            print(f"    {C.YELLOW}{f['ext']:>8s}{C.RESET}  {_human_size(f['size']):>10s}  {f['path']}")

    if "bad_ext" in results:
        bx = results["bad_ext"]
        _header("Bad Extensions")
        _kv("Count", str(bx["total"]))
        for f in bx.get("bad_extension_files", [])[:20]:
            print(f"    {f['path']}  {C.RED}{f['expected_type']}{C.RESET} -> {C.GREEN}{f['detected_type']}{C.RESET}")

    return 0


def cmd_report(base_url, scan_id):
    d = _get(f"{base_url}/api/report/{scan_id}")
    if "error" in d:
        _error(d["error"])
        return 1
    if "_text" in d:
        print(d["_text"])
    else:
        print(json.dumps(d, indent=2))
    return 0


def cmd_delete(base_url, scan_id, files):
    d = _delete(f"{base_url}/api/scan/{scan_id}/files", {"file_paths": files})
    if "error" in d:
        _error(d["error"])
        return 1
    _header("Delete Results")
    _kv("Deleted", str(d.get("total_deleted", 0)), C.GREEN)
    _kv("Errors", str(d.get("total_errors", 0)), C.RED if d.get("total_errors") else C.GREEN)
    for fp in d.get("deleted", []):
        print(f"    {C.GREEN}[deleted]{C.RESET} {fp}")
    for e in d.get("errors", []):
        print(f"    {C.RED}[error]  {C.RESET} {e['path']}: {e['error']}")
    return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if _no_color():
        C.disable()

    parser = argparse.ArgumentParser(
        description="CLI client for Czkawka-as-a-Service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python client.py status
  python client.py scan /home/user/Documents --types duplicates,empty
  python client.py list
  python client.py results <scan-id>
  python client.py report <scan-id>
  python client.py delete <scan-id> --files /tmp/a.txt,/tmp/b.txt
  python client.py health
""",
    )
    parser.add_argument("--url", default="http://localhost:8080",
                        help="Server base URL (default: http://localhost:8080)")

    sub = parser.add_subparsers(dest="command")

    sub.add_parser("health", help="Health check")
    sub.add_parser("status", help="Server status and uptime")
    sub.add_parser("list", help="List all scans")

    p_scan = sub.add_parser("scan", help="Start a new scan")
    p_scan.add_argument("path", help="Directory to scan")
    p_scan.add_argument("--types", default="duplicates,empty",
                        help="Comma-separated scan types (default: duplicates,empty)")

    p_results = sub.add_parser("results", help="Get scan results")
    p_results.add_argument("scan_id", help="Scan UUID")

    p_report = sub.add_parser("report", help="Get plain-text report")
    p_report.add_argument("scan_id", help="Scan UUID")

    p_del = sub.add_parser("delete", help="Delete files from scan results")
    p_del.add_argument("scan_id", help="Scan UUID")
    p_del.add_argument("--files", required=True,
                       help="Comma-separated list of file paths to delete")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 1

    base = args.url.rstrip("/")

    if args.command == "health":
        return cmd_health(base)
    elif args.command == "status":
        return cmd_status(base)
    elif args.command == "list":
        return cmd_list(base)
    elif args.command == "scan":
        types = [t.strip() for t in args.types.split(",") if t.strip()]
        return cmd_scan(base, args.path, types)
    elif args.command == "results":
        return cmd_results(base, args.scan_id)
    elif args.command == "report":
        return cmd_report(base, args.scan_id)
    elif args.command == "delete":
        files = [f.strip() for f in args.files.split(",") if f.strip()]
        return cmd_delete(base, args.scan_id, files)

    return 0


if __name__ == "__main__":
    sys.exit(main())

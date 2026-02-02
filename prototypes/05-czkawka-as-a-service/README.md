# Czkawka-as-a-Service

A REST API microservice that reimagines [Czkawka](https://github.com/qarmin/czkawka)'s file analysis capabilities as a network service. Built with Python stdlib only -- no dependencies required.

## Quick Start

```bash
# Start the server
python server.py

# Or with custom host/port
python server.py --host 127.0.0.1 --port 9090
```

Open `http://localhost:8080/` in a browser for the built-in web UI.

## API Reference

### Health Check

```bash
curl http://localhost:8080/api/health
```

Response:
```json
{
  "status": "ok",
  "timestamp": "2026-01-15T10:30:00+00:00"
}
```

### Server Status

```bash
curl http://localhost:8080/api/status
```

Response:
```json
{
  "status": "ok",
  "uptime_seconds": 3661.2,
  "uptime_human": "1h 1m 1s",
  "total_scans": 5,
  "completed_scans": 4,
  "active_scans": 1,
  "max_concurrent": 5,
  "recent_requests": [...]
}
```

### Start a Scan

```bash
curl -X POST http://localhost:8080/api/scan \
  -H "Content-Type: application/json" \
  -d '{"path": "/home/user/Documents", "scan_types": ["duplicates", "empty"]}'
```

Available scan types: `duplicates`, `empty`, `big`, `temp`, `bad_ext`

Response (HTTP 202):
```json
{
  "scan_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "status": "pending"
}
```

### List All Scans

```bash
curl http://localhost:8080/api/scans
```

Response:
```json
{
  "scans": [
    {
      "id": "a1b2c3d4-...",
      "path": "/home/user/Documents",
      "scan_types": ["duplicates", "empty"],
      "status": "completed",
      "progress": "Done",
      "created_at": "2026-01-15T10:30:00+00:00",
      "completed_at": "2026-01-15T10:30:12+00:00"
    }
  ]
}
```

### Get Scan Results

```bash
curl http://localhost:8080/api/scan/<scan-id>
```

Response includes full results for each scan type:

```json
{
  "id": "a1b2c3d4-...",
  "path": "/home/user/Documents",
  "scan_types": ["duplicates", "empty"],
  "status": "completed",
  "results": {
    "duplicates": {
      "total_files_scanned": 1523,
      "duplicate_groups": 12,
      "total_duplicates": 25,
      "wasted_space": 52428800,
      "groups": [
        {
          "hash": "abc123...",
          "size": 4096,
          "files": ["/path/to/file1", "/path/to/file2"]
        }
      ]
    },
    "empty": {
      "empty_files": ["/path/to/empty.txt"],
      "empty_dirs": ["/path/to/empty_dir"],
      "total_empty_files": 1,
      "total_empty_dirs": 1
    }
  }
}
```

### Get Formatted Report

```bash
curl http://localhost:8080/api/report/<scan-id>
```

Returns a plain-text formatted report.

### Delete Files

```bash
curl -X DELETE http://localhost:8080/api/scan/<scan-id>/files \
  -H "Content-Type: application/json" \
  -d '{"file_paths": ["/path/to/duplicate1.txt", "/path/to/duplicate2.txt"]}'
```

Response:
```json
{
  "deleted": ["/path/to/duplicate1.txt"],
  "errors": [{"path": "/path/to/duplicate2.txt", "error": "File not found"}],
  "total_deleted": 1,
  "total_errors": 1
}
```

## CLI Client

The included `client.py` provides a terminal-friendly interface with colored output.

```bash
# Check server health
python client.py health

# Server status
python client.py status

# Start a scan
python client.py scan /home/user/Documents --types duplicates,empty,big

# List all scans
python client.py list

# View scan results (with colors)
python client.py results a1b2c3d4-e5f6-7890-abcd-ef1234567890

# Plain-text report
python client.py report a1b2c3d4-e5f6-7890-abcd-ef1234567890

# Delete files from results
python client.py delete a1b2c3d4-... --files /tmp/dup1.txt,/tmp/dup2.txt

# Use a different server
python client.py --url http://192.168.1.10:9090 status
```

## Scan Types

| Type | Description |
|------|-------------|
| `duplicates` | Finds duplicate files by SHA-256 hash (size pre-filter for speed) |
| `empty` | Finds empty files (0 bytes) and empty directories |
| `big` | Finds files larger than 10 MB |
| `temp` | Finds temporary/cache files (.tmp, .bak, .swp, .cache, .log, etc.) |
| `bad_ext` | Finds files whose extension doesn't match content (magic byte detection) |

## Features

- Background scanning with thread pool (max 5 concurrent scans)
- In-memory result storage with UUID-based scan IDs
- CORS headers for cross-origin browser access
- Request logging with timestamps
- Built-in single-page web UI at `/`
- Plain-text report generation
- File deletion from scan results
- Zero external dependencies

## Architecture

```
client.py  ----HTTP---->  server.py
browser    ----HTTP---->    |
                            +-- CzkawkaHandler (http.server)
                            +-- Background scan threads
                            +-- In-memory scan store
                            +-- File system walkers & hashers
```

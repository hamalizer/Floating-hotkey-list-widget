# Prototype 02 — Real-time File Watcher

An always-on filesystem guardian daemon that reimagines Czkawka's detection capabilities as a live monitoring service. Built entirely on the Python standard library (no external dependencies).

## Detected Issues

| Category | Severity | Description |
|---|---|---|
| Duplicates | CRITICAL | Files sharing identical SHA-256 hashes |
| Empty files/dirs | INFO | Zero-byte files or childless directories |
| Extension mismatch | WARNING | Magic bytes disagree with file extension |
| Temp/cache files | WARNING | Known throwaway patterns (.tmp, .swp, Thumbs.db, etc.) |
| Problematic names | WARNING | Special characters or excessively long filenames |
| Large files | CRITICAL | Files exceeding a configurable size threshold |

## Usage

```
python watcher.py /path/to/watch [/more/paths ...] \
    [--interval SECONDS] \
    [--quiet] \
    [--log file.log] \
    [--size-limit BYTES]
```

Press **Ctrl+C** to stop the daemon and print a summary report.

## How It Works

- One polling thread per watched directory, sharing a thread-safe in-memory hash index.
- Each poll cycle walks the tree, hashes new/changed files, and runs all detectors.
- Alerts are colour-coded in the terminal and optionally written to a log file.
- `--quiet` enables log-only mode (no terminal output) for quiet-hours operation.

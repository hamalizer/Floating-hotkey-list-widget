# Floating TUI Widget

A curses-based terminal overlay that reimagines Czkawka as a floating panel for
filesystem analysis.

## Running

```bash
python3 widget.py [optional-path]
```

No external dependencies required -- uses only the Python standard library
(`curses`, `hashlib`, `os`, `threading`).

## Panels

| Tab        | Description                                       |
|------------|---------------------------------------------------|
| Dashboard  | Overview with ASCII storage bar charts, top issues |
| Duplicates | Duplicate file groups detected via MD5 hashing     |
| Big Files  | Top 20 largest files with size bar visualization   |
| Empty      | Empty files and empty directories                  |
| Recent     | Files modified in the last 7 days                  |
| Actions    | Quick-action menu (clean temp, remove empties)     |

## Keyboard Shortcuts

| Key             | Action                      |
|-----------------|-----------------------------|
| Tab / Shift+Tab | Switch between panels       |
| Up / Down       | Navigate / scroll           |
| Enter           | Select / execute action     |
| s               | Rescan directory            |
| d               | Delete selected item        |
| p               | Toggle file preview overlay |
| ?               | Toggle help overlay         |
| q               | Quit                        |

## Features

- Real filesystem scanning in a background thread with animated spinner
- Duplicate detection using MD5 hashing
- Human-readable file sizes (KB, MB, GB)
- Graceful terminal resize handling
- Color-coded output (cyan borders, green stats, red warnings, yellow highlights)
- Mini file-preview panel for inspecting selected files

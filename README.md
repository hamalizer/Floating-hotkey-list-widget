# Czkawka Reimagined: Seven Prototypes

> Taking [Czkawka](https://github.com/qarmin/czkawka) -- the excellent Rust-based file cleanup utility -- and exploding it into seven wildly different directions.

Czkawka ("hiccup" in Polish) finds duplicates, empty folders, similar images, broken files, and more. It has a clean `czkawka_core` library with 14 scanning tools, a CLI, a legacy GTK4 GUI, and a modern Slint GUI called Krokiet.

**We took that foundation and asked: what if we went further? What if we went sideways? What if we went completely off the rails?**

---

## The Seven Prototypes

| # | Prototype | What It Is | Tech |
|---|-----------|------------|------|
| 01 | [**Storage Visualizer Dashboard**](prototypes/01-web-storage-visualizer/) | Interactive web dashboard with treemap visualization, real-time scanning simulation, and drill-down analysis | HTML/JS/CSS |
| 02 | [**Real-time File Watcher**](prototypes/02-realtime-watcher/) | Daemon that watches your filesystem and catches duplicates, empty files, and suspicious patterns the instant they appear | Python |
| 03 | [**Floating TUI Widget**](prototypes/03-floating-tui-widget/) | A terminal overlay widget activated by hotkey -- scan results float over your terminal session | Python/curses |
| 04 | [**AI Dedup Engine**](prototypes/04-ai-dedup-engine/) | Content-aware deduplication using perceptual hashing, text similarity, and a plugin system for custom analyzers | Python |
| 05 | [**Czkawka-as-a-Service**](prototypes/05-czkawka-as-a-service/) | REST API that turns file scanning into a microservice -- scan remote directories, get JSON results, trigger cleanup via HTTP | Python |
| 06 | [**Filesystem Archaeology**](prototypes/06-filesystem-archaeology/) | Time-travel through your filesystem: analyze file age distributions, find digital fossils, reconstruct directory evolution | Python |
| 07 | [**Gamified Cleanup**](prototypes/07-gamified-cleanup/) | Turn disk cleanup into an RPG -- earn XP, unlock achievements, level up your "Digital Hygiene" score, compete on leaderboards | HTML/JS/CSS |

---

## Philosophy

Each prototype explores a different axis of innovation:

- **01** reimagines the *interface* -- from desktop app to rich web dashboard
- **02** reimagines the *timing* -- from on-demand scans to always-on surveillance
- **03** reimagines the *form factor* -- from full window to floating overlay
- **04** reimagines the *intelligence* -- from hash matching to semantic understanding
- **05** reimagines the *deployment* -- from local tool to network service
- **06** reimagines the *purpose* -- from cleanup tool to digital archaeology instrument
- **07** reimagines the *motivation* -- from chore to game

## Running the Prototypes

Each prototype is self-contained in its directory with its own README. Most require only Python 3.8+ or a modern web browser.

```bash
# Web prototypes (01, 07) -- just open the HTML file
open prototypes/01-web-storage-visualizer/index.html
open prototypes/07-gamified-cleanup/index.html

# Python prototypes (02-06)
python3 prototypes/02-realtime-watcher/watcher.py /path/to/watch
python3 prototypes/03-floating-tui-widget/widget.py
python3 prototypes/04-ai-dedup-engine/engine.py /path/to/scan
python3 prototypes/05-czkawka-as-a-service/server.py
python3 prototypes/06-filesystem-archaeology/archaeologist.py /path/to/analyze
```

## License

GPL-3.0 -- see [LICENSE](LICENSE)

# Smart Dedup Engine

An AI-powered, content-aware file deduplication engine with a plugin architecture. Reimagines traditional tools like Czkawka by applying multiple intelligent analysis strategies rather than relying on exact hashes alone.

## Architecture

```
engine.py            Main module: analyzers, scan engine, plugin manager, reports, CLI
plugins/             Drop-in analyzer plugins (auto-discovered)
  example_plugin.py  CSV structure analyzer (headers + row counts)
```

### Core Components

| Component | Purpose |
|---|---|
| `Analyzer` (ABC) | Base class -- every analyzer implements `analyze(filepath) -> fingerprint` and optionally `similarity(fp_a, fp_b) -> float` |
| `ScanEngine` | Walks directories, fans out analysis to a thread pool, groups results by similarity using union-find with configurable thresholds |
| `PluginManager` | Discovers `.py` files in `plugins/`, loads them, validates they subclass `Analyzer` |
| `ReportGenerator` | Renders a coloured terminal report and JSON export with confidence scores |

### Built-in Analyzers

| Analyzer | Strategy |
|---|---|
| `HashAnalyzer` | SHA-256 exact match |
| `FuzzyHashAnalyzer` | Content-defined chunking with rolling hash; Jaccard similarity of chunk digests |
| `TextSimilarityAnalyzer` | 3-shingle tokenisation with Jaccard index |
| `ImagePerceptualAnalyzer` | Average perceptual hash (grayscale, resize to 8x8, threshold) with Hamming distance |
| `MetadataAnalyzer` | File size, extension, and filename edit-distance |
| `StructureAnalyzer` | Strip comments/whitespace from source code, then hash the skeleton |

## Usage

```bash
# Scan a directory with all analyzers (default threshold 0.5)
python engine.py /path/to/files

# Multiple directories, higher threshold, JSON export
python engine.py dir1 dir2 -t 0.7 -j report.json

# Only specific analyzers
python engine.py . -a hash fuzzy text

# Custom plugin directory
python engine.py . --plugins /path/to/my/plugins

# More parallelism, no colour
python engine.py . -w 16 --no-color
```

## Writing a Plugin

Create a `.py` file in `plugins/` that subclasses `Analyzer`:

```python
from engine import Analyzer

class MyAnalyzer(Analyzer):
    name = "my_analyzer"
    extensions = {".xyz"}

    def analyze(self, filepath):
        # Return a fingerprint (any hashable/comparable value)
        ...

    def similarity(self, fp_a, fp_b):
        # Return float in [0.0, 1.0]
        ...
```

The engine discovers and loads it automatically on the next scan.

## Requirements

Python 3.8+ -- stdlib only, no external dependencies.

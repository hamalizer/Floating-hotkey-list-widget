# Filesystem Archaeology -- Field Manual

**Classification:** Digital Excavation Instrument, Class IV
**Codename:** *archaeologist.py*
**Lead Archaeologist:** Digital Czkawka
**Field Manual Revision:** 1.0

---

## Preface

> "Beneath every filesystem lies a civilization. Layers of intention, abandoned
> ambitions, fossilized habits, and the slow entropy of digital time. The
> archaeologist does not merely find junk -- they reconstruct the story of how
> a digital life was lived."

This tool reimagines the art of filesystem cleanup as **digital archaeology**.
Where conventional tools see duplicates and waste, the Filesystem Archaeologist
sees epochs, civilizations, migration patterns, and evolutionary lineages.

Every file is an artifact. Every directory is a settlement. Every timestamp is
a date carved into stone.

---

## Excavation Layers

The Archaeologist performs seven distinct layers of analysis, each revealing a
different dimension of your filesystem's history.

### Layer I: Stratigraphy

Files are classified into geological-style epochs based on their modification
time:

| Epoch          | Age Range    | Character                                    |
|----------------|-------------|----------------------------------------------|
| **Ancient**        | > 5 years    | Predates living memory. Digital cuneiform.   |
| **Classical**      | 2-5 years    | A settled era of structured creation.        |
| **Medieval**       | 1-2 years    | Dark ages -- scattered and fragmented.       |
| **Renaissance**    | 6mo - 1yr    | A rebirth of activity and ambition.          |
| **Modern**         | 1-6 months   | Industrial-scale file production.            |
| **Contemporary**   | < 1 month    | The living layer. Still evolving.            |

A distribution chart shows the relative density of each epoch, revealing whether
your filesystem is a thriving metropolis or an abandoned ruin.

### Layer II: Fossil Record

Identifies **digital fossils** -- files that time forgot:

- **Petrified Files:** Unchanged for 5+ years, unaccessed for 1+ year. Genuine
  digital stone.
- **Amber Specimens:** Small files preserved for 2-5 years. Frozen moments.
- **Trace Fossils:** Empty files, orphaned configs (.ini, .cfg, .bak, .tmp).
  Evidence of activity that no longer exists.

### Layer III: Evolution Tracker

Detects **version lineages** among files that share a common ancestor:

```
report
  |-- report.txt          [2021-03-14, 12.4KB]
  |-- report_v2.txt       [2021-05-22, 15.1KB]
  |-- report_FINAL.txt    [2021-06-01, 18.7KB]
  +-- report_FINAL_v2.txt [2021-06-03, 19.2KB]
```

Recognizes patterns including: `_v2`, `_backup`, `_copy`, `_old`, `_new`,
`_draft`, `_rev3`, `_FINAL`, `(1)`, `(2)`, and many more.

### Layer IV: Civilization Detector

Identifies **project clusters** -- distinct "civilizations" that once thrived
(or still thrive) within your filesystem. Each civilization is characterized by:

- Its primary technology (Python, JavaScript, Rust, etc.)
- Its population (file count) and territory (total size)
- Whether it is **ACTIVE** (modified within 90 days) or in **RUINS**

Detection is based on file extension co-occurrence and the presence of
technology-specific marker files (package.json, Cargo.toml, setup.py, etc.).

### Layer V: Entropy Analysis

Measures the **disorder** of each directory using Shannon entropy and other
signals:

- **Extension entropy:** How many different file types coexist?
- **Naming consistency:** Are files named uniformly or chaotically?
- **Depth variance:** Are files at consistent nesting levels?

Directories are rated on a 0-10 disorder scale: ORDERED, DISORDERED, or CHAOTIC.

### Layer VI: Migration Patterns

Analyzes **where files likely came from** based on path components and naming
conventions. Detects files that appear to be:

- Surface deposits (Desktop)
- Imported artifacts (Downloads)
- Evacuees (backup directories)
- Refugees (misc, stuff, temp)
- Unnamed territories (New folder, Untitled)

### Layer VII: Carbon Dating

Estimates the **true age** of files using multiple independent signals:

- Filesystem modification time (mtime)
- Filesystem creation time (ctime)
- Date patterns embedded in filenames (e.g., `2019_annual_report.pdf`)

When these signals disagree by more than a year, the file is flagged as a
**temporal anomaly** -- it may have been copied, renamed, or tampered with.

---

## Usage

### Basic Excavation

```bash
python archaeologist.py /home/user/Documents
```

### Deep Excavation

Include hidden files and directories (those beginning with `.`):

```bash
python archaeologist.py /home/user/projects --deep
```

### Export as JSON

Machine-readable output for further analysis or visualization:

```bash
python archaeologist.py /home/user --export json > excavation_report.json
```

---

## Reading the Report

The excavation report is structured as a formal archaeological dig report:

1. **Header** -- Site identification, date, lead archaeologist
2. **Stratigraphy** -- Age distribution with visual bar chart
3. **Temporal Survey** -- Sparkline timeline of file creation over months
4. **Fossil Record** -- Categorized ancient and abandoned files
5. **Evolution Tracker** -- Version lineages with timestamps
6. **Civilization Detector** -- Project cluster identification
7. **Entropy Analysis** -- Directory disorder measurements
8. **Migration Patterns** -- File origin analysis
9. **Carbon Dating** -- Temporal anomaly detection
10. **Artifacts of Interest** -- Unusual or noteworthy finds
11. **Site Recommendations** -- Preservation vs. archival guidance
12. **Field Notes** -- Summary statistics

---

## Artifact Classifications

During excavation, the following artifact types may be flagged:

| Classification | Criteria                        | Significance                       |
|---------------|---------------------------------|------------------------------------|
| MONOLITH      | File > 100 MB                    | Massive artifact, possible burden  |
| CATACOMB      | Nested > 10 levels deep          | Buried in labyrinthine structure   |
| RELIC         | Over a decade old                | Truly ancient digital artifact     |
| GRAFFITI      | Contains TODO, FIXME, HACK, etc. | Evidence of unfinished intentions  |
| HOLLOW        | Empty file, > 1 year old         | A vessel that never held content   |

---

## Requirements

- Python 3.6+
- Standard library only (no external dependencies)
- ANSI-compatible terminal for colored output

---

## Philosophy

Traditional filesystem tools answer the question: *"What can I delete?"*

The Filesystem Archaeologist answers a deeper question: *"What happened here?"*

By understanding the history, evolution, and sociology of your files, you make
better decisions about what to keep, what to archive, and what to let go.
Cleanup becomes curation. Deletion becomes informed triage.

> "Every filesystem tells a story."
> -- Digital Czkawka

---

*This field manual is part of the Filesystem Archaeology Project, Prototype 06.*

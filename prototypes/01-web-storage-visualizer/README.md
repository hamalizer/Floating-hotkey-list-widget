# Storage Visualizer Dashboard

A cyberpunk-themed web dashboard that reimagines [Czkawka](https://github.com/qarmin/czkawka) (a Rust-based file cleanup tool) as a rich, interactive browser experience.

## Features

- **Interactive Treemap**: Canvas-based nested rectangle visualization of disk storage, color-coded by file type, with click-to-drill-down navigation.
- **Scan Simulation**: Realistic animated scanning across six categories (Duplicates, Empty Files, Big Files, Similar Images, Bad Extensions, Temp Files) with a scrolling discovery log.
- **Results Panel**: Actionable list of discovered issues with delete, move, and ignore controls.
- **Statistics Cards**: Live counters for total wasted space, files scanned, issues found, and reclaimable space.
- **Threat-Level Gauge**: Animated arc gauge showing overall disk clutter severity.
- **Dark Cyberpunk Aesthetic**: Neon glows, animated gradients, scanlines, and smooth transitions.

## Usage

Open `index.html` in any modern browser. No build step or dependencies required.

## Tech

Pure HTML + CSS + JavaScript. The treemap is rendered on a `<canvas>` element with no external libraries.

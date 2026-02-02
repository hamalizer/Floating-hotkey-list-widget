# Czkawka Quest - Gamified Disk Cleanup RPG

> *"In a world drowning in duplicate files and forgotten temp data, one hero rises to reclaim the disk..."*

## The Quest

Czkawka Quest reimagines disk cleanup as a pixel-art RPG adventure. Every deleted file is a monster slain. Every gigabyte freed is a dragon felled. Your filesystem is the dungeon -- and it needs clearing.

## How to Play

1. Open `index.html` in any modern browser
2. Use the **Combat Scanner** to detect filesystem monsters (duplicates, temp wraiths, bloated behemoths, etc.)
3. **Slay** them individually or hit **Slay All** for a full assault
4. Chain rapid kills to build your **Combo Multiplier** (up to 10x!)
5. Complete daily quests, defeat bosses, and unlock 25 achievements

## Game Systems

- **Leveling**: Earn XP from 1 to 99 across 9 title ranks, from *Novice Janitor* to *Omniscient Optimizer*
- **Combo System**: Rapid deletions multiply your XP gains (1x -> 2x -> 3x -> 5x -> 10x)
- **Boss Battles**: Face down the 10GB Duplicate Cluster and the Nest of 50 Empty Folders
- **Achievements**: 25 unlockable badges across Common, Rare, Epic, and Legendary rarities
- **Daily Quests**: Rotating objectives to keep your cleanup habit strong
- **Leaderboard**: Compete against NPC players for the top rank

## Technical Notes

- Single-file HTML application, no dependencies
- Pixel-art character drawn on canvas with idle, celebrate, and scan animations
- Web Audio API for chiptune sound effects
- Canvas-based particle system for visual feedback
- Fully simulated -- uses mock filesystem data for the prototype

## Prototype

This is prototype 07 in the Floating Hotkey List Widget exploration series, demonstrating how gamification could make disk cleanup tools like Czkawka genuinely engaging.

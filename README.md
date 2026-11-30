# effective-code

An entirely CLI-based Linux tool that brings **interactive 3D DSA problem visualization** and **LeetCode workflow** directly into your terminal, **Vim**, and **Neovim**.

## Features

- **3D Terminal DSA Visualizer** (`effective-code viz`): TrueColor half-block 3D engine with Z-buffering, camera rotation (`←/→/↑/↓` or `wasd`), zoom (`+/-`), Perspective/Isometric toggle (`v`), and beginner-friendly step-by-step explanations for:
  - Arrays & HashMap lookup (`two-sum`)
  - Elevation & translucent water trapping (`trapping-rain-water`, `container-with-most-water`)
  - 3D Binary Trees (`invert-binary-tree`, level-order traversals)
  - 3D Voxel Grids (`number-of-islands`, BFS/DFS flood fill)
  - Linked Lists (`reverse-linked-list`)
  - Dynamic Programming (`coin-change`)
  - Binary Search, Sliding Window, Intervals, Strings, and automatic input parsing for any LeetCode problem
- **LeetCode CLI Workflow** (inspired by `leetcode-cli`):
  - `effective-code login` — Automatically extracts your active LeetCode cookies from local Linux browsers (**Chrome, Brave, Chromium, Firefox, Edge, Vivaldi**) without DevTools (or launches LeetCode login in your browser and auto-imports once you sign in); credentials stored locally with `0600` permissions
  - `effective-code list` — Search and filter problems by difficulty, topic tag, or completion status
  - `effective-code daily` — View, pick, or visualize today's Daily Coding Challenge
  - `effective-code show <id|slug>` — Read formatted description, examples, and constraints
  - `effective-code pick <id|slug>` — Scaffold a local solution file with starter snippet and metadata header
  - `effective-code test <file>` — Run against LeetCode sample/custom test cases
  - `effective-code submit <file>` — Submit directly to LeetCode, inspect runtime/memory percentiles, and visualize failing test cases in 3D
- **Vim & Neovim Integration**:
  - `effective-code install-editor` installs `:EcodeViz`, `:EcodeShow`, `:EcodePick`, `:EcodeTest`, `:EcodeSubmit`, `:EcodeLogin`, `:EcodeList`, `:EcodeDaily`, and `:EcodeStat`.

## Quick Start

```bash
pip install --no-build-isolation --no-deps -e .
effective-code viz trapping-rain-water
effective-code login
effective-code pick 1 --lang python3 --open
```

## 3D Visualizer Controls

| Key | Action |
| --- | --- |
| `←` `→` `↑` `↓` / `a` `d` `w` `s` | Orbit / Tilt 3D camera |
| `+` / `-` | Zoom in / out |
| `n` / `p` (or `l` / `h`) | Next / Previous algorithm step |
| `Space` | Play / Pause step animation |
| `v` | Toggle Perspective / Isometric projection |
| `t` | Cycle problem example test cases |
| `r` | Reset camera |
| `q` / `Esc` | Exit |

## Vim / Neovim Commands

```vim
:EcodeLogin          " Authenticate with LeetCode
:EcodeList array     " Browse problems
:EcodePick 42        " Create & open 0042-trapping-rain-water.py
:EcodeViz            " Open floating/split 3D visualizer for current file
:EcodeShow           " Show problem description & constraints
:EcodeTest           " Run LeetCode sample tests
:EcodeSubmit         " Submit current buffer to LeetCode
```

Default keymaps: `<leader>ev` (3D Viz), `<leader>es` (Show), `<leader>et` (Test), `<leader>ep` (Submit), `<leader>ed` (Daily).

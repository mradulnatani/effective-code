# effective-code

An entirely CLI-based Linux tool that helps students **understand DSA problems visually in 3D**, **trace their own code step-by-step**, and **solve & submit directly to LeetCode** from **Vim**, **Neovim**, or the terminal.

---

## Key Features

### 1. Problem Understanding & 3D Visualization (`viz` / `explain`)
Runs in its own full-screen terminal UI (separate from your code editor so they never clash) with a **2-column layout**:
- **Left Panel (`Problem Guide`)**: Cleanly formatted problem statement, examples (`In`, `Out`, `Why`), constraints, and hints.
- **Right Panel (`3D Visual & Intuition`)**:
  - **Problem Storyboard (Steps 1–3)**: Visualizes the problem statement *without needing any code* — input anatomy, concrete example transformation (`Input -> Expected Output` with filled water valleys, highlighted matching indices, mirrored trees, linked lists, grids, or string/pattern alignment), and complexity scale (`O(n^2)` vs `O(n log n)` vs `O(n)`).
  - **Dual 3D Modes**:
    - **Crisp 3D Isometric Diagrams (Default)**: Shaded 3D blocks/pillars/trees/grids/linked-lists/HashMaps with pointer badges (`▼L`, `▼R`, `▼i`), multi-line word-wrapped explanation cards, and color legends.
    - **Free-Orbit 3D Canvas (`3` key)**: TrueColor half-block (`▀`) 3D engine with Z-buffering, camera rotation (`←/→/↑/↓` or `wasd`), zoom (`+/-`), and Perspective / Isometric projection toggle (`v`).
  - **Live User-Code Execution Tracer (`trace`)**: When passed a Python solution file (e.g., `effective-code viz 0001-two-sum.py`), executes your `Solution` line-by-line via `sys.settrace`, visualizes your live variables and data structures in 3D, auto-reloads whenever you save (`:w`), and pinpoints runtime exceptions or `Wrong Answer` mismatches.
  - **Works by Problem ID, Slug, URL, or File**: Accepts `42`, `#42`, `trapping-rain-water`, a LeetCode URL, or a solution file path (resolving all 3,000+ LeetCode problem IDs via `/api/problems/all/`, with an offline built-in catalog fallback).

### 2. `leetcode-cli`-Inspired LeetCode Workflow
- **Automatic Browser Login (`login`)**: Automatically scans local Linux browsers (**Chrome, Chromium, Brave, Firefox, LibreWolf, Edge, Vivaldi**) and decrypts active LeetCode session cookies (`LEETCODE_SESSION` & `csrftoken`, including Chromium `v10`/`v11`/DB-v24 and Secret Service/Keyring) without DevTools. Falls back to launching `https://leetcode.com/accounts/login/` or manual Cookie/cURL paste. Credentials are saved with `0600` permissions.
- **Full Problem Catalog (`list` / `browse`)**: Browse all LeetCode problems page-by-page (`--page`, `--limit`, `--all`) or interactively (`effective-code browse` / `list -i`) with difficulty, tag, status, and keyword filters.
- **Clean Coding Workflow (`solve` / `pick`)**: Scaffolds a tracked solution file (`python3`, `cpp`, `c`, `java`, `golang`, `rust`, `javascript`, `typescript`) containing starter code, problem description, examples, and constraints above `@effective-code-end` (automatically stripped before submission). `solve` opens your editor cleanly with a wrapped Markdown problem pane.
- **Test & Submit (`test` / `submit`)**: Runs against LeetCode sample/custom test cases (`interpret_solution`) and submits directly to LeetCode (`submit`), displaying verdict, runtime/memory percentiles, failing test diffs, and optional 3D visualization of failing cases.

### 3. Vim & Neovim Integration
`effective-code install-editor` installs plugins into `~/.config/nvim` and `~/.vim` and records the launcher path in `~/.config/effective-code/bin_path`:
- `:EcodePick <id|slug> [lang]` — Create solution file, open code buffer, and show clean Markdown problem split
- `:EcodeShow` (`<leader>es`) — Toggle/open clean word-wrapped Markdown problem statement split
- `:EcodeTest` (`<leader>et`) — Save buffer and run LeetCode sample tests
- `:EcodeSubmit` (`<leader>ep`) — Save buffer and submit directly to LeetCode
- `:EcodeViz` (`<leader>ev`) — Launch the 3D visualizer **outside** the editor in a separate terminal/tmux window
- `:EcodeTrace` (`<leader>er`) — Launch the live 3D user-code trace **outside** the editor in a separate terminal/tmux window
- `:EcodeList` (`<leader>el`) — Paginated problem browser inside Vim/Neovim (`n`/`p` pages, `Enter` pick, `v` launch 3D viz)
- `:EcodeDaily` (`<leader>ed`), `:EcodeLogin`, `:EcodeStat`

---

## Installation & Quick Start

```bash
git clone <repo-url> effective-code
cd effective-code

# Option A: Run directly with the included launcher
./effective-code --help

# Option B: Editable install (exposes `effective-code` and `ecode` commands)
pip install --user --break-system-packages --no-build-isolation --no-deps -e .
```

### Recommended Two-Terminal Workflow

1. **Authenticate once** (make sure you're logged into `leetcode.com` in Chrome, Brave, Firefox, etc.):
   ```bash
   ./effective-code login
   ./effective-code install-editor
   ```

2. **Terminal 1 — Understand & Visualize any problem in 3D (no code needed)**:
   ```bash
   ./effective-code explain 42      # Visualize problem statement, inputs & goal
   ./effective-code viz 42          # Problem story + algorithm walkthrough
   ```

3. **Terminal 2 — Code, Test & Submit in Neovim / Vim**:
   ```bash
   ./effective-code solve 42 --lang python3
   ```
   Or trace your live Python solution file in Terminal 1 while editing in Terminal 2 (auto-reloads on `:w`):
   ```bash
   ./effective-code viz 0042-trapping-rain-water.py
   ```

---

## CLI Reference

| Command | Description |
| --- | --- |
| `effective-code login` | Auto-import LeetCode session cookies from local Linux browsers (`--browser`, `--cookie`, `--no-verify`) |
| `effective-code logout` | Remove stored local credentials |
| `effective-code whoami` / `stat` | Show logged-in user and Easy/Medium/Hard solve stats |
| `effective-code list` | List LeetCode problems (`-d`, `-t`, `-s`, `-q`, `--page`, `-n`, `--all`, `--plain`, `-i`) |
| `effective-code browse` | Interactive page-by-page explorer across all LeetCode problems |
| `effective-code daily` | View, pick (`--pick`), or visualize (`--viz`) today's Daily Coding Challenge |
| `effective-code show <target>` | Print problem description, examples, and constraints (`--plain` for Markdown) |
| `effective-code explain <target>` | Visualize only the problem statement, inputs, and expected output in 3D by ID/slug |
| `effective-code viz <target>` | Launch full interactive 3D visualizer (`--view all\|problem\|algorithm\|trace`, `--input`, `--testcase`, `--snapshot`) |
| `effective-code pick <target>` | Create a tracked solution file (`--lang`, `--dir`, `--open`, `--force`) |
| `effective-code solve <target>` | Create/open a solution file in Vim/Neovim with the Markdown problem pane |
| `effective-code test <file>` | Run solution against LeetCode sample or custom (`--input`) test cases |
| `effective-code submit <file>` | Submit solution directly to LeetCode (`--viz-on-fail/--no-viz-on-fail`) |
| `effective-code config` | View or set default `--lang`, `--editor`, `--workspace`, and `--projection` |
| `effective-code install-editor` | Install Vim and/or Neovim plugins (`--nvim`, `--vim`) |

---

## 3D Visualizer Controls

| Key | Action |
| --- | --- |
| `n` / `p` (or `l` / `h`) | Next / Previous step |
| `m` | Cycle view (`all` / `trace` / `problem` / `algorithm`) |
| `3` | Toggle Crisp 3D Isometric Diagrams vs Free-Orbit 3D Canvas |
| `b` | Toggle Problem Guide panel |
| `←` `→` `↑` `↓` / `a` `d` `w` `s` | Orbit / Tilt 3D camera (in Orbit-3D mode) |
| `+` / `-` | Zoom in / out (in Orbit-3D mode) |
| `v` | Toggle Perspective / Isometric projection (in Orbit-3D mode) |
| `Space` | Play / Pause step animation |
| `t` | Cycle problem example test cases |
| `r` | Reset camera |
| `?` | Toggle help bar |
| `q` / `Esc` | Quit |

---

## Project Structure

```text
effective-code/
├── effective-code                          # Direct CLI launcher script
├── pyproject.toml                          # Package metadata & entry points
├── src/effective_code/
│   ├── cli.py                              # Click CLI commands & editor launcher
│   ├── config.py                           # XDG paths, 0600 credentials & user config
│   ├── browser_auth.py                     # Cross-browser Linux cookie extraction & decryption
│   ├── leetcode_api.py                     # LeetCode GraphQL/REST client & clean HTML parser
│   ├── catalog.py                          # Built-in offline fallback DSA problems
│   ├── workspace.py                        # Solution file scaffolding & metadata parser
│   ├── diagram3d.py                        # Crisp 3D isometric blocks, trees, grids & explanation cards
│   ├── renderer3d.py                       # TrueColor half-block Z-buffered 3D perspective renderer
│   ├── tracer.py                           # Sandboxed sys.settrace Python execution tracer
│   └── dsa_visualizer.py                   # Problem storyboards, algorithm scenes & interactive TUI
├── editors/
│   ├── nvim/lua/effective_code/init.lua    # Neovim Lua module
│   ├── nvim/plugin/effective_code.lua      # Neovim :Ecode* user commands
│   └── vim/plugin/effective_code.vim       # Vimscript plugin & keymaps
└── tests/
    └── test_effective_code.py              # Unit & CLI integration tests
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

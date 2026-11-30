"""Crisp 3D extruded isometric terminal diagrams for DSA structures & user-code traces."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import textwrap
from typing import Any, Optional


ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def visible_len(text: str) -> int:
    return len(strip_ansi(text))


def pad_ansi(text: str, width: int) -> str:
    vlen = visible_len(text)
    if vlen >= width:
        return clip_ansi(text, width)
    return text + " " * (width - vlen)


def clip_ansi(text: str, width: int) -> str:
    if width <= 0:
        return ""
    out: list[str] = []
    vis = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\x1b":
            m = ANSI_RE.match(text, i)
            if m:
                out.append(m.group(0))
                i = m.end()
                continue
        if vis >= width:
            break
        out.append(text[i])
        vis += 1
        i += 1
    out.append("\x1b[0m")
    return "".join(out)


def fg(rgb: tuple[int, int, int], text: str, bold: bool = False) -> str:
    b = "1;" if bold else ""
    return f"\x1b[{b}38;2;{rgb[0]};{rgb[1]};{rgb[2]}m{text}\x1b[0m"


def bg_fg(bg: tuple[int, int, int], fg_col: tuple[int, int, int], text: str, bold: bool = False) -> str:
    b = "1;" if bold else ""
    return f"\x1b[{b}38;2;{fg_col[0]};{fg_col[1]};{fg_col[2]};48;2;{bg[0]};{bg[1]};{bg[2]}m{text}\x1b[0m"


C = {
    "white": (240, 245, 255),
    "muted": (125, 138, 165),
    "dim": (78, 90, 115),
    "blue": (92, 164, 255),
    "blue_shadow": (44, 82, 148),
    "cyan": (64, 214, 245),
    "cyan_shadow": (28, 112, 145),
    "green": (82, 214, 138),
    "green_shadow": (36, 112, 72),
    "gold": (255, 212, 78),
    "gold_shadow": (145, 110, 32),
    "purple": (175, 135, 255),
    "purple_shadow": (88, 62, 148),
    "red": (248, 96, 112),
    "red_shadow": (138, 42, 56),
    "stone": (150, 162, 188),
    "stone_shadow": (74, 82, 102),
}


def _color_pair(role: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    mapping = {
        "active": (C["gold"], C["gold_shadow"]),
        "success": (C["green"], C["green_shadow"]),
        "danger": (C["red"], C["red_shadow"]),
        "secondary": (C["purple"], C["purple_shadow"]),
        "water": (C["cyan"], C["cyan_shadow"]),
        "muted": (C["dim"], (45, 52, 68)),
        "stone": (C["stone"], C["stone_shadow"]),
    }
    return mapping.get(role, (C["blue"], C["blue_shadow"]))


def render_3d_array_blocks(
    values: list[Any],
    *,
    pointers: Optional[dict[int, list[str]]] = None,
    roles: Optional[dict[int, str]] = None,
    title: str = "Array",
    max_width: int = 80,
) -> list[str]:
    """Render an array as crisp 3D extruded isometric blocks with values & pointers."""
    pointers = pointers or {}
    roles = roles or {}
    if not values:
        return [fg(C["muted"], f"  {title}: []")]

    items = values[:12]
    truncated = len(values) > 12
    longest = max((len(str(v)) for v in items), default=1)
    desired_w = max(5, min(18, longest + 2))
    per_row = max(1, (max_width - 4) // (desired_w + 3))
    cell_w = desired_w if per_row >= len(items) else max(5, min(14, (max_width - 4) // min(len(items), max(2, per_row)) - 3))
    per_row = max(1, (max_width - 4) // (cell_w + 3))

    out = [fg(C["cyan"], f"  {title}" + (" (showing first 12)" if truncated else ""), bold=True)]

    for start in range(0, len(items), per_row):
        chunk = items[start : start + per_row]
        ptr_row = "  "
        top_bevel = "  "
        mid_row = "  "
        bot_row = "  "
        shadow_row = "  "
        idx_row = "  "
        chunk_has_ptr = False

        for offset, val in enumerate(chunk):
            i = start + offset
            col, shd = _color_pair(roles.get(i, "default"))
            val_str = str(val)
            if len(val_str) > cell_w:
                val_str = val_str[: max(1, cell_w - 1)] + "…"

            ptrs = pointers.get(i, [])
            ptr_txt = ",".join(ptrs)[: cell_w + 1]
            if ptr_txt:
                chunk_has_ptr = True
                ptr_cell = fg(C["gold"], f"▼{ptr_txt}".center(cell_w + 2), bold=True)
            else:
                ptr_cell = " " * (cell_w + 2)

            top_line = "╭" + "─" * cell_w + "╮ "
            mid_line = "│" + val_str.center(cell_w) + "│"
            bot_line = "╰" + "─" * cell_w + "╯"
            shd_line = " " + "▀" * (cell_w + 1)
            idx_txt = f"[{i}]".center(cell_w + 2)

            ptr_row += ptr_cell + " "
            top_bevel += fg(col, top_line, bold=roles.get(i) in ("active", "success", "danger"))
            mid_row += fg(col, mid_line, bold=roles.get(i) in ("active", "success", "danger")) + fg(shd, "▌")
            bot_row += fg(col, bot_line, bold=roles.get(i) in ("active", "success", "danger")) + fg(shd, "▌")
            shadow_row += fg(shd, shd_line) + " "
            idx_row += fg(C["muted"], idx_txt) + " "

        if chunk_has_ptr:
            out.append(ptr_row)
        out.extend([top_bevel, mid_row, bot_row, shadow_row, idx_row])
    return out


def render_3d_elevation_bars(
    heights: list[int],
    *,
    trapped: Optional[list[int]] = None,
    pointers: Optional[dict[int, list[str]]] = None,
    roles: Optional[dict[int, str]] = None,
    title: str = "3D Elevation & Water Map",
) -> list[str]:
    """Render height bars + trapped water as 3D shaded vertical columns."""
    trapped = trapped or [0] * len(heights)
    pointers = pointers or {}
    roles = roles or {}
    items = heights[:14]
    max_total = max((items[i] + (trapped[i] if i < len(trapped) else 0) for i in range(len(items))), default=1)
    chart_h = min(7, max(3, max_total))

    out = [
        fg(C["cyan"], f"  {title}", bold=True)
        + "   "
        + fg(C["stone"], "██ Wall")
        + "  "
        + fg(C["cyan"], "≈≈ Water")
    ]
    for level in range(chart_h, 0, -1):
        row = f" {level:>2} │ "
        for i, hv in enumerate(items):
            wv = trapped[i] if i < len(trapped) else 0
            col, shd = _color_pair(roles.get(i, "stone"))
            scaled_h = round((hv / max(1, max_total)) * chart_h)
            scaled_tot = round(((hv + wv) / max(1, max_total)) * chart_h)
            if level <= scaled_h:
                row += fg(col, "██") + fg(shd, "▌") + " "
            elif level <= scaled_tot:
                row += fg(C["cyan"], "≈≈") + fg(C["cyan_shadow"], "▌") + " "
            else:
                row += "    "
        out.append(row)

    base = "  0 └─" + "────" * len(items)
    val_row = "  h:  "
    water_row = "  w:  "
    ptr_row = "      "
    has_water = any(w > 0 for w in trapped[: len(items)])
    for i, hv in enumerate(items):
        val_row += fg(C["muted"], f"{hv:<3} ")
        wv = trapped[i] if i < len(trapped) else 0
        water_row += fg(C["cyan"], f"+{wv:<2} ", bold=True) if wv > 0 else "    "
        ptrs = pointers.get(i, [])
        p_str = ",".join(ptrs)[:3]
        ptr_row += fg(C["gold"], f"{p_str:<3} ", bold=True) if p_str else "    "

    out.append(fg(C["dim"], base))
    out.append(val_row)
    if has_water:
        out.append(water_row)
    if any(pointers.values()):
        out.append(ptr_row)
    return out


def render_3d_hashmap(
    mapping: dict[Any, Any],
    *,
    highlight_key: Any = None,
    title: str = "HashMap / Dict",
    max_width: int = 80,
) -> list[str]:
    """Render a dict/set as 3D key->value cards."""
    if not mapping:
        return [fg(C["purple"], f"  {title}: ", bold=True) + fg(C["muted"], "{ } (empty)")]

    entries = list(mapping.items())[:8]
    cards_top = "  "
    cards_mid = "  "
    cards_bot = "  "
    for k, v in entries:
        is_hl = highlight_key is not None and k == highlight_key
        col, shd = _color_pair("active" if is_hl else "secondary")
        txt = f"{k}→{v}"
        if len(txt) > 10:
            txt = txt[:9] + "…"
        w = max(5, len(txt) + 2)
        cards_top += fg(col, "╭" + "─" * w + "╮ ", bold=is_hl)
        cards_mid += fg(col, "│" + txt.center(w) + "│", bold=is_hl) + fg(shd, "▌")
        cards_bot += fg(col, "╰" + "─" * w + "╯", bold=is_hl) + fg(shd, "▌")

    out = [fg(C["purple"], f"  {title} (size={len(mapping)})", bold=True)]
    if visible_len(cards_top) <= max_width:
        out.extend([cards_top, cards_mid, cards_bot])
    else:
        summary = "  " + "  ".join(
            fg(C["gold"] if k == highlight_key else C["purple"], f"[{k}→{v}]", bold=(k == highlight_key))
            for k, v in entries
        )
        out.append(summary)
    return out


def render_3d_linked_list(
    nodes: list[Any],
    *,
    arrows_reversed: Optional[set[int]] = None,
    pointers: Optional[dict[int, list[str]]] = None,
    roles: Optional[dict[int, str]] = None,
    title: str = "3D Linked List",
) -> list[str]:
    """Render a linked list as 3D chained blocks with directional arrows & pointer badges."""
    arrows_reversed = arrows_reversed or set()
    pointers = pointers or {}
    roles = roles or {}
    if not nodes:
        return [fg(C["cyan"], f"  {title}: ", bold=True) + fg(C["muted"], "None")]

    items = nodes[:8]
    ptr_row = "  "
    top_row = "  "
    mid_row = "  "
    bot_row = "  "

    for i, val in enumerate(items):
        col, shd = _color_pair(roles.get(i, "default"))
        vstr = str(val)[:5]
        w = max(3, len(vstr) + 2)
        ptrs = pointers.get(i, [])
        p_txt = ",".join(ptrs)[: w + 2]
        ptr_row += (fg(C["gold"], f"▼{p_txt}".center(w + 2), bold=True) if p_txt else " " * (w + 2)) + "    "

        top_row += fg(col, "╭" + "─" * w + "╮") + "    "
        arrow = fg(C["gold"], " ◀─ ", bold=True) if i in arrows_reversed else fg(C["cyan"], " ─▶ ")
        if i == len(items) - 1:
            arrow = fg(C["muted"], " ─▶ None")
        mid_row += fg(col, "│" + vstr.center(w) + "│") + fg(shd, "▌") + arrow[:-1] if i < len(items) - 1 else fg(col, "│" + vstr.center(w) + "│") + fg(shd, "▌") + arrow
        bot_row += fg(col, "╰" + "─" * w + "╯") + fg(shd, "▌") + "   "

    out = [fg(C["cyan"], f"  {title}", bold=True)]
    if any(pointers.values()):
        out.append(ptr_row)
    out.extend([top_row, mid_row, bot_row])
    return out


def render_3d_binary_tree(
    level_order: list[Any],
    *,
    active_idx: Optional[int] = None,
    visited: Optional[set[int]] = None,
    title: str = "3D Binary Tree",
    max_width: int = 76,
) -> list[str]:
    """Render a level-order binary tree cleanly with 3D node badges & branches."""
    visited = visited or set()
    if not level_order:
        return [fg(C["cyan"], f"  {title}: ", bold=True) + fg(C["muted"], "Empty")]

    out = [fg(C["cyan"], f"  {title}", bold=True)]
    max_levels = 4
    width = min(max_width - 4, 64)

    for depth in range(max_levels):
        start = (1 << depth) - 1
        end = (1 << (depth + 1)) - 1
        if start >= len(level_order):
            break
        slice_nodes = level_order[start:end]
        if all(x is None for x in slice_nodes):
            break

        count = 1 << depth
        slot = max(4, width // count)
        node_line = "  "
        branch_line = "  "
        has_children = (1 << (depth + 1)) - 1 < len(level_order)

        for offset in range(count):
            idx = start + offset
            val = level_order[idx] if idx < len(level_order) else None
            if val is None:
                node_line += " " * slot
                branch_line += " " * slot
                continue

            if idx == active_idx:
                col, shd = _color_pair("active")
            elif idx in visited:
                col, shd = _color_pair("success")
            else:
                col, shd = _color_pair("default")

            txt = f"[{val}]"
            pad_l = max(0, (slot - len(txt) - 1) // 2)
            pad_r = max(0, slot - len(txt) - 1 - pad_l)
            node_line += " " * pad_l + fg(col, txt, bold=(idx == active_idx)) + fg(shd, "▌") + " " * pad_r

            if has_children and depth < max_levels - 1:
                left_c = 2 * idx + 1 < len(level_order) and level_order[2 * idx + 1] is not None
                right_c = 2 * idx + 2 < len(level_order) and level_order[2 * idx + 2] is not None
                b_txt = ("╱" if left_c else " ") + " " + ("╲" if right_c else " ")
                bp_l = max(0, (slot - len(b_txt)) // 2)
                bp_r = max(0, slot - len(b_txt) - bp_l)
                branch_line += " " * bp_l + fg(C["dim"], b_txt) + " " * bp_r

        out.append(node_line)
        if has_children and depth < max_levels - 1 and branch_line.strip():
            out.append(branch_line)
    return out


def render_3d_grid(
    grid: list[list[Any]],
    *,
    visited: Optional[set[tuple[int, int]]] = None,
    frontier: Optional[set[tuple[int, int]]] = None,
    cursor: Optional[tuple[int, int]] = None,
    title: str = "3D Isometric Grid",
) -> list[str]:
    """Render a 2D matrix/grid with isometric row stagger & 3D tile shadows."""
    visited = visited or set()
    frontier = frontier or set()
    rows = min(7, len(grid))
    cols = min(9, len(grid[0])) if rows else 0

    out = [fg(C["cyan"], f"  {title} ({len(grid)}x{len(grid[0]) if grid else 0})", bold=True)]
    for r in range(rows):
        indent = "  " + " " * r  # isometric skew!
        line = indent
        for c in range(cols):
            val = str(grid[r][c])
            is_land = val not in ("0", "False", ".", "")
            if cursor == (r, c) or (r, c) in frontier:
                col, shd = _color_pair("active")
                tile = bg_fg(col, (15, 18, 25), f" {val[:1]} ", bold=True) + fg(shd, "▌")
            elif (r, c) in visited:
                col, shd = (246, 166, 65), (140, 90, 28)
                tile = bg_fg(col, (15, 18, 25), f" {val[:1]} ", bold=False) + fg(shd, "▌")
            elif is_land:
                col, shd = _color_pair("success")
                tile = bg_fg(col, (15, 18, 25), f" {val[:1]} ", bold=True) + fg(shd, "▌")
            else:
                col, shd = (34, 78, 138), (20, 44, 84)
                tile = bg_fg(col, (180, 215, 255), f" {val[:1]} ") + fg(shd, "▖")
            line += tile + " "
        out.append(line)
    return out


def render_code_trace_panel(
    code_lines: list[str],
    active_line_no: int,
    *,
    locals_dict: Optional[dict[str, Any]] = None,
    error_msg: str = "",
    stdout_text: str = "",
    max_width: int = 80,
) -> list[str]:
    """Render a focused slice of the user's code highlighting the current executed line."""
    locals_dict = locals_dict or {}
    out = [fg(C["gold"], "  Your Solution Execution:", bold=True)]

    start = max(1, active_line_no - 2)
    end = min(len(code_lines), active_line_no + 2)
    for ln in range(start, end + 1):
        src = code_lines[ln - 1].rstrip()
        trimmed = src[: max(10, max_width - 14)]
        if ln == active_line_no:
            marker = fg(C["red"] if error_msg else C["gold"], " ▶ ", bold=True)
            num = fg(C["gold"], f"{ln:>3} ", bold=True)
            out.append(marker + num + bg_fg((42, 48, 72), C["white"], trimmed, bold=True))
        else:
            out.append("   " + fg(C["dim"], f"{ln:>3} ") + fg(C["muted"], trimmed))

    # Scalar locals summary
    scalars = []
    for k, v in locals_dict.items():
        if not isinstance(v, (list, dict, set, tuple)):
            scalars.append(f"{k}={v}")
    if scalars:
        out.append("  " + fg(C["cyan"], "Vars: ") + fg(C["white"], "  ".join(scalars[:8])[: max_width - 10]))
    if stdout_text:
        out.append("  " + fg(C["muted"], "Print: ") + fg(C["white"], stdout_text.strip()[: max_width - 12]))
    if error_msg:
        out.append("  " + bg_fg(C["red_shadow"], C["white"], f" ❌ {error_msg[: max_width - 8]} ", bold=True))
    return out


def render_explanation_card(
    title: str,
    explanation: str,
    *,
    complexity_hint: str = "",
    legend_items: Optional[list[tuple[str, tuple[int, int, int]]]] = None,
    max_width: int = 72,
) -> list[str]:
    """Render a full, word-wrapped beginner explanation box inside the diagram panel."""
    w = max(32, max_width - 4)
    out: list[str] = [fg(C["dim"], "  " + "─" * min(w, 68))]
    out.append(fg(C["gold"], f"  {title}", bold=True))
    for ln in textwrap.wrap(explanation.strip(), width=max(24, w - 2)):
        out.append(fg(C["white"], f"    {ln}"))
    if complexity_hint:
        out.append(fg(C["cyan"], f"  Tip: {complexity_hint[:w]}"))
    if legend_items:
        parts = [fg(col, f"■ {lbl}") for lbl, col in legend_items]
        out.append("  Legend: " + "   ".join(parts))
    return out

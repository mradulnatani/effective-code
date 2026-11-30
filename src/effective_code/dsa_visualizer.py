"""Problem-to-3D scene generator & interactive terminal visualizer for DSA problems."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import select
import shutil
import sys
import termios
import textwrap
import time
import tty
from typing import Any, Optional

from .diagram3d import (
    C as DC,
    bg_fg,
    fg,
    pad_ansi,
    render_3d_array_blocks,
    render_3d_binary_tree,
    render_3d_elevation_bars,
    render_3d_grid,
    render_3d_hashmap,
    render_3d_linked_list,
    render_code_trace_panel,
    render_explanation_card,
)
from .leetcode_api import ProblemDetail, parse_problem_html
from .renderer3d import Box3D, Camera, Label3D, Line3D, RGB, Renderer3D, Scene3D, Vec3
from .tracer import TraceEvent, trace_python_solution


PALETTE = {
    "accent": (99, 179, 237),
    "primary": (79, 140, 255),
    "secondary": (155, 114, 242),
    "success": (72, 207, 134),
    "warning": (250, 190, 68),
    "danger": (245, 92, 108),
    "water": (45, 200, 245),
    "stone": (118, 128, 152),
    "muted": (64, 74, 96),
    "gold": (255, 210, 75),
    "land": (76, 187, 115),
    "visited": (246, 166, 65),
    "sea": (32, 84, 148),
}


@dataclass
class VizStep:
    """One animated step in a DSA problem's 3D walkthrough."""

    title: str
    explanation: str
    state_summary: str
    scene: Scene3D
    complexity_hint: str = ""
    diagram_lines: list[str] = field(default_factory=list)


@dataclass
class VizPlan:
    """Complete 3D walkthrough plan for a problem & test case."""

    problem_title: str
    problem_slug: str
    difficulty: str
    mode: str
    testcase_label: str
    problem_statement: str = ""
    example_io: str = ""
    problem_guide_lines: list[str] = field(default_factory=list)
    steps: list[VizStep] = field(default_factory=list)
    default_camera: Camera = field(default_factory=Camera)
    has_user_trace: bool = False


def parse_testcase_values(raw_testcase: str) -> list[Any]:
    """Parse newline-separated LeetCode testcase values into Python objects."""
    values: list[Any] = []
    for raw_line in raw_testcase.strip().splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Convert JSON null/true/false before literal_eval fallback
        try:
            values.append(json.loads(line))
            continue
        except json.JSONDecodeError:
            pass
        try:
            py_line = (
                line.replace("null", "None")
                .replace("true", "True")
                .replace("false", "False")
            )
            values.append(ast.literal_eval(py_line))
        except (ValueError, SyntaxError):
            values.append(line)
    return values


def detect_viz_mode(problem: ProblemDetail, parsed_inputs: list[Any], requested_mode: str = "auto") -> str:
    """Choose the best 3D visualization mode from slug, topic tags, and input shapes."""
    if requested_mode and requested_mode != "auto":
        return requested_mode

    slug = problem.title_slug.lower()
    tags = set(t.lower() for t in problem.topic_tags)

    if "rain-water" in slug or "container-with-most-water" in slug:
        return "water"
    if "two-sum" in slug:
        return "two-sum"
    if "merge-intervals" in slug or "interval" in slug:
        return "intervals"
    if "binary-search" in slug or "binary-search" in tags:
        if parsed_inputs and isinstance(parsed_inputs[0], list) and all(isinstance(x, (int, float)) for x in parsed_inputs[0]):
            return "binary-search"
    if "tree" in tags or "binary-tree" in tags or "tree" in slug:
        return "tree"
    if "linked-list" in tags or "linked-list" in slug:
        return "linked-list"
    if "coin-change" in slug or ("dynamic-programming" in tags and parsed_inputs and isinstance(parsed_inputs[0], list) and len(parsed_inputs) >= 2 and isinstance(parsed_inputs[1], int)):
        return "dp"

    if parsed_inputs:
        first = parsed_inputs[0]
        if isinstance(first, list) and first and isinstance(first[0], list):
            # Check intervals [[a,b], ...] vs 2D grid
            if all(isinstance(row, list) and len(row) == 2 and all(isinstance(v, (int, float)) for v in row) for row in first) and "matrix" not in tags:
                return "intervals"
            return "grid"
        if isinstance(first, list) and any(x is None for x in first):
            return "tree"
        if isinstance(first, list) and all(isinstance(x, (int, float)) for x in first):
            if "dynamic-programming" in tags:
                return "dp"
            if "two-pointers" in tags or "sliding-window" in tags:
                return "two-pointers"
            return "array"
        if isinstance(first, str):
            return "string"

    if "matrix" in tags or "depth-first-search" in tags or "breadth-first-search" in tags:
        return "grid"
    return "array"


def _topic_mental_model(tags: list[str]) -> str:
    tset = {t.lower() for t in tags}
    if "dynamic-programming" in tset:
        return "Dynamic Programming: define subproblem dp[i] (or dp[i][j]) & transition from smaller states."
    if "two-pointers" in tset:
        return "Two Pointers: place L and R pointers and move based on comparison / invariant."
    if "sliding-window" in tset:
        return "Sliding Window: expand right pointer, shrink left pointer when window becomes invalid."
    if "hash-table" in tset:
        return "HashMap / Set: trade O(n) memory for O(1) complement or frequency lookup."
    if "binary-search" in tset:
        return "Binary Search: check mid and discard half of the monotonic search space each step."
    if "tree" in tset or "binary-tree" in tset:
        return "Tree Recursion / BFS: solve left & right subtrees or traverse level-by-level with a queue."
    if "linked-list" in tset:
        return "Linked List Pointers: track prev/curr/next carefully before rewiring .next."
    if "stack" in tset or "monotonic-stack" in tset:
        return "Stack: keep unresolved elements in LIFO order until a matching/larger element pops them."
    if "breadth-first-search" in tset or "depth-first-search" in tset:
        return "Graph/Grid Search: mark visited immediately to avoid cycles while exploring neighbors."
    return "Break the problem into small examples, identify invariants, and watch constraints."


def _compute_trapped_water(heights: list[int]) -> list[int]:
    n = len(heights)
    if n < 3:
        return [0] * n
    left_max = [0] * n
    right_max = [0] * n
    cur = 0
    for i in range(n):
        cur = max(cur, heights[i])
        left_max[i] = cur
    cur = 0
    for i in range(n - 1, -1, -1):
        cur = max(cur, heights[i])
        right_max[i] = cur
    return [max(0, min(left_max[i], right_max[i]) - heights[i]) for i in range(n)]


def _build_story_goal_diagram(
    problem: ProblemDetail,
    parsed_inputs: list[Any],
    chosen_mode: str,
    ex_in: str,
    ex_out: str,
) -> list[str]:
    """Create a concrete problem-specific visual diagram showing why Input -> Output."""
    out: list[str] = [fg(DC["gold"], "  GOAL: HOW INPUT BECOMES OUTPUT", bold=True), ""]

    if chosen_mode == "water" and parsed_inputs and isinstance(parsed_inputs[0], list):
        heights = [int(x) for x in parsed_inputs[0][:14]]
        if "container" in problem.title_slug.lower():
            out.extend(
                render_3d_elevation_bars(
                    heights,
                    pointers={1: ["L"], max(0, len(heights) - 1): ["R"]},
                    roles={1: "active", max(0, len(heights) - 1): "secondary"},
                    title=f"Goal: Maximize (R - L) * min(h[L], h[R]) -> {ex_out}",
                )
            )
        else:
            trapped = _compute_trapped_water(heights)
            out.extend(
                render_3d_elevation_bars(
                    heights,
                    trapped=trapped,
                    title=f"Goal: Water Fills Valleys Between Tall Walls (Total = {sum(trapped)})",
                )
            )
        return out

    if chosen_mode == "tree" and parsed_inputs and isinstance(parsed_inputs[0], list):
        arr = list(parsed_inputs[0][:15])
        if "invert" in problem.title_slug.lower():
            inv = list(arr)
            _swap_subtrees(inv, 1, 2)
            out.extend(render_3d_binary_tree(inv, visited=set(range(len(inv))), title="Goal: Inverted Mirror Tree"))
        else:
            out.extend(render_3d_binary_tree(arr, visited=set(range(len(arr))), title=f"Goal: Output = {ex_out}"))
        return out

    if chosen_mode == "linked-list" and parsed_inputs and isinstance(parsed_inputs[0], list):
        vals = list(parsed_inputs[0][:8])
        rev_vals = list(reversed(vals)) if "reverse" in problem.title_slug.lower() else vals
        out.extend(
            render_3d_linked_list(
                rev_vals,
                roles={i: "success" for i in range(len(rev_vals))},
                pointers={0: ["head"]},
                title=f"Goal Linked List -> {ex_out}",
            )
        )
        return out

    if chosen_mode == "grid" and parsed_inputs and isinstance(parsed_inputs[0], list) and parsed_inputs[0] and isinstance(parsed_inputs[0][0], list):
        grid = parsed_inputs[0]
        visited = {
            (r, c)
            for r in range(min(7, len(grid)))
            for c in range(min(9, len(grid[r])))
            if str(grid[r][c]) not in ("0", "False", ".", "")
        }
        out.extend(render_3d_grid(grid, visited=visited, title=f"Goal: Connected Regions -> Output {ex_out}"))
        return out

    if chosen_mode == "two-sum" and parsed_inputs and isinstance(parsed_inputs[0], list):
        nums = parsed_inputs[0][:12]
        target = parsed_inputs[1] if len(parsed_inputs) > 1 else "?"
        out_vals = parse_testcase_values(ex_out)
        hl_indices: set[int] = set()
        if out_vals and isinstance(out_vals[0], list):
            hl_indices = {int(i) for i in out_vals[0] if isinstance(i, int)}
        roles = {i: ("success" if i in hl_indices else "default") for i in range(len(nums))}
        ptrs = {i: ["MATCH"] for i in hl_indices if 0 <= i < len(nums)}
        out.extend(
            render_3d_array_blocks(
                nums,
                pointers=ptrs,
                roles=roles,
                title=f"Goal: Pick Two Numbers Summing to Target={target} -> {ex_out}",
                max_width=64,
            )
        )
        return out

    if chosen_mode == "string" and parsed_inputs:
        s_val = str(parsed_inputs[0])
        p_val = str(parsed_inputs[1]) if len(parsed_inputs) > 1 else ""
        out.extend(render_3d_array_blocks(list(s_val), roles={i: "default" for i in range(len(s_val))}, title=f"String s = \"{s_val}\"", max_width=64))
        if p_val:
            out.append("")
            p_roles = {i: ("active" if ch in (".", "*") else "success") for i, ch in enumerate(p_val)}
            out.extend(render_3d_array_blocks(list(p_val), roles=p_roles, title=f"Pattern p = \"{p_val}\"  ('.'=any, '*'=repeat prev)", max_width=64))
        out.append("")
        out.append(fg(DC["green"], f"  Expected Result: {ex_out}", bold=True))
        return out

    if parsed_inputs and isinstance(parsed_inputs[0], list):
        out.extend(render_3d_array_blocks(parsed_inputs[0], title=f"Given Input -> Target Output: {ex_out}", max_width=64))
    else:
        out.extend(
            render_3d_array_blocks(
                [ex_in[:18], f"Result: {ex_out[:16]}"],
                pointers={1: ["GOAL"]},
                roles={0: "default", 1: "success"},
                title="Input -> Expected Output",
                max_width=64,
            )
        )
    return out


def _build_problem_story_steps(
    problem: ProblemDetail,
    parsed_inputs: list[Any],
    sample_scene: Scene3D,
    chosen_mode: str = "array",
) -> list[VizStep]:
    """Build 3 beginner-friendly 3D scenes explaining the problem statement, goal, and scale."""
    parsed_text = parse_problem_html(problem.content_html)
    first_sentence = (parsed_text.description.splitlines()[0] if parsed_text.description else problem.title).strip()
    ex0 = parsed_text.examples[0] if parsed_text.examples else {}
    ex_in = ex0.get("input") or str(parsed_inputs)
    ex_out = ex0.get("output") or "(see problem output)"
    ex_why = ex0.get("explanation") or "Transform the given input into the target output following the problem rules."
    constraints_str = " | ".join(parsed_text.constraints[:3]) if parsed_text.constraints else "Check edge cases: empty, single element, duplicates"
    mental_model = _topic_mental_model(problem.topic_tags)

    world_boxes = [Box3D(**vars(b)) for b in sample_scene.boxes]
    world_lines = [Line3D(**vars(l)) for l in sample_scene.lines]
    world_labels = [Label3D(**vars(lb)) for lb in sample_scene.labels]
    world_labels.append(Label3D(Vec3(0.0, 5.2, 0.0), f"GIVEN: {ex_in[:36]}", fg=PALETTE["accent"]))

    story1_diag: list[str] = [
        fg(DC["gold"], "  INPUT ANATOMY: WHAT ARE YOU GIVEN?", bold=True),
        "",
    ]
    if chosen_mode == "water" and parsed_inputs and isinstance(parsed_inputs[0], list):
        heights = [int(x) for x in parsed_inputs[0][:14]]
        story1_diag.extend(render_3d_elevation_bars(heights, title="Input Elevation Terrain (No Rain Yet)"))
    elif chosen_mode == "tree" and parsed_inputs and isinstance(parsed_inputs[0], list):
        story1_diag.extend(render_3d_binary_tree(parsed_inputs[0][:15], title="Input Binary Tree (Level-Order)"))
    elif chosen_mode == "linked-list" and parsed_inputs and isinstance(parsed_inputs[0], list):
        story1_diag.extend(render_3d_linked_list(parsed_inputs[0][:8], pointers={0: ["head"]}, title="Input Singly Linked List"))
    elif parsed_inputs:
        for arg_idx, arg_val in enumerate(parsed_inputs[:3]):
            if isinstance(arg_val, list) and arg_val and isinstance(arg_val[0], list):
                story1_diag.extend(render_3d_grid(arg_val, title=f"Input #{arg_idx + 1} (2D Matrix / Grid)"))
            elif isinstance(arg_val, list):
                story1_diag.extend(render_3d_array_blocks(arg_val, title=f"Input #{arg_idx + 1} (Sequence)", max_width=64))
            elif isinstance(arg_val, str):
                story1_diag.extend(render_3d_array_blocks(list(arg_val), title=f"Input #{arg_idx + 1}: \"{arg_val[:20]}\"", max_width=64))
            else:
                story1_diag.extend(render_3d_array_blocks([arg_val], roles={0: "active"}, title=f"Input #{arg_idx + 1} (Scalar / Target)", max_width=64))
            story1_diag.append("")

    story1 = VizStep(
        title="Problem Story 1/3: Understand the Inputs",
        explanation=f"{first_sentence} Pattern clue: {mental_model}",
        state_summary=f"Input: {ex_in[:70]}  |  Topics: {', '.join(problem.topic_tags[:4]) or 'DSA'}",
        complexity_hint="Press [n] to see how Input becomes Expected Output",
        scene=Scene3D(boxes=world_boxes, lines=world_lines, labels=world_labels, grid_extent=sample_scene.grid_extent),
        diagram_lines=story1_diag,
    )

    goal_boxes = [
        Box3D(Vec3(-2.6, 1.3, 1.1), Vec3(2.4, 2.2, 1.6), PALETTE["primary"], label=f"IN: {ex_in[:18]}", edge_highlight=PALETTE["accent"]),
        Box3D(Vec3(0.0, 1.5, 0.0), Vec3(1.5, 1.5, 1.5), PALETTE["secondary"], alpha=0.65, label="YOUR CODE"),
        Box3D(Vec3(2.8, 1.6, -1.1), Vec3(2.4, 2.8, 1.6), PALETTE["success"], label=f"OUT: {ex_out[:18]}", edge_highlight=PALETTE["gold"]),
    ]
    goal_lines = [
        Line3D(Vec3(-1.3, 1.6, 0.9), Vec3(-0.75, 1.6, 0.2), PALETTE["accent"], arrow=True),
        Line3D(Vec3(0.75, 1.6, -0.2), Vec3(1.5, 1.8, -0.9), PALETTE["gold"], arrow=True, label="goal"),
    ]
    goal_labels = [Label3D(Vec3(0.0, 4.3, 0.0), f"Goal: Return {ex_out[:32]}", fg=PALETTE["gold"])]
    story2_diag = _build_story_goal_diagram(problem, parsed_inputs, chosen_mode, ex_in, ex_out)
    story2 = VizStep(
        title="Problem Story 2/3: Concrete Example & Expected Output",
        explanation=f"Why Output={ex_out}: {ex_why} Key Idea: {mental_model}",
        state_summary=f"Input: {ex_in[:40]}  ==>  Expected Output: {ex_out[:40]}",
        complexity_hint="Verify you understand why this example produces the expected output",
        scene=Scene3D(boxes=goal_boxes, lines=goal_lines, labels=goal_labels, grid_extent=6),
        diagram_lines=story2_diag,
    )

    scale_boxes = [
        Box3D(Vec3(-2.4, 2.2, 0.0), Vec3(1.2, 4.4, 1.2), PALETTE["danger"], label="O(n^2) Slow"),
        Box3D(Vec3(0.0, 1.1, 0.0), Vec3(1.2, 2.2, 1.2), PALETTE["warning"], label="O(n log n)"),
        Box3D(Vec3(2.4, 0.5, 0.0), Vec3(1.2, 1.0, 1.2), PALETTE["success"], label="O(n) Fast", edge_highlight=PALETTE["gold"]),
    ]
    scale_labels = [Label3D(Vec3(0.0, 5.0, 0.0), "Constraint Scale Comparison", fg=PALETTE["accent"])]
    story3_diag = [
        fg(DC["gold"], "  CONSTRAINTS & PERFORMANCE TARGET", bold=True),
        "",
        *render_3d_elevation_bars(
            [9, 4, 2],
            pointers={2: ["AIM"]},
            roles={0: "danger", 1: "active", 2: "success"},
            title="Operations Growth: [0]=O(n^2)  [1]=O(n log n)  [2]=O(n)",
        ),
        "",
        fg(DC["cyan"], "  Rules & Edge Cases to Check:"),
        *[fg(DC["white"], f"    • {c[:58]}") for c in (parsed_text.constraints[:4] or ["Empty input, single element, duplicates, boundary values"])],
    ]
    story3 = VizStep(
        title="Problem Story 3/3: Constraints & Edge Cases",
        explanation=f"Respect bounds ({constraints_str}). {mental_model}",
        state_summary=f"Constraints: {constraints_str[:85]}",
        complexity_hint="Press [n] to step through the algorithm walkthrough!",
        scene=Scene3D(boxes=scale_boxes, labels=scale_labels, grid_extent=6),
        diagram_lines=story3_diag,
    )
    return [story1, story2, story3]


def _extract_pointer_map(locals_data: dict[str, Any], array_len: int) -> dict[int, list[str]]:
    """Map integer pointer variables (i, j, l, r, mid, etc.) to valid array indices."""
    ptrs: dict[int, list[str]] = {}
    ignored = {"target", "k", "n", "m", "ans", "res", "total", "water", "count", "sum", "best", "max_area"}
    for name, val in locals_data.items():
        if isinstance(val, int) and not isinstance(val, bool) and name.lower() not in ignored:
            if 0 <= val < array_len:
                ptrs.setdefault(val, []).append(name)
    return ptrs


def _render_trace_event_diagram(
    ev: TraceEvent,
    code_lines: list[str],
    problem: ProblemDetail,
    parsed_inputs: list[Any],
    cols: int,
    *,
    is_final: bool = False,
    verdict_banner: str = "",
) -> list[str]:
    """Render live user-code data structures in crisp 3D + active code execution slice."""
    out: list[str] = []
    if verdict_banner:
        is_ok = verdict_banner.startswith("✅")
        out.append("  " + bg_fg(DC["green_shadow"] if is_ok else DC["red_shadow"], DC["white"], f" {verdict_banner[:max(20, cols-6)]} ", bold=True))
        out.append("")

    # 1. Code execution slice
    out.extend(
        render_code_trace_panel(
            code_lines,
            ev.line_no,
            locals_dict=ev.locals_data,
            error_msg=ev.error,
            stdout_text=ev.stdout,
            max_width=cols,
        )
    )
    out.append("")

    # 2. Live 3D data structures from user's local variables
    rendered_any = False
    for name, val in ev.locals_data.items():
        if isinstance(val, dict) and val.get("__type__") == "ListNode":
            out.extend(render_3d_linked_list(val.get("values") or [], title=f"3D LinkedList: {name}"))
            out.append("")
            rendered_any = True
        elif isinstance(val, dict) and val.get("__type__") == "TreeNode":
            out.extend(render_3d_binary_tree(val.get("values") or [], title=f"3D Tree: {name}", max_width=cols))
            out.append("")
            rendered_any = True
        elif isinstance(val, list) and val and isinstance(val[0], list):
            r_idx = ev.locals_data.get("r") if isinstance(ev.locals_data.get("r"), int) else ev.locals_data.get("i")
            c_idx = ev.locals_data.get("c") if isinstance(ev.locals_data.get("c"), int) else ev.locals_data.get("j")
            cursor = (r_idx, c_idx) if isinstance(r_idx, int) and isinstance(c_idx, int) else None
            out.extend(render_3d_grid(val, cursor=cursor, title=f"3D Grid: {name}"))
            out.append("")
            rendered_any = True
        elif isinstance(val, list):
            ptrs = _extract_pointer_map(ev.locals_data, len(val))
            roles = {idx: "active" for idx in ptrs}
            if ("rain-water" in problem.title_slug or "height" in name.lower()) and all(isinstance(x, int) for x in val):
                out.extend(render_3d_elevation_bars(val, pointers=ptrs, roles=roles, title=f"3D Elevation: {name}"))
            else:
                out.extend(render_3d_array_blocks(val, pointers=ptrs, roles=roles, title=f"3D Array: {name}", max_width=cols))
            out.append("")
            rendered_any = True
        elif isinstance(val, dict):
            out.extend(render_3d_hashmap(val, title=f"3D Map: {name}", max_width=cols))
            out.append("")
            rendered_any = True

    if not rendered_any and parsed_inputs and isinstance(parsed_inputs[0], list):
        out.extend(render_3d_array_blocks(parsed_inputs[0], title="Problem Input", max_width=cols))

    return out


def _build_user_trace_steps(
    problem: ProblemDetail,
    parsed_inputs: list[Any],
    solution_file: Path,
    testcase_index: int,
    fallback_scene: Scene3D,
) -> tuple[list[VizStep], bool]:
    """Trace user's Python file and produce live 3D visual steps for every executed line."""
    if solution_file.suffix.lower() != ".py":
        return [
            VizStep(
                title="Editor Live View (Non-Python Solution)",
                explanation=f"Line-by-line local variable tracing is automatic for Python3; use :EcodeTest to judge {solution_file.name}.",
                state_summary=f"File: {solution_file.name}",
                complexity_hint="Press [m] to switch to Problem Story or Algorithm Walkthrough",
                scene=fallback_scene,
            )
        ], False

    tr = trace_python_solution(solution_file, problem, parsed_inputs, testcase_index=testcase_index)
    if tr.incomplete_solution and not tr.events:
        return [
            VizStep(
                title="Waiting for Your Solution Code...",
                explanation=tr.error_message or "Write your logic in `class Solution`, save (:w), and this panel auto-updates!",
                state_summary=f"File: {solution_file.name} (stub detected)",
                complexity_hint="Auto-refreshes whenever you save your file in Vim/Neovim",
                scene=fallback_scene,
                diagram_lines=render_code_trace_panel(tr.code_lines, 1, error_msg=tr.error_message, max_width=72),
            )
        ], False

    if not tr.events:
        return [
            VizStep(
                title="Solution Error",
                explanation=tr.error_message or "Could not trace solution.",
                state_summary=f"File: {solution_file.name}",
                complexity_hint="Fix the syntax/setup error and save (:w)",
                scene=fallback_scene,
                diagram_lines=render_code_trace_panel(tr.code_lines, 1, error_msg=tr.error_message, max_width=72),
            )
        ], True

    verdict_banner = ""
    if tr.error_message:
        verdict_banner = f"❌ Execution Error: {tr.error_message}"
    elif tr.is_correct is True:
        verdict_banner = f"✅ Sample Passed! Output: {tr.actual_output}"
    elif tr.is_correct is False:
        verdict_banner = f"❌ Wrong Answer: Got {tr.actual_output} | Expected {tr.expected_output}"
    elif tr.incomplete_solution:
        verdict_banner = "⏳ Solution returned None (finish writing & save :w to re-trace)"

    steps: list[VizStep] = []
    total_ev = len(tr.events)
    for idx, ev in enumerate(tr.events):
        is_last = idx == total_ev - 1
        diag = _render_trace_event_diagram(
            ev,
            tr.code_lines,
            problem,
            parsed_inputs,
            cols=76,
            is_final=is_last,
            verdict_banner=verdict_banner if (is_last or ev.error) else "",
        )
        step_title = f"Your Code Step {idx + 1}/{total_ev} (Line {ev.line_no})"
        if ev.error:
            expl = f"Error at line {ev.line_no}: {ev.error}"
        elif is_last and verdict_banner:
            expl = verdict_banner
        else:
            expl = f"Executed `{ev.source_line.strip()}`"
        scalar_summary = " ".join(
            f"{k}={v}" for k, v in ev.locals_data.items() if not isinstance(v, (list, dict))
        )
        steps.append(
            VizStep(
                title=step_title,
                explanation=expl,
                state_summary=scalar_summary or f"line {ev.line_no}",
                complexity_hint="Save (:w) in editor to re-trace live",
                scene=fallback_scene,
                diagram_lines=diag,
            )
        )
    return steps, True


def _scene_to_crisp_lines(step: VizStep, chosen_mode: str, max_width: int) -> list[str]:
    """Convert any Scene3D step into a crisp, labeled 3D isometric diagram."""
    if step.diagram_lines:
        return step.diagram_lines

    boxes = step.scene.boxes
    if not boxes:
        return [fg(DC["muted"], "  (empty scene)")]

    # Detect water elevation scene
    has_water = any(b.alpha < 0.99 and b.color == PALETTE["water"] for b in boxes)
    if chosen_mode == "water" and (has_water or any(b.color == PALETTE["stone"] for b in boxes)):
        # Reconstruct bars sorted by x
        stone_by_x: dict[float, tuple[int, str]] = {}
        water_by_x: dict[float, int] = {}
        for b in boxes:
            if b.color == PALETTE["water"]:
                try:
                    water_by_x[round(b.center.x, 2)] = int(b.label.lstrip("+") or 0)
                except ValueError:
                    water_by_x[round(b.center.x, 2)] = max(1, round(b.size.y * 2))
            else:
                role = "active" if b.color == PALETTE["warning"] else ("secondary" if b.color == PALETTE["secondary"] else "stone")
                try:
                    hv = int(b.label) if b.label else round(b.size.y * 2)
                except ValueError:
                    hv = round(b.size.y * 2)
                stone_by_x[round(b.center.x, 2)] = (hv, role)
        xs = sorted(stone_by_x.keys())
        heights = [stone_by_x[x][0] for x in xs]
        trapped = [water_by_x.get(x, 0) for x in xs]
        roles = {i: stone_by_x[x][1] for i, x in enumerate(xs)}
        ptrs: dict[int, list[str]] = {}
        for lb in step.scene.labels:
            if lb.text.startswith("L(") or lb.text.startswith("R("):
                tag = lb.text.split("(")[0]
                try:
                    idx = int(lb.text.split("(")[1].rstrip(")"))
                    ptrs.setdefault(idx, []).append(tag)
                except ValueError:
                    pass
        if heights:
            return render_3d_elevation_bars(heights, trapped=trapped, pointers=ptrs, roles=roles)

    # Detect grid scene (multiple distinct z rows >= 2)
    z_vals = sorted({round(b.center.z, 2) for b in boxes})
    if chosen_mode == "grid" and len(z_vals) >= 2:
        grid_map: dict[tuple[float, float], str] = {}
        visited: set[tuple[int, int]] = set()
        frontier: set[tuple[int, int]] = set()
        xs = sorted({round(b.center.x, 2) for b in boxes})
        for b in boxes:
            grid_map[(round(b.center.z, 2), round(b.center.x, 2))] = b.label or ("1" if b.color != PALETTE["sea"] else "0")
        grid = [[grid_map.get((zv, xv), "0") for xv in xs] for zv in z_vals]
        for b in boxes:
            ri = z_vals.index(round(b.center.z, 2))
            ci = xs.index(round(b.center.x, 2))
            if b.color == PALETTE["warning"]:
                frontier.add((ri, ci))
            elif b.color == PALETTE["visited"]:
                visited.add((ri, ci))
        return render_3d_grid(grid, visited=visited, frontier=frontier)

    # Detect binary tree scene (connected lines & distinct Y levels >= 2)
    y_vals = sorted({round(b.center.y, 2) for b in boxes}, reverse=True)
    if chosen_mode == "tree" and len(y_vals) >= 2 and step.scene.lines:
        sorted_boxes = sorted(boxes, key=lambda b: (-round(b.center.y, 2), b.center.x))
        vals = [b.label for b in sorted_boxes]
        visited_t = {i for i, b in enumerate(sorted_boxes) if b.color == PALETTE["success"]}
        active_t = next((i for i, b in enumerate(sorted_boxes) if b.color == PALETTE["warning"]), None)
        return render_3d_binary_tree(vals, active_idx=active_t, visited=visited_t, max_width=max_width)

    # Detect linked list scene
    if chosen_mode == "linked-list" and "Overview" in step.title or (chosen_mode == "linked-list" and step.scene.boxes):
        sorted_b = sorted(boxes, key=lambda b: b.center.x)
        vals = [b.label for b in sorted_b]
        roles = {
            i: ("active" if b.color == PALETTE["warning"] else ("success" if b.color == PALETTE["success"] else "default"))
            for i, b in enumerate(sorted_b)
        }
        ptrs: dict[int, list[str]] = {}
        for lb in step.scene.labels:
            if lb.text in ("prev", "curr", "next"):
                best_i = min(range(len(sorted_b)), key=lambda i: abs(sorted_b[i].center.x - lb.pos.x))
                ptrs.setdefault(best_i, []).append(lb.text)
        rev = {i for i in range(len(sorted_b)) if roles.get(i) == "success"}
        return render_3d_linked_list(vals, arrows_reversed=rev, pointers=ptrs, roles=roles)

    # Default: crisp 3D array / cards + optional HashMap vault row (e.g. Two Sum)
    front_boxes = sorted([b for b in boxes if b.center.z >= -0.5], key=lambda b: b.center.x)
    back_boxes = sorted([b for b in boxes if b.center.z < -0.5], key=lambda b: b.center.x)
    out: list[str] = []
    if front_boxes:
        vals = [b.label or "?" for b in front_boxes]
        roles = {}
        for i, b in enumerate(front_boxes):
            if b.color == PALETTE["warning"]:
                roles[i] = "active"
            elif b.color == PALETTE["success"]:
                roles[i] = "success"
            elif b.color == PALETTE["danger"]:
                roles[i] = "danger"
            elif b.color == PALETTE["muted"]:
                roles[i] = "muted"
        ptrs: dict[int, list[str]] = {}
        for lb in step.scene.labels:
            if any(lb.text.startswith(p) for p in ("L=", "R=", "mid=")):
                best_i = min(range(len(front_boxes)), key=lambda i: abs(front_boxes[i].center.x - lb.pos.x))
                ptrs.setdefault(best_i, []).append(lb.text.split("=")[0])
        out.extend(render_3d_array_blocks(vals, pointers=ptrs, roles=roles, title="3D State View", max_width=max_width))

    if back_boxes:
        kv: dict[str, str] = {}
        hl_k = None
        for b in back_boxes:
            if "->" in b.label:
                k, v = b.label.split("->", 1)
                kv[k] = v
                if b.color == PALETTE["success"]:
                    hl_k = k
        if kv:
            out.append("")
            out.extend(render_3d_hashmap(kv, highlight_key=hl_k, title="3D HashMap Vault", max_width=max_width))
        else:
            out.append("")
            out.extend(
                render_3d_array_blocks(
                    [b.label for b in back_boxes],
                    roles={i: "success" for i in range(len(back_boxes))},
                    title="Output / Target Lane",
                    max_width=max_width,
                )
            )
    return out


def build_viz_plan(
    problem: ProblemDetail,
    testcase_index: int = 0,
    custom_input: Optional[str] = None,
    mode: str = "auto",
    view: str = "all",
    solution_file: Optional[Path] = None,
) -> VizPlan:
    """Build an interactive multi-step 3D visualization plan for a LeetCode problem."""
    if custom_input is not None:
        raw_tc = custom_input
        tc_label = "Custom Input"
    elif problem.example_testcases:
        idx = testcase_index % len(problem.example_testcases)
        raw_tc = problem.example_testcases[idx]
        tc_label = f"Example {idx + 1}/{len(problem.example_testcases)}"
    elif problem.sample_testcase:
        raw_tc = problem.sample_testcase
        tc_label = "Sample 1/1"
    else:
        raw_tc = "[2,7,11,15]\n9"
        tc_label = "Default"

    parsed = parse_testcase_values(raw_tc)
    chosen_mode = detect_viz_mode(problem, parsed, requested_mode=mode)

    builders = {
        "two-sum": _build_two_sum_steps,
        "water": _build_water_steps,
        "two-pointers": _build_two_pointers_steps,
        "tree": _build_tree_steps,
        "grid": _build_grid_steps,
        "linked-list": _build_linked_list_steps,
        "dp": _build_dp_steps,
        "binary-search": _build_binary_search_steps,
        "intervals": _build_intervals_steps,
        "string": _build_string_steps,
        "array": _build_array_steps,
    }
    builder = builders.get(chosen_mode, _build_array_steps)
    algo_steps, cam = builder(problem, parsed)
    if not algo_steps:
        algo_steps, cam = _build_array_steps(problem, parsed)
    if not algo_steps:
        algo_steps = [
            VizStep(
                title=f"Problem Overview: {problem.title}",
                explanation=f"Topics: {', '.join(problem.topic_tags) or 'DSA'}",
                state_summary=f"Input={parsed}",
                scene=Scene3D(boxes=[Box3D(Vec3(0, 0.8, 0), Vec3(1.5, 1.5, 1.5), PALETTE["primary"], label=problem.title[:10])]),
            )
        ]

    story_steps = _build_problem_story_steps(problem, parsed, algo_steps[0].scene, chosen_mode=chosen_mode)

    trace_steps: list[VizStep] = []
    has_trace = False
    if solution_file is not None and solution_file.exists():
        trace_steps, has_trace = _build_user_trace_steps(
            problem, parsed, solution_file, testcase_index, algo_steps[0].scene
        )

    if view == "trace" and trace_steps:
        steps = trace_steps
    elif view == "problem":
        steps = story_steps
    elif view == "algorithm":
        steps = algo_steps
    else:
        if has_trace and trace_steps:
            steps = story_steps[:1] + trace_steps
        else:
            steps = story_steps + algo_steps

    # Populate crisp Problem Statement HUD & Problem Guide sections
    parsed_text = parse_problem_html(problem.content_html)
    stmt = " ".join(parsed_text.description.splitlines()).strip()
    ex0 = parsed_text.examples[0] if parsed_text.examples else {}
    ex_io = ""
    if ex0:
        ex_io = f"Example: {ex0.get('input', '')}  ==>  Output: {ex0.get('output', '')}".strip()

    guide_sections: list[str] = []
    if parsed_text.description:
        guide_sections.append("[SECTION]PROBLEM STATEMENT")
        for para in parsed_text.description.splitlines():
            p = para.strip()
            if p:
                guide_sections.append(p)
        guide_sections.append("")
    if parsed_text.examples:
        guide_sections.append("[SECTION]EXAMPLES")
        for ex in parsed_text.examples[:2]:
            guide_sections.append(f"[TITLE]{ex['title']}")
            if ex.get("input"):
                guide_sections.append(f"  In:  {ex['input']}")
            if ex.get("output"):
                guide_sections.append(f"  Out: {ex['output']}")
            if ex.get("explanation"):
                guide_sections.append(f"  Why: {ex['explanation']}")
        guide_sections.append("")
    if parsed_text.constraints:
        guide_sections.append("[SECTION]CONSTRAINTS")
        for c in parsed_text.constraints[:5]:
            guide_sections.append(f"  • {c}")
        guide_sections.append("")
    if problem.hints:
        guide_sections.append("[SECTION]HINT")
        guide_sections.append(f"  {problem.hints[0]}")

    return VizPlan(
        problem_title=f"#{problem.frontend_id} {problem.title}".strip(),
        problem_slug=problem.title_slug,
        difficulty=problem.difficulty,
        mode=f"{chosen_mode}:{view}",
        testcase_label=tc_label,
        problem_statement=stmt,
        example_io=ex_io,
        problem_guide_lines=guide_sections,
        steps=steps,
        default_camera=cam,
        has_user_trace=has_trace,
    )


def _scale_height(val: float, max_abs: float, max_h: float = 4.2) -> float:
    if max_abs <= 0:
        return 0.4
    return max(0.35, (abs(val) / max_abs) * max_h)


def _array_x(idx: int, n: int, spacing: float = 1.35) -> float:
    return (idx - (n - 1) * 0.5) * spacing


# ---------------------------------------------------------------------------
# 1. Two Sum (3D Array Pillars + 3D HashMap Vault + Complement Bridge)
# ---------------------------------------------------------------------------
def _build_two_sum_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    nums = [int(x) for x in parsed[0]] if parsed and isinstance(parsed[0], list) else [2, 7, 11, 15]
    target = int(parsed[1]) if len(parsed) > 1 and isinstance(parsed[1], (int, float)) else 9
    nums = nums[:12]
    max_val = max((abs(x) for x in nums), default=1)
    n = len(nums)

    steps: list[VizStep] = []
    seen: dict[int, int] = {}

    # Intro step
    steps.append(
        VizStep(
            title="Overview: Array + O(1) HashMap Complement Lookup",
            explanation=(
                f"Goal: find two indices i != j with nums[i] + nums[j] == {target}. "
                "Front row = input array pillars. Back row = HashMap storing seen {value -> index}."
            ),
            state_summary=f"nums={nums}  target={target}  seen={{}}",
            complexity_hint="Time O(n) | Space O(n)",
            scene=_render_two_sum_scene(nums, target, seen, cur_idx=None, match_pair=None, max_val=max_val),
        )
    )

    for i, val in enumerate(nums):
        comp = target - val
        if comp in seen:
            j = seen[comp]
            steps.append(
                VizStep(
                    title=f"Step {i + 1}: Match Found! nums[{j}] + nums[{i}] = {comp} + {val} = {target}",
                    explanation=(
                        f"At index {i} (val={val}), complement is {target} - {val} = {comp}. "
                        f"HashMap already holds {comp} at index {j}! Return [{j}, {i}]."
                    ),
                    state_summary=f"i={i}  val={val}  need={comp}  FOUND idx={j} -> Answer=[{j}, {i}]",
                    complexity_hint="Early exit in O(1) lookup",
                    scene=_render_two_sum_scene(nums, target, seen, cur_idx=i, match_pair=(j, i), max_val=max_val),
                )
            )
            break

        steps.append(
            VizStep(
                title=f"Step {i + 1}: Inspect idx {i} (val={val}), need {comp}",
                explanation=(
                    f"Check if complement ({target} - {val} = {comp}) is in the HashMap behind. "
                    f"Not found yet, so store {val} -> idx {i} into the HashMap vault."
                ),
                state_summary=f"i={i}  val={val}  need={comp}  seen={ {**seen, val: i} }",
                complexity_hint="Each lookup & insert is O(1)",
                scene=_render_two_sum_scene(nums, target, {**seen, val: i}, cur_idx=i, match_pair=None, max_val=max_val),
            )
        )
        seen[val] = i

    cam = Camera(yaw=0.42, pitch=0.45, zoom=1.05, distance=14.0, target=Vec3(0.0, 1.3, 0.0))
    return steps, cam


def _render_two_sum_scene(
    nums: list[int],
    target: int,
    seen: dict[int, int],
    cur_idx: Optional[int],
    match_pair: Optional[tuple[int, int]],
    max_val: float,
) -> Scene3D:
    n = len(nums)
    boxes: list[Box3D] = []
    lines: list[Line3D] = []
    labels: list[Label3D] = []

    for i, val in enumerate(nums):
        x = _array_x(i, n, 1.45)
        h = _scale_height(val, max_val, 3.8)
        if match_pair and i in match_pair:
            col = PALETTE["success"]
            edge = PALETTE["gold"]
        elif cur_idx == i:
            col = PALETTE["warning"]
            edge = (255, 255, 255)
        else:
            col = PALETTE["primary"]
            edge = None

        boxes.append(
            Box3D(
                center=Vec3(x, h * 0.5, 1.6),
                size=Vec3(0.92, h, 0.92),
                color=col,
                label=f"[{i}]={val}",
                edge_highlight=edge,
            )
        )

    # HashMap entries in back row (z = -2.0)
    for k_idx, (m_val, m_orig_idx) in enumerate(seen.items()):
        x = _array_x(m_orig_idx, n, 1.45)
        is_matched = match_pair is not None and m_orig_idx == match_pair[0]
        boxes.append(
            Box3D(
                center=Vec3(x, 0.65, -2.0),
                size=Vec3(1.0, 1.3, 0.9),
                color=PALETTE["success"] if is_matched else PALETTE["secondary"],
                label=f"{m_val}->#{m_orig_idx}",
                edge_highlight=PALETTE["gold"] if is_matched else None,
            )
        )

    if match_pair is not None:
        j, i = match_pair
        x_j = _array_x(j, n, 1.45)
        x_i = _array_x(i, n, 1.45)
        lines.append(
            Line3D(
                start=Vec3(x_i, 3.0, 1.6),
                end=Vec3(x_j, 1.4, -2.0),
                color=PALETTE["gold"],
                arrow=True,
                label=f"{nums[i]}+{nums[j]}={target}",
            )
        )
    elif cur_idx is not None:
        cx = _array_x(cur_idx, n, 1.45)
        lines.append(
            Line3D(
                start=Vec3(cx, 1.5, 1.6),
                end=Vec3(cx, 1.35, -2.0),
                color=PALETTE["accent"],
                dashed=True,
                arrow=True,
                label="store",
            )
        )

    labels.append(Label3D(Vec3(0.0, 4.7, 1.6), f"Target = {target}", fg=PALETTE["gold"]))
    labels.append(Label3D(Vec3(0.0, 2.2, -2.4), "HashMap Vault", fg=PALETTE["secondary"]))
    return Scene3D(boxes=boxes, lines=lines, labels=labels, grid_extent=max(6, n))


# ---------------------------------------------------------------------------
# 2. Trapping Rain Water / Container With Most Water (3D Stone + Translucent Water!)
# ---------------------------------------------------------------------------
def _build_water_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    heights = [int(x) for x in parsed[0]] if parsed and isinstance(parsed[0], list) else [0, 1, 0, 2, 1, 0, 1, 3, 2, 1, 2, 1]
    heights = heights[:14]
    if "container" in problem.title_slug.lower():
        return _build_container_water_steps(heights)

    n = len(heights)
    max_h = max(heights, default=1)
    l, r = 0, n - 1
    l_max, r_max = 0, 0
    trapped = [0] * n
    total_water = 0
    steps: list[VizStep] = []

    steps.append(
        VizStep(
            title="Overview: 3D Elevation Terrain & Two-Pointer Water Trapping",
            explanation=(
                "Each stone pillar has height[i]. Water trapped above index i is bounded by the "
                "shorter of the tallest walls to its left and right: min(left_max, right_max) - height[i]."
            ),
            state_summary=f"heights={heights}  L=0  R={n-1}  total_water=0",
            complexity_hint="Two Pointers: Time O(n) | Space O(1)",
            scene=_render_rain_scene(heights, trapped, l, r, l_max, r_max, max_h),
        )
    )

    step_num = 1
    while l <= r:
        if heights[l] <= heights[r]:
            if heights[l] >= l_max:
                l_max = heights[l]
                msg = f"height[{l}]={heights[l]} sets new left_max={l_max} (no water trapped on peak)."
            else:
                add = l_max - heights[l]
                trapped[l] = add
                total_water += add
                msg = f"height[{l}]={heights[l]} < left_max={l_max} -> traps {add} unit(s) of water! Total={total_water}."
            steps.append(
                VizStep(
                    title=f"Step {step_num}: Move Left Pointer L={l} (left_max={l_max}, right_max={r_max})",
                    explanation=msg,
                    state_summary=f"L={l} R={r} | left_max={l_max} right_max={r_max} | water={total_water}",
                    complexity_hint="Process shorter side because opposite wall guarantees water level",
                    scene=_render_rain_scene(heights, list(trapped), l, r, l_max, r_max, max_h),
                )
            )
            l += 1
        else:
            if heights[r] >= r_max:
                r_max = heights[r]
                msg = f"height[{r}]={heights[r]} sets new right_max={r_max} (no water trapped on peak)."
            else:
                add = r_max - heights[r]
                trapped[r] = add
                total_water += add
                msg = f"height[{r}]={heights[r]} < right_max={r_max} -> traps {add} unit(s) of water! Total={total_water}."
            steps.append(
                VizStep(
                    title=f"Step {step_num}: Move Right Pointer R={r} (left_max={l_max}, right_max={r_max})",
                    explanation=msg,
                    state_summary=f"L={l} R={r} | left_max={l_max} right_max={r_max} | water={total_water}",
                    complexity_hint="Process shorter side because opposite wall guarantees water level",
                    scene=_render_rain_scene(heights, list(trapped), l, r, l_max, r_max, max_h),
                )
            )
            r -= 1
        step_num += 1

    cam = Camera(yaw=0.46, pitch=0.38, zoom=1.0, distance=16.5, target=Vec3(0.0, 1.8, 0.0))
    return steps, cam


def _render_rain_scene(
    heights: list[int],
    trapped: list[int],
    l: int,
    r: int,
    l_max: int,
    r_max: int,
    max_h: int,
) -> Scene3D:
    n = len(heights)
    scale_y = 4.2 / max(1, max_h)
    boxes: list[Box3D] = []
    labels: list[Label3D] = []

    for i, h_val in enumerate(heights):
        x = _array_x(i, n, 1.15)
        bh = h_val * scale_y
        if i == l:
            col = PALETTE["warning"]
            edge = (255, 255, 255)
        elif i == r:
            col = PALETTE["secondary"]
            edge = (255, 255, 255)
        else:
            col = PALETTE["stone"]
            edge = None

        if bh > 0.05:
            boxes.append(
                Box3D(
                    center=Vec3(x, bh * 0.5, 0.0),
                    size=Vec3(0.92, bh, 1.3),
                    color=col,
                    label=str(h_val) if trapped[i] == 0 else "",
                    edge_highlight=edge,
                )
            )
        else:
            boxes.append(
                Box3D(
                    center=Vec3(x, 0.08, 0.0),
                    size=Vec3(0.92, 0.16, 1.3),
                    color=PALETTE["muted"],
                    edge_highlight=edge,
                )
            )

        if trapped[i] > 0:
            wh = trapped[i] * scale_y
            boxes.append(
                Box3D(
                    center=Vec3(x, bh + wh * 0.5, 0.0),
                    size=Vec3(0.88, wh, 1.24),
                    color=PALETTE["water"],
                    alpha=0.58,
                    label=f"+{trapped[i]}",
                    label_color=(140, 240, 255),
                )
            )

    if 0 <= l < n:
        lx = _array_x(l, n, 1.15)
        labels.append(Label3D(Vec3(lx, -0.5, 1.1), f"L({l})", fg=PALETTE["warning"]))
    if 0 <= r < n:
        rx = _array_x(r, n, 1.15)
        labels.append(Label3D(Vec3(rx, -0.5, -1.1), f"R({r})", fg=PALETTE["secondary"]))

    labels.append(Label3D(Vec3(0.0, 5.0, 0.0), f"Total Water = {sum(trapped)}", fg=PALETTE["water"]))
    return Scene3D(boxes=boxes, labels=labels, grid_extent=max(7, n))


def _build_container_water_steps(heights: list[int]) -> tuple[list[VizStep], Camera]:
    n = len(heights)
    max_h = max(heights, default=1)
    scale_y = 4.2 / max(1, max_h)
    l, r = 0, n - 1
    best_area = 0
    best_pair = (l, r)
    steps: list[VizStep] = []

    while l < r:
        area = (r - l) * min(heights[l], heights[r])
        if area > best_area:
            best_area = area
            best_pair = (l, r)

        boxes: list[Box3D] = []
        for i, hv in enumerate(heights):
            x = _array_x(i, n, 1.2)
            bh = max(0.2, hv * scale_y)
            col = PALETTE["warning"] if i == l else (PALETTE["secondary"] if i == r else PALETTE["stone"])
            boxes.append(Box3D(Vec3(x, bh * 0.5, 0.0), Vec3(0.65, bh, 0.9), col, label=str(hv)))

        lx = _array_x(l, n, 1.2)
        rx = _array_x(r, n, 1.2)
        wh = min(heights[l], heights[r]) * scale_y
        boxes.append(
            Box3D(
                center=Vec3((lx + rx) * 0.5, wh * 0.5, 0.0),
                size=Vec3(max(0.4, rx - lx - 0.5), max(0.2, wh), 0.78),
                color=PALETTE["water"],
                alpha=0.50,
                label=f"area={area}",
                label_color=(160, 245, 255),
            )
        )
        steps.append(
            VizStep(
                title=f"Container [{l}, {r}]: width={r-l} x height={min(heights[l], heights[r])} = {area}",
                explanation=(
                    f"Best area so far = {best_area} at {best_pair}. "
                    + (f"Left wall ({heights[l]}) <= Right wall ({heights[r]}), so advance L."
                       if heights[l] <= heights[r]
                       else f"Right wall ({heights[r]}) < Left wall ({heights[l]}), so retreat R.")
                ),
                state_summary=f"L={l} R={r} | current_area={area} | best_area={best_area}",
                complexity_hint="Two Pointers: Time O(n) | Space O(1)",
                scene=Scene3D(boxes=boxes, grid_extent=max(6, n)),
            )
        )
        if heights[l] <= heights[r]:
            l += 1
        else:
            r -= 1

    return steps, Camera(yaw=0.42, pitch=0.35, zoom=1.0, distance=15.5, target=Vec3(0.0, 1.8, 0.0))


# ---------------------------------------------------------------------------
# 3. Binary Tree 3D Spatial Visualization (with BFS / Inversion animation)
# ---------------------------------------------------------------------------
def _build_tree_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    arr = parsed[0] if parsed and isinstance(parsed[0], list) else [4, 2, 7, 1, 3, 6, 9]
    arr = arr[:15]
    is_invert = "invert" in problem.title_slug.lower()

    # Build node positions in 3D: x by inorder-like spread, y by depth, subtle z depth per level
    nodes = _layout_tree_3d(arr)
    order = [idx for idx in range(len(arr)) if arr[idx] is not None]

    steps: list[VizStep] = []
    visited: set[int] = set()
    swapped: set[int] = set()
    cur_arr = list(arr)

    steps.append(
        VizStep(
            title="Overview: 3D Binary Tree Spatial Layout",
            explanation=(
                "Nodes are arranged in 3D space by tree depth (Y) and subtree spread (X/Z). "
                "Rotate the camera with arrow keys or a/d/w/s to inspect parent-child branches."
            ),
            state_summary=f"tree={arr}  nodes={len(order)}",
            complexity_hint="Tree Traversal: Time O(n) | Space O(h)",
            scene=_render_tree_scene(cur_arr, nodes, active=None, visited=visited),
        )
    )

    for step_idx, node_idx in enumerate(order):
        visited.add(node_idx)
        if is_invert:
            left_i, right_i = 2 * node_idx + 1, 2 * node_idx + 2
            l_val = cur_arr[left_i] if left_i < len(cur_arr) else None
            r_val = cur_arr[right_i] if right_i < len(cur_arr) else None
            if left_i < len(cur_arr) or right_i < len(cur_arr):
                _swap_subtrees(cur_arr, left_i, right_i)
                swapped.add(node_idx)
            expl = (
                f"Visiting node {cur_arr[node_idx]} (idx {node_idx}): "
                f"swapped left ({l_val}) <-> right ({r_val}) subtrees!"
            )
        else:
            expl = f"BFS level-order visit of node {cur_arr[node_idx]} at depth level {node_idx.bit_length() - 1 if node_idx else 0}."

        steps.append(
            VizStep(
                title=f"Step {step_idx + 1}: Visit Node {cur_arr[node_idx]}",
                explanation=expl,
                state_summary=f"visited={[cur_arr[i] for i in order[:step_idx + 1] if cur_arr[i] is not None]}",
                complexity_hint="Each node is visited once: O(n)",
                scene=_render_tree_scene(cur_arr, _layout_tree_3d(cur_arr), active=node_idx, visited=set(visited)),
            )
        )

    cam = Camera(yaw=0.35, pitch=0.30, zoom=1.0, distance=15.0, target=Vec3(0.0, 2.2, 0.0))
    return steps, cam


def _swap_subtrees(arr: list[Any], i: int, j: int) -> None:
    if i >= len(arr) and j >= len(arr):
        return
    while len(arr) <= max(i, j):
        arr.append(None)
    arr[i], arr[j] = arr[j], arr[i]
    # Recursively swap children so level-order array stays consistent
    if 2 * i + 1 < len(arr) or 2 * j + 1 < len(arr):
        _swap_subtrees(arr, 2 * i + 1, 2 * j + 1)
    if 2 * i + 2 < len(arr) or 2 * j + 2 < len(arr):
        _swap_subtrees(arr, 2 * i + 2, 2 * j + 2)


def _layout_tree_3d(arr: list[Any]) -> dict[int, Vec3]:
    pos: dict[int, Vec3] = {}
    if not arr:
        return pos
    max_depth = max(0, (len(arr)).bit_length() - 1)

    def place(idx: int, depth: int, x: float, spread: float) -> None:
        if idx >= len(arr) or arr[idx] is None:
            return
        y = (max_depth - depth) * 1.45 + 0.8
        z = (depth % 2) * 0.65 - 0.3
        pos[idx] = Vec3(x, y, z)
        place(2 * idx + 1, depth + 1, x - spread, spread * 0.52)
        place(2 * idx + 2, depth + 1, x + spread, spread * 0.52)

    place(0, 0, 0.0, 3.2)
    return pos


def _render_tree_scene(
    arr: list[Any],
    positions: dict[int, Vec3],
    active: Optional[int],
    visited: set[int],
) -> Scene3D:
    boxes: list[Box3D] = []
    lines: list[Line3D] = []

    for idx, p in positions.items():
        if idx == active:
            col = PALETTE["warning"]
            edge = (255, 255, 255)
        elif idx in visited:
            col = PALETTE["success"]
            edge = None
        else:
            col = PALETTE["primary"]
            edge = None
        boxes.append(
            Box3D(
                center=p,
                size=Vec3(0.85, 0.85, 0.85),
                color=col,
                label=str(arr[idx]),
                edge_highlight=edge,
            )
        )
        for child_idx in (2 * idx + 1, 2 * idx + 2):
            if child_idx in positions:
                lines.append(
                    Line3D(
                        start=p,
                        end=positions[child_idx],
                        color=PALETTE["accent"] if idx == active else PALETTE["stone"],
                    )
                )
    return Scene3D(boxes=boxes, lines=lines, grid_extent=7)


# ---------------------------------------------------------------------------
# 4. 2D Grid / Matrix / Number of Islands (3D Voxel Terrain)
# ---------------------------------------------------------------------------
def _build_grid_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    raw_grid = parsed[0] if parsed and isinstance(parsed[0], list) and parsed[0] and isinstance(parsed[0][0], list) else [
        ["1", "1", "1", "1", "0"],
        ["1", "1", "0", "1", "0"],
        ["1", "1", "0", "0", "0"],
        ["0", "0", "0", "0", "0"],
    ]
    rows = min(8, len(raw_grid))
    cols = min(8, len(raw_grid[0]))
    grid = [[str(raw_grid[r][c]) for c in range(cols)] for r in range(rows)]

    visited: set[tuple[int, int]] = set()
    islands = 0
    steps: list[VizStep] = [
        VizStep(
            title="Overview: 3D Voxel Grid Terrain",
            explanation=(
                "Green elevated cubes represent land ('1'); flat blue tiles represent water ('0'). "
                "When we encounter unvisited land, BFS/DFS flood-fills the entire connected island."
            ),
            state_summary=f"grid={rows}x{cols}  islands_found=0",
            complexity_hint="BFS/DFS Grid: Time O(R*C) | Space O(R*C)",
            scene=_render_grid_scene(grid, visited, frontier=set()),
        )
    ]

    for r in range(rows):
        for c in range(cols):
            if grid[r][c] in ("1", "True", "2") and (r, c) not in visited:
                islands += 1
                queue = [(r, c)]
                visited.add((r, c))
                frontier = {(r, c)}
                steps.append(
                    VizStep(
                        title=f"Island #{islands} Discovered at ({r}, {c})!",
                        explanation=f"Cell ({r}, {c}) is unvisited land. Start BFS flood-fill for Island #{islands}.",
                        state_summary=f"islands={islands}  frontier={sorted(frontier)}  visited={len(visited)}",
                        complexity_hint="Mark visited immediately to avoid revisiting cells",
                        scene=_render_grid_scene(grid, set(visited), frontier=set(frontier)),
                    )
                )
                while queue:
                    next_q: list[tuple[int, int]] = []
                    for cr, cc in queue:
                        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            nr, nc = cr + dr, cc + dc
                            if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in visited and grid[nr][nc] in ("1", "True", "2"):
                                visited.add((nr, nc))
                                next_q.append((nr, nc))
                    if next_q:
                        steps.append(
                            VizStep(
                                title=f"Flood-Fill Wave for Island #{islands} ({len(next_q)} neighbors)",
                                explanation=f"BFS expands to {len(next_q)} adjacent land voxel(s): {next_q[:4]}",
                                state_summary=f"islands={islands}  wave={len(next_q)}  total_visited={len(visited)}",
                                complexity_hint="4-directional neighbors explored level-by-level",
                                scene=_render_grid_scene(grid, set(visited), frontier=set(next_q)),
                            )
                        )
                    queue = next_q

    return steps, Camera(yaw=0.62, pitch=0.55, zoom=1.0, distance=15.0, target=Vec3(0.0, 0.8, 0.0))


def _render_grid_scene(grid: list[list[str]], visited: set[tuple[int, int]], frontier: set[tuple[int, int]]) -> Scene3D:
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    boxes: list[Box3D] = []
    for r in range(rows):
        for c in range(cols):
            x = (c - (cols - 1) * 0.5) * 1.15
            z = (r - (rows - 1) * 0.5) * 1.15
            val = grid[r][c]
            is_land = val not in ("0", "False", ".", "")
            if (r, c) in frontier:
                col = PALETTE["warning"]
                h = 1.45
                edge = (255, 255, 255)
            elif (r, c) in visited:
                col = PALETTE["visited"]
                h = 1.15
                edge = None
            elif is_land:
                col = PALETTE["land"]
                h = 1.15
                edge = None
            else:
                col = PALETTE["sea"]
                h = 0.22
                edge = None

            boxes.append(
                Box3D(
                    center=Vec3(x, h * 0.5, z),
                    size=Vec3(0.95, h, 0.95),
                    color=col,
                    label=val if rows <= 5 and cols <= 6 else "",
                    edge_highlight=edge,
                )
            )
    return Scene3D(boxes=boxes, grid_extent=max(6, max(rows, cols)))


# ---------------------------------------------------------------------------
# 5. Linked List Reversal / Traversal (3D Chained Node Capsules + Pointer Arrows)
# ---------------------------------------------------------------------------
def _build_linked_list_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    vals = parsed[0] if parsed and isinstance(parsed[0], list) else [1, 2, 3, 4, 5]
    vals = vals[:10]
    n = len(vals)
    steps: list[VizStep] = []

    # Step 0: initial links i -> i+1
    links = [i + 1 if i + 1 < n else None for i in range(n)]
    steps.append(
        VizStep(
            title="Overview: Singly Linked List Pointer Structure",
            explanation="Each 3D block is a ListNode pointing forward to node.next. We want to flip every arrow in-place.",
            state_summary=f"head -> {' -> '.join(str(v) for v in vals)} -> None",
            complexity_hint="In-Place Reversal: Time O(n) | Space O(1)",
            scene=_render_linked_list_scene(vals, links, prev_idx=None, curr_idx=0, next_idx=1 if n > 1 else None),
        )
    )

    prev_idx: Optional[int] = None
    curr_idx: Optional[int] = 0
    step_no = 1
    while curr_idx is not None:
        nxt = curr_idx + 1 if curr_idx + 1 < n else None
        links[curr_idx] = prev_idx
        steps.append(
            VizStep(
                title=f"Step {step_no}: Flip node[{curr_idx}] ({vals[curr_idx]}).next -> {vals[prev_idx] if prev_idx is not None else 'None'}",
                explanation=(
                    f"Save next={vals[nxt] if nxt is not None else 'None'}, then rewire curr.next = prev. "
                    f"Advance prev={vals[curr_idx]}, curr={vals[nxt] if nxt is not None else 'None'}."
                ),
                state_summary=f"prev={prev_idx}  curr={curr_idx}  next={nxt}",
                complexity_hint="Only 3 pointers (prev, curr, next) needed -> O(1) space",
                scene=_render_linked_list_scene(vals, list(links), prev_idx=prev_idx, curr_idx=curr_idx, next_idx=nxt),
            )
        )
        prev_idx = curr_idx
        curr_idx = nxt
        step_no += 1

    return steps, Camera(yaw=0.25, pitch=0.45, zoom=1.0, distance=14.5, target=Vec3(0.0, 1.0, 0.0))


def _render_linked_list_scene(
    vals: list[Any],
    links: list[Optional[int]],
    prev_idx: Optional[int],
    curr_idx: Optional[int],
    next_idx: Optional[int],
) -> Scene3D:
    n = len(vals)
    boxes: list[Box3D] = []
    lines: list[Line3D] = []
    labels: list[Label3D] = []

    for i, val in enumerate(vals):
        x = _array_x(i, n, 1.9)
        if i == curr_idx:
            col = PALETTE["warning"]
            edge = (255, 255, 255)
        elif i == prev_idx:
            col = PALETTE["success"]
            edge = None
        elif i == next_idx:
            col = PALETTE["accent"]
            edge = None
        else:
            col = PALETTE["primary"]
            edge = None

        boxes.append(
            Box3D(
                center=Vec3(x, 0.9, 0.0),
                size=Vec3(1.0, 1.0, 1.0),
                color=col,
                label=str(val),
                edge_highlight=edge,
            )
        )
        tgt = links[i]
        if tgt is not None:
            tx = _array_x(tgt, n, 1.9)
            z_off = 0.65 if tgt < i else -0.65
            lines.append(
                Line3D(
                    start=Vec3(x, 0.9, z_off * 0.4),
                    end=Vec3(tx, 0.9, z_off * 0.4),
                    color=PALETTE["gold"] if tgt < i else PALETTE["accent"],
                    arrow=True,
                )
            )

    if prev_idx is not None:
        labels.append(Label3D(Vec3(_array_x(prev_idx, n, 1.9), -0.4, 1.1), "prev", fg=PALETTE["success"]))
    if curr_idx is not None:
        labels.append(Label3D(Vec3(_array_x(curr_idx, n, 1.9), -0.4, -1.1), "curr", fg=PALETTE["warning"]))
    if next_idx is not None:
        labels.append(Label3D(Vec3(_array_x(next_idx, n, 1.9), 2.3, 0.0), "next", fg=PALETTE["accent"]))

    return Scene3D(boxes=boxes, lines=lines, labels=labels, grid_extent=max(7, n + 2))


# ---------------------------------------------------------------------------
# 6. Dynamic Programming (3D Staircase of DP States & Dependencies)
# ---------------------------------------------------------------------------
def _build_dp_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    coins = [int(x) for x in parsed[0]] if parsed and isinstance(parsed[0], list) else [1, 2, 5]
    amount = int(parsed[1]) if len(parsed) > 1 and isinstance(parsed[1], (int, float)) else 11
    amount = min(max(amount, 1), 12)

    INF = amount + 1
    dp = [INF] * (amount + 1)
    dp[0] = 0
    steps: list[VizStep] = [
        VizStep(
            title=f"Overview: Bottom-Up DP Table for coins={coins}, amount={amount}",
            explanation="dp[a] stores minimum coins to form amount a. Base case dp[0] = 0; others start at INF.",
            state_summary=f"dp[0]=0, dp[1..{amount}]=INF  coins={coins}",
            complexity_hint="Time O(amount * len(coins)) | Space O(amount)",
            scene=_render_dp_scene(dp, INF, cur_a=0, dep_a=None),
        )
    ]

    for a in range(1, amount + 1):
        best_dep: Optional[int] = None
        for c in coins:
            if a - c >= 0 and dp[a - c] + 1 < dp[a]:
                dp[a] = dp[a - c] + 1
                best_dep = a - c
        steps.append(
            VizStep(
                title=f"Step {a}: Compute dp[{a}] = {dp[a] if dp[a] < INF else 'INF'}",
                explanation=(
                    f"Using coin {a - best_dep}: dp[{a}] = 1 + dp[{best_dep}] = {dp[a]}."
                    if best_dep is not None
                    else f"No valid coin reaches amount {a} yet."
                ),
                state_summary=f"dp[{a}]={dp[a] if dp[a] < INF else 'INF'}  table={[x if x < INF else '∞' for x in dp]}",
                complexity_hint="Optimal substructure: reuse smaller subproblem dp[a - coin]",
                scene=_render_dp_scene(list(dp), INF, cur_a=a, dep_a=best_dep),
            )
        )

    return steps, Camera(yaw=0.45, pitch=0.42, zoom=1.0, distance=15.5, target=Vec3(0.0, 1.5, 0.0))


def _render_dp_scene(dp: list[int], inf_val: int, cur_a: int, dep_a: Optional[int]) -> Scene3D:
    n = len(dp)
    max_v = max((x for x in dp if x < inf_val), default=1)
    boxes: list[Box3D] = []
    lines: list[Line3D] = []

    for i, val in enumerate(dp):
        x = _array_x(i, n, 1.15)
        is_inf = val >= inf_val
        h = 0.25 if is_inf else max(0.45, (val / max(1, max_v)) * 3.5)
        if i == cur_a:
            col = PALETTE["warning"]
            edge = (255, 255, 255)
        elif dep_a is not None and i == dep_a:
            col = PALETTE["success"]
            edge = PALETTE["gold"]
        elif is_inf:
            col = PALETTE["muted"]
            edge = None
        else:
            col = PALETTE["primary"]
            edge = None

        boxes.append(
            Box3D(
                center=Vec3(x, h * 0.5, 0.0),
                size=Vec3(0.88, h, 0.9),
                color=col,
                label=f"{i}:{'∞' if is_inf else val}",
                edge_highlight=edge,
            )
        )

    if dep_a is not None:
        x1 = _array_x(dep_a, n, 1.15)
        x2 = _array_x(cur_a, n, 1.15)
        lines.append(
            Line3D(
                start=Vec3(x1, 2.2, 0.8),
                end=Vec3(x2, 2.2, 0.8),
                color=PALETTE["gold"],
                arrow=True,
                label=f"+1 coin",
            )
        )

    return Scene3D(boxes=boxes, lines=lines, grid_extent=max(7, n))


# ---------------------------------------------------------------------------
# 7. Binary Search (3D Sorted Pillars + Shrinking [L .. mid .. R] Spotlight)
# ---------------------------------------------------------------------------
def _build_binary_search_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    nums = [int(x) for x in parsed[0]] if parsed and isinstance(parsed[0], list) else [-1, 0, 3, 5, 9, 12]
    target = int(parsed[1]) if len(parsed) > 1 and isinstance(parsed[1], (int, float)) else 9
    nums = nums[:14]
    n = len(nums)
    min_v = min(nums, default=0)
    shift = -min_v + 1 if min_v <= 0 else 0
    max_v = max((x + shift for x in nums), default=1)

    l, r = 0, n - 1
    steps: list[VizStep] = []
    step_no = 1
    while l <= r:
        mid = (l + r) // 2
        found = nums[mid] == target
        boxes: list[Box3D] = []
        for i, v in enumerate(nums):
            x = _array_x(i, n, 1.3)
            h = _scale_height(v + shift, max_v, 3.8)
            if i == mid:
                col = PALETTE["success"] if found else PALETTE["warning"]
                edge = (255, 255, 255)
            elif l <= i <= r:
                col = PALETTE["primary"]
                edge = None
            else:
                col = PALETTE["muted"]
                edge = None
            boxes.append(Box3D(Vec3(x, h * 0.5, 0.0), Vec3(0.9, h, 0.9), col, label=str(v), edge_highlight=edge))

        labels = [
            Label3D(Vec3(_array_x(l, n, 1.3), -0.45, 1.0), f"L={l}", fg=PALETTE["accent"]),
            Label3D(Vec3(_array_x(mid, n, 1.3), 4.4, 0.0), f"mid={mid}", fg=PALETTE["warning"]),
            Label3D(Vec3(_array_x(r, n, 1.3), -0.45, -1.0), f"R={r}", fg=PALETTE["secondary"]),
        ]
        if found:
            expl = f"nums[{mid}] == {target}! Target found at index {mid}."
        elif nums[mid] < target:
            expl = f"nums[{mid}]={nums[mid]} < target={target}: discard left half, move L = {mid + 1}."
        else:
            expl = f"nums[{mid}]={nums[mid]} > target={target}: discard right half, move R = {mid - 1}."

        steps.append(
            VizStep(
                title=f"Step {step_no}: Search [{l}..{r}], mid={mid} (val={nums[mid]})",
                explanation=expl,
                state_summary=f"L={l} mid={mid} R={r} | target={target}",
                complexity_hint="Search space halves each step -> O(log n)",
                scene=Scene3D(boxes=boxes, labels=labels, grid_extent=max(6, n)),
            )
        )
        if found:
            break
        if nums[mid] < target:
            l = mid + 1
        else:
            r = mid - 1
        step_no += 1

    return steps, Camera(yaw=0.38, pitch=0.42, zoom=1.0, distance=14.5, target=Vec3(0.0, 1.5, 0.0))


# ---------------------------------------------------------------------------
# 8. Two Pointers / Sliding Window Generic Array
# ---------------------------------------------------------------------------
def _build_two_pointers_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    nums = [float(x) for x in parsed[0]] if parsed and isinstance(parsed[0], list) else [1, 4, 2, 10, 23, 3, 1, 0, 20]
    nums = nums[:12]
    n = len(nums)
    max_v = max((abs(x) for x in nums), default=1)
    k = min(3, max(1, n // 2))

    steps: list[VizStep] = []
    for start in range(max(1, n - k + 1)):
        end = start + k - 1
        win_sum = sum(nums[start : end + 1])
        boxes: list[Box3D] = []
        for i, v in enumerate(nums):
            x = _array_x(i, n, 1.3)
            h = _scale_height(v, max_v, 3.6)
            in_win = start <= i <= end
            boxes.append(
                Box3D(
                    Vec3(x, h * 0.5, 0.0),
                    Vec3(0.88, h, 0.88),
                    PALETTE["warning"] if in_win else PALETTE["primary"],
                    label=f"{int(v) if v == int(v) else v}",
                    edge_highlight=(255, 255, 255) if in_win else None,
                )
            )
        wx_l = _array_x(start, n, 1.3)
        wx_r = _array_x(end, n, 1.3)
        boxes.append(
            Box3D(
                Vec3((wx_l + wx_r) * 0.5, 1.8, 0.0),
                size=Vec3((wx_r - wx_l) + 1.15, 3.8, 1.25),
                color=PALETTE["accent"],
                alpha=0.25,
                label=f"win=[{start}..{end}] sum={int(win_sum) if win_sum == int(win_sum) else win_sum}",
            )
        )
        steps.append(
            VizStep(
                title=f"Window [{start}..{end}] -> sum = {int(win_sum) if win_sum == int(win_sum) else win_sum}",
                explanation=f"Sliding window spans indices {start} through {end}; drop left element, add incoming right element.",
                state_summary=f"L={start}  R={end}  window={nums[start:end+1]}",
                complexity_hint="Sliding Window: each element enters & leaves once -> O(n)",
                scene=Scene3D(boxes=boxes, grid_extent=max(6, n)),
            )
        )
    return steps, Camera(yaw=0.4, pitch=0.4, zoom=1.0, distance=15.0, target=Vec3(0.0, 1.5, 0.0))


# ---------------------------------------------------------------------------
# 9. Intervals (3D Z-Lanes Showing Overlaps & Merged Blocks)
# ---------------------------------------------------------------------------
def _build_intervals_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    raw = parsed[0] if parsed and isinstance(parsed[0], list) else [[1, 3], [2, 6], [8, 10], [15, 18]]
    intervals = sorted([[int(a), int(b)] for a, b in raw[:10]], key=lambda x: x[0])
    max_coord = max((b for _, b in intervals), default=10)
    scale_x = 10.0 / max(1, max_coord)

    merged: list[list[int]] = []
    steps: list[VizStep] = []

    for idx, iv in enumerate(intervals):
        if not merged or merged[-1][1] < iv[0]:
            merged.append(list(iv))
            action = f"Interval {iv} does not overlap -> append as new interval."
        else:
            prev = list(merged[-1])
            merged[-1][1] = max(merged[-1][1], iv[1])
            action = f"Interval {iv} overlaps {prev} -> merge into {merged[-1]}!"

        boxes: list[Box3D] = []
        # Input intervals on front Z lane
        for j, (s, e) in enumerate(intervals):
            cx = ((s + e) * 0.5 - max_coord * 0.5) * scale_x
            w = max(0.45, (e - s) * scale_x)
            boxes.append(
                Box3D(
                    Vec3(cx, 0.45 + j * 0.45, 1.3),
                    Vec3(w, 0.36, 0.75),
                    PALETTE["warning"] if j == idx else PALETTE["primary"],
                    label=f"[{s},{e}]",
                )
            )
        # Merged intervals on back Z lane
        for j, (s, e) in enumerate(merged):
            cx = ((s + e) * 0.5 - max_coord * 0.5) * scale_x
            w = max(0.45, (e - s) * scale_x)
            boxes.append(
                Box3D(
                    Vec3(cx, 0.6 + j * 0.5, -1.5),
                    Vec3(w, 0.45, 0.9),
                    PALETTE["success"],
                    label=f"[{s},{e}]",
                    edge_highlight=PALETTE["gold"],
                )
            )
        steps.append(
            VizStep(
                title=f"Step {idx + 1}: Process Interval {iv}",
                explanation=action,
                state_summary=f"merged={merged}",
                complexity_hint="Sort O(n log n) + single linear merge O(n)",
                scene=Scene3D(boxes=boxes, grid_extent=7),
            )
        )
    return steps, Camera(yaw=0.36, pitch=0.52, zoom=1.0, distance=15.0, target=Vec3(0.0, 1.3, 0.0))


# ---------------------------------------------------------------------------
# 10. Generic String / Array Fallback Visualizer (works for ANY LeetCode problem!)
# ---------------------------------------------------------------------------
def _build_string_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    s = str(parsed[0]) if parsed else "abcabcbb"
    if not s:
        s = '""'
    s = s[:14]
    n = len(s)
    steps: list[VizStep] = []
    for focus in range(max(1, min(n, 8))):
        boxes = []
        for i, ch in enumerate(s):
            x = _array_x(i, n, 1.1)
            h = 1.6 if i == focus else 0.95
            boxes.append(
                Box3D(
                    Vec3(x, h * 0.5, 0.0),
                    Vec3(0.85, h, 0.85),
                    PALETTE["warning"] if i == focus else PALETTE["primary"],
                    label=f"'{ch}'",
                    edge_highlight=(255, 255, 255) if i == focus else None,
                )
            )
        steps.append(
            VizStep(
                title=f"Inspect String Index {focus}: '{s[focus]}'",
                explanation=f"Tags: {', '.join(problem.topic_tags) or 'string'}. Cursor at index {focus} ('{s[focus]}').",
                state_summary=f"s=\"{s}\"  i={focus}  char='{s[focus]}'",
                complexity_hint="Use hash map / two pointers to track character window",
                scene=Scene3D(boxes=boxes, grid_extent=max(6, n)),
            )
        )
    return steps, Camera(yaw=0.38, pitch=0.44, zoom=1.0, distance=14.0, target=Vec3(0.0, 1.0, 0.0))


def _build_array_steps(problem: ProblemDetail, parsed: list[Any]) -> tuple[list[VizStep], Camera]:
    raw_arr = parsed[0] if parsed and isinstance(parsed[0], list) and parsed[0] else (parsed if parsed and not isinstance(parsed[0], list) else [3, 1, 4, 1, 5, 9])
    arr = raw_arr if raw_arr else [0]
    nums = [float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else (idx + 1) for idx, x in enumerate(arr[:12])]
    n = len(nums)
    max_v = max((abs(x) for x in nums), default=1)
    steps: list[VizStep] = []
    for focus in range(max(1, min(n, 6))):
        boxes = []
        for i, v in enumerate(nums):
            x = _array_x(i, n, 1.3)
            h = _scale_height(v, max_v, 3.6)
            boxes.append(
                Box3D(
                    Vec3(x, h * 0.5, 0.0),
                    Vec3(0.9, h, 0.9),
                    PALETTE["warning"] if i == focus else PALETTE["primary"],
                    label=str(arr[i]),
                    edge_highlight=(255, 255, 255) if i == focus else None,
                )
            )
        steps.append(
            VizStep(
                title=f"Explore Element [{focus}] = {arr[focus]}",
                explanation=f"Topics: {', '.join(problem.topic_tags) or 'array'}. Inspecting index {focus}.",
                state_summary=f"input={arr[:12]}  extra={parsed[1:] if len(parsed) > 1 else []}",
                complexity_hint="Rotate 3D view with arrows / a,d,w,s; press n/p to step",
                scene=Scene3D(boxes=boxes, grid_extent=max(6, n)),
            )
        )
    return steps, Camera(yaw=0.45, pitch=0.42, zoom=1.0, distance=14.5, target=Vec3(0.0, 1.3, 0.0))


# ---------------------------------------------------------------------------
# Interactive Terminal Loop & Snapshot Renderer
# ---------------------------------------------------------------------------
def _render_problem_hud(plan: VizPlan, cols: int) -> list[str]:
    """Render a compact, readable Problem Statement & Example box inside the visualizer."""
    lines: list[str] = []
    if plan.problem_statement:
        wrapped = textwrap.wrap(plan.problem_statement, width=max(24, cols - 4))[:3]
        for wline in wrapped:
            lines.append(bg_fg((20, 25, 38), DC["white"], f" {wline}".ljust(cols)))
    if plan.example_io:
        ex_line = f" {plan.example_io}"[:cols].ljust(cols)
        lines.append(bg_fg((22, 32, 48), DC["cyan"], ex_line))
    if lines:
        lines.append(fg(DC["dim"], "─" * cols))
    return lines


def _render_problem_guide_col(plan: VizPlan, width: int, height: int) -> list[str]:
    """Render wrapped Problem Statement, Examples, Constraints, and Hints into a left panel."""
    bg = "\x1b[48;2;18;23;35m"
    inner_w = max(18, width - 2)
    styled_lines: list[str] = []

    for raw in plan.problem_guide_lines:
        if raw.startswith("[SECTION]"):
            title = raw[len("[SECTION]") :]
            styled_lines.append(bg + pad_ansi(fg(DC["gold"], f" {title}", bold=True), width) + "\x1b[0m")
        elif raw.startswith("[TITLE]"):
            title = raw[len("[TITLE]") :]
            styled_lines.append(bg + pad_ansi(fg(DC["cyan"], f" {title}", bold=True), width) + "\x1b[0m")
        elif not raw:
            styled_lines.append(bg + (" " * width) + "\x1b[0m")
        else:
            for wln in textwrap.wrap(raw, width=inner_w) or [""]:
                color = DC["cyan"] if wln.lstrip().startswith(("In:", "Out:")) else DC["white"]
                styled_lines.append(bg + pad_ansi(fg(color, f" {wln}"), width) + "\x1b[0m")

    out = styled_lines[:height]
    empty = bg + (" " * width) + "\x1b[0m"
    while len(out) < height:
        out.append(empty)
    return out


def render_frame_text(
    plan: VizPlan,
    step_idx: int,
    cam: Camera,
    cols: int,
    rows: int,
    show_help: bool = False,
    style: str = "diagram",
    show_problem: bool = True,
) -> str:
    """Render Problem Statement + 3D Visualization / User Trace + Explanation HUD."""
    step = plan.steps[step_idx]
    base_mode = plan.mode.split(":")[0]

    header = (
        f" effective-code | {plan.problem_title} [{plan.difficulty}] "
        f"| Step {step_idx + 1}/{len(plan.steps)} | {plan.mode} "
    )
    header_ansi = f"\x1b[1;97;48;2;28;42;78m{header[:cols].ljust(cols)}\x1b[0m"

    step_bar = f" {step.title}  ({step.complexity_hint})"[:cols].ljust(cols)
    step_ansi = f"\x1b[1;38;2;255;210;75;48;2;20;24;36m{step_bar}\x1b[0m"

    expl_line = f" {step.explanation}"[:cols].ljust(cols)
    expl_ansi = f"\x1b[38;2;225;232;245;48;2;16;20;30m{expl_line}\x1b[0m"

    state_line = f" State: {step.state_summary}"[:cols].ljust(cols)
    state_ansi = f"\x1b[38;2;130;220;255;48;2;16;20;30m{state_line}\x1b[0m"

    if show_help:
        controls = " [n/p] Step  [m] Trace/Story/Algo  [3] Crisp/Orbit3D  [b] Problem  [t] Testcase  [Space] Play  [q] Quit "
    elif style == "canvas3d":
        controls = " [←→↑↓/wasd] Orbit 3D  [+/-] Zoom  [n/p] Step  [m] Mode  [3] Crisp View  [b] Problem  [q] Quit "
    else:
        controls = " [n/p] Step  [m] Trace/Story/Algo  [3] Orbit-3D  [b] Problem  [t] Case  [Space] Play  [q] Quit "
    ctrl_ansi = f"\x1b[38;2;180;190;210;48;2;24;30;44m{controls[:cols].ljust(cols)}\x1b[0m"

    two_col = show_problem and cols >= 96 and bool(plan.problem_guide_lines)
    prob_lines = [] if (two_col or not show_problem) else _render_problem_hud(plan, cols)
    body_rows = max(8, rows - 3 - len(prob_lines))

    right_cols = cols
    left_col_lines: list[str] = []
    if two_col:
        left_w = max(34, min(46, int(cols * 0.38)))
        right_cols = max(30, cols - left_w - 1)
        left_col_lines = _render_problem_guide_col(plan, left_w, body_rows)

    if style == "canvas3d" and not step.diagram_lines:
        renderer = Renderer3D(right_cols, body_rows)
        right_lines = renderer.render(step.scene, cam)
    else:
        raw_diag = list(_scene_to_crisp_lines(step, base_mode, right_cols))
        legend = [
            ("Active / Pointer", DC["gold"]),
            ("Match / Output", DC["green"]),
            ("Default", DC["blue"]),
        ]
        if base_mode == "water":
            legend = [("Wall", DC["stone"]), ("Trapped Water", DC["cyan"]), ("Pointer", DC["gold"])]
        elif base_mode == "two-sum":
            legend = [("Inspecting", DC["gold"]), ("Match", DC["green"]), ("HashMap", DC["purple"])]
        raw_diag.append("")
        raw_diag.extend(
            render_explanation_card(
                step.title,
                step.explanation,
                complexity_hint=step.complexity_hint,
                legend_items=legend,
                max_width=right_cols,
            )
        )
        bg_row = "\x1b[48;2;14;17;25m"
        padded_diag = [bg_row + pad_ansi(ln, right_cols) + "\x1b[0m" for ln in raw_diag[:body_rows]]
        top_pad = max(0, (body_rows - len(padded_diag)) // 4)
        empty_row = bg_row + (" " * right_cols) + "\x1b[0m"
        right_lines = ([empty_row] * top_pad) + padded_diag
        while len(right_lines) < body_rows:
            right_lines.append(empty_row)

    if two_col:
        sep = fg(DC["dim"], "│")
        body_lines = [f"{left_col_lines[i]}{sep}{right_lines[i]}" for i in range(body_rows)]
    else:
        body_lines = right_lines

    return "\n".join([header_ansi, *prob_lines, *body_lines, state_ansi, ctrl_ansi])


def render_snapshot(
    problem: ProblemDetail,
    *,
    step_index: int = 0,
    testcase_index: int = 0,
    custom_input: Optional[str] = None,
    mode: str = "auto",
    view: str = "all",
    solution_file: Optional[Path] = None,
    style: str = "diagram",
    cols: Optional[int] = None,
    rows: Optional[int] = None,
) -> str:
    """Render a single non-interactive 3D frame (for --snapshot or tests)."""
    term = shutil.get_terminal_size((100, 32))
    c = cols or term.columns
    r = rows or term.lines
    plan = build_viz_plan(
        problem,
        testcase_index=testcase_index,
        custom_input=custom_input,
        mode=mode,
        view=view,
        solution_file=solution_file,
    )
    idx = max(0, min(step_index, len(plan.steps) - 1))
    return render_frame_text(plan, idx, plan.default_camera, c, r, style=style)


def run_interactive_visualizer(
    problem: ProblemDetail,
    *,
    testcase_index: int = 0,
    custom_input: Optional[str] = None,
    mode: str = "auto",
    view: str = "all",
    solution_file: Optional[Path] = None,
    initial_projection: str = "perspective",
) -> None:
    """Launch the interactive 3D terminal visualizer TUI with live file-save reload."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print(
            render_snapshot(
                problem,
                testcase_index=testcase_index,
                custom_input=custom_input,
                mode=mode,
                view=view,
                solution_file=solution_file,
            )
        )
        return

    tc_idx = testcase_index
    cur_view = view
    cur_style = "diagram"
    show_problem = True
    plan = build_viz_plan(
        problem,
        testcase_index=tc_idx,
        custom_input=custom_input,
        mode=mode,
        view=cur_view,
        solution_file=solution_file,
    )
    cam = Camera(
        yaw=plan.default_camera.yaw,
        pitch=plan.default_camera.pitch,
        zoom=plan.default_camera.zoom,
        distance=plan.default_camera.distance,
        mode=initial_projection if initial_projection in ("perspective", "isometric") else plan.default_camera.mode,
        target=plan.default_camera.target,
    )
    step_idx = 0
    playing = False
    show_help = False
    last_tick = time.monotonic()
    last_mtime: Optional[float] = None
    if solution_file and solution_file.exists():
        last_mtime = solution_file.stat().st_mtime

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    sys.stdout.write("\x1b[?1049h\x1b[?25l")
    sys.stdout.flush()

    try:
        tty.setraw(fd)
        dirty = True
        while True:
            now = time.monotonic()
            # Auto-reload user code trace when file is saved in Vim/Neovim
            if solution_file and solution_file.exists():
                try:
                    mtime = solution_file.stat().st_mtime
                    if last_mtime is not None and mtime != last_mtime:
                        last_mtime = mtime
                        plan = build_viz_plan(
                            problem,
                            testcase_index=tc_idx,
                            custom_input=custom_input,
                            mode=mode,
                            view=cur_view,
                            solution_file=solution_file,
                        )
                        # Jump to first error step if present, else keep within bounds
                        err_step = next((i for i, s in enumerate(plan.steps) if "❌" in s.explanation), None)
                        step_idx = err_step if err_step is not None else min(step_idx, len(plan.steps) - 1)
                        dirty = True
                except OSError:
                    pass

            if playing and now - last_tick >= 1.1:
                step_idx = (step_idx + 1) % len(plan.steps)
                last_tick = now
                dirty = True

            if dirty:
                term = shutil.get_terminal_size((100, 32))
                frame = render_frame_text(
                    plan,
                    step_idx,
                    cam,
                    term.columns,
                    term.lines,
                    show_help=show_help,
                    style=cur_style,
                    show_problem=show_problem,
                )
                sys.stdout.write("\x1b[H" + frame.replace("\n", "\r\n"))
                sys.stdout.flush()
                dirty = False

            rlist, _, _ = select.select([fd], [], [], 0.12)
            if not rlist:
                continue

            ch = os.read(fd, 1)
            if not ch:
                continue
            key = ch.decode("utf-8", errors="ignore")

            # Parse escape sequences for arrow keys
            if key == "\x1b":
                r2, _, _ = select.select([fd], [], [], 0.02)
                if r2:
                    seq = os.read(fd, 2).decode("utf-8", errors="ignore")
                    if seq == "[A":
                        cam.pitch = min(1.35, cam.pitch + 0.09)
                        dirty = True
                    elif seq == "[B":
                        cam.pitch = max(-1.15, cam.pitch - 0.09)
                        dirty = True
                    elif seq == "[C":
                        cam.yaw += 0.12
                        dirty = True
                    elif seq == "[D":
                        cam.yaw -= 0.12
                        dirty = True
                    continue
                else:
                    break

            if key in ("q", "Q", "\x03"):
                break
            elif key in ("a", "A"):
                cam.yaw -= 0.12
            elif key in ("d", "D"):
                cam.yaw += 0.12
            elif key in ("w", "W"):
                cam.pitch = min(1.35, cam.pitch + 0.09)
            elif key in ("s", "S"):
                cam.pitch = max(-1.15, cam.pitch - 0.09)
            elif key in ("+", "="):
                cam.zoom = min(2.6, cam.zoom * 1.12)
            elif key in ("-", "_"):
                cam.zoom = max(0.45, cam.zoom / 1.12)
            elif key in ("n", "N", "l", "\r", "\n"):
                step_idx = (step_idx + 1) % len(plan.steps)
            elif key in ("p", "P", "h"):
                step_idx = (step_idx - 1) % len(plan.steps)
            elif key == " ":
                playing = not playing
                last_tick = time.monotonic()
            elif key in ("v", "V"):
                cam.mode = "isometric" if cam.mode == "perspective" else "perspective"
            elif key == "3":
                cur_style = "canvas3d" if cur_style == "diagram" else "diagram"
            elif key in ("b", "B"):
                show_problem = not show_problem
            elif key in ("r", "R"):
                cam.yaw = plan.default_camera.yaw
                cam.pitch = plan.default_camera.pitch
                cam.zoom = plan.default_camera.zoom
            elif key in ("t", "T") and custom_input is None and problem.example_testcases:
                tc_idx = (tc_idx + 1) % len(problem.example_testcases)
                plan = build_viz_plan(
                    problem,
                    testcase_index=tc_idx,
                    mode=mode,
                    view=cur_view,
                    solution_file=solution_file,
                )
                step_idx = 0
            elif key in ("m", "M"):
                order = ("all", "trace", "problem", "algorithm") if solution_file else ("all", "problem", "algorithm")
                cur_view = order[(order.index(cur_view) + 1) % len(order)] if cur_view in order else "all"
                plan = build_viz_plan(
                    problem,
                    testcase_index=tc_idx,
                    custom_input=custom_input,
                    mode=mode,
                    view=cur_view,
                    solution_file=solution_file,
                )
                step_idx = 0
            elif key == "?":
                show_help = not show_help
            dirty = True
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()

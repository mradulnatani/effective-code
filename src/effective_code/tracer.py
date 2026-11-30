"""Safe line-by-line Python execution tracer for LeetCode user solutions."""

from __future__ import annotations

import bisect
import collections
from collections import Counter, defaultdict, deque
import copy
from dataclasses import dataclass, field
import functools
import heapq
import io
import itertools
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

from .leetcode_api import ProblemDetail, parse_problem_html
from .workspace import read_solution_file


class ListNode:
    def __init__(self, val: Any = 0, next: Optional[ListNode] = None) -> None:
        self.val = val
        self.next = next


class TreeNode:
    def __init__(self, val: Any = 0, left: Optional[TreeNode] = None, right: Optional[TreeNode] = None) -> None:
        self.val = val
        self.left = left
        self.right = right


def build_linked_list(vals: list[Any]) -> Optional[ListNode]:
    dummy = ListNode(0)
    cur = dummy
    for v in vals:
        cur.next = ListNode(v)
        cur = cur.next
    return dummy.next


def serialize_linked_list(head: Optional[ListNode], limit: int = 16) -> tuple[list[Any], dict[int, int]]:
    """Return (values_list, {id(node): index}) while guarding against cycles."""
    vals: list[Any] = []
    id_to_idx: dict[int, int] = {}
    cur = head
    idx = 0
    while cur is not None and idx < limit:
        nid = id(cur)
        if nid in id_to_idx:
            break
        id_to_idx[nid] = idx
        vals.append(cur.val)
        cur = cur.next
        idx += 1
    return vals, id_to_idx


def build_binary_tree(level_vals: list[Any]) -> Optional[TreeNode]:
    if not level_vals or level_vals[0] is None:
        return None
    root = TreeNode(level_vals[0])
    q: deque[TreeNode] = deque([root])
    i = 1
    while q and i < len(level_vals):
        node = q.popleft()
        if i < len(level_vals) and level_vals[i] is not None:
            node.left = TreeNode(level_vals[i])
            q.append(node.left)
        i += 1
        if i < len(level_vals) and level_vals[i] is not None:
            node.right = TreeNode(level_vals[i])
            q.append(node.right)
        i += 1
    return root


def serialize_binary_tree(root: Optional[TreeNode], max_nodes: int = 15) -> tuple[list[Any], dict[int, int]]:
    if root is None:
        return [], {}
    out: list[Any] = []
    id_to_idx: dict[int, int] = {}
    q: deque[Optional[TreeNode]] = deque([root])
    while q and len(out) < max_nodes:
        node = q.popleft()
        idx = len(out)
        if node is None:
            out.append(None)
        else:
            out.append(node.val)
            id_to_idx[id(node)] = idx
            q.append(node.left)
            q.append(node.right)
    while out and out[-1] is None:
        out.pop()
    return out, id_to_idx


@dataclass
class TraceEvent:
    step_no: int
    line_no: int
    source_line: str
    locals_data: dict[str, Any]
    node_pointers: dict[str, str] = field(default_factory=dict)
    stdout: str = ""
    error: str = ""


@dataclass
class TraceResult:
    code_lines: list[str]
    events: list[TraceEvent] = field(default_factory=list)
    actual_output: Any = None
    expected_output: Any = None
    has_expected: bool = False
    is_correct: Optional[bool] = None
    error_message: str = ""
    incomplete_solution: bool = False


def _snapshot_value(val: Any) -> Any:
    if isinstance(val, (int, float, bool, str)) or val is None:
        return val
    if isinstance(val, list):
        return [_snapshot_value(x) for x in val[:20]]
    if isinstance(val, tuple):
        return [_snapshot_value(x) for x in val[:20]]
    if isinstance(val, set):
        return sorted((_snapshot_value(x) for x in list(val)[:12]), key=str)
    if isinstance(val, dict):
        return {str(k): _snapshot_value(v) for k, v in list(val.items())[:16]}
    if isinstance(val, ListNode):
        vals, _ = serialize_linked_list(val)
        return {"__type__": "ListNode", "values": vals}
    if isinstance(val, TreeNode):
        vals, _ = serialize_binary_tree(val)
        return {"__type__": "TreeNode", "values": vals}
    return repr(val)[:60]


def _extract_expected_output(problem: ProblemDetail, testcase_index: int) -> tuple[bool, Any]:
    parsed = parse_problem_html(problem.content_html)
    if not parsed.examples:
        return False, None
    idx = testcase_index % len(parsed.examples)
    raw_out = (parsed.examples[idx].get("output") or "").strip()
    if not raw_out:
        return False, None
    from .dsa_visualizer import parse_testcase_values

    vals = parse_testcase_values(raw_out)
    if not vals:
        return False, None
    return True, vals[0]


def trace_python_solution(
    file_path: Path,
    problem: ProblemDetail,
    parsed_inputs: list[Any],
    *,
    testcase_index: int = 0,
    max_steps: int = 160,
) -> TraceResult:
    """Execute user's Python solution with sys.settrace and capture step-by-step DS states."""
    _, code = read_solution_file(file_path)
    code_lines = code.splitlines()
    has_exp, exp_out = _extract_expected_output(problem, testcase_index)

    # Check syntax first
    filename_tag = "<user_solution>"
    try:
        compiled = compile(code, filename_tag, "exec")
    except SyntaxError as exc:
        err_line = exc.lineno or 1
        msg = f"SyntaxError (line {err_line}): {exc.msg}"
        return TraceResult(
            code_lines=code_lines or [""],
            events=[TraceEvent(1, err_line, code_lines[err_line - 1] if 0 < err_line <= len(code_lines) else "", {}, error=msg)],
            expected_output=exp_out,
            has_expected=has_exp,
            is_correct=False,
            error_message=msg,
        )

    ns: dict[str, Any] = {
        "__name__": "__ecode_trace__",
        "List": List,
        "Dict": Dict,
        "Set": Set,
        "Tuple": Tuple,
        "Optional": Optional,
        "collections": collections,
        "deque": deque,
        "defaultdict": defaultdict,
        "Counter": Counter,
        "heapq": heapq,
        "bisect": bisect,
        "math": math,
        "itertools": itertools,
        "functools": functools,
        "ListNode": ListNode,
        "TreeNode": TreeNode,
    }

    try:
        exec(compiled, ns)
    except Exception as exc:
        msg = f"{type(exc).__name__}: {exc}"
        return TraceResult(
            code_lines=code_lines or [""],
            events=[TraceEvent(1, 1, code_lines[0] if code_lines else "", {}, error=msg)],
            expected_output=exp_out,
            has_expected=has_exp,
            is_correct=False,
            error_message=msg,
        )

    sol_cls = ns.get("Solution")
    if sol_cls is None:
        return TraceResult(
            code_lines=code_lines or [""],
            error_message="No `class Solution` found yet. Write your solution inside `class Solution:`.",
            expected_output=exp_out,
            has_expected=has_exp,
            incomplete_solution=True,
        )

    instance = sol_cls()
    methods = [m for m in dir(instance) if not m.startswith("_") and callable(getattr(instance, m))]
    if not methods:
        return TraceResult(
            code_lines=code_lines or [""],
            error_message="No public method found in `Solution`.",
            expected_output=exp_out,
            has_expected=has_exp,
            incomplete_solution=True,
        )

    method_name = methods[0]
    method = getattr(instance, method_name)

    # Convert inputs cleanly (ListNode / TreeNode if problem expects them)
    args = [copy.deepcopy(a) for a in parsed_inputs]
    tags = set(t.lower() for t in problem.topic_tags)
    ann_str = str(getattr(method, "__annotations__", {}))
    if "ListNode" in ann_str or "linked-list" in tags:
        args = [build_linked_list(a) if isinstance(a, list) else a for a in args]
    elif "TreeNode" in ann_str or "tree" in tags or "binary-tree" in tags:
        args = [build_binary_tree(a) if isinstance(a, list) else a for a in args]

    events: list[TraceEvent] = []
    stdout_buf = io.StringIO()
    step_counter = 0
    trace_error = ""

    def tracer(frame: Any, event: str, arg: Any) -> Any:
        nonlocal step_counter, trace_error
        if frame.f_code.co_filename != filename_tag:
            return None
        if event == "line":
            step_counter += 1
            if step_counter > max_steps:
                raise RuntimeError(f"Stopped after {max_steps} steps (possible infinite loop)")
            lno = frame.f_lineno
            src = code_lines[lno - 1] if 0 < lno <= len(code_lines) else ""
            snap: dict[str, Any] = {}
            for k, v in frame.f_locals.items():
                if k == "self" or k.startswith("__"):
                    continue
                snap[k] = _snapshot_value(v)
            events.append(
                TraceEvent(
                    step_no=step_counter,
                    line_no=lno,
                    source_line=src,
                    locals_data=snap,
                    stdout=stdout_buf.getvalue(),
                )
            )
        elif event == "exception":
            exc_type, exc_val, _ = arg
            trace_error = f"{exc_type.__name__}: {exc_val}"
            lno = frame.f_lineno
            src = code_lines[lno - 1] if 0 < lno <= len(code_lines) else ""
            snap = {k: _snapshot_value(v) for k, v in frame.f_locals.items() if k != "self" and not k.startswith("__")}
            if events and events[-1].line_no == lno:
                events[-1].error = trace_error
            else:
                events.append(TraceEvent(len(events) + 1, lno, src, snap, stdout=stdout_buf.getvalue(), error=trace_error))
        return tracer

    old_stdout = sys.stdout
    old_trace = sys.gettrace()
    actual: Any = None
    try:
        sys.stdout = stdout_buf
        sys.settrace(tracer)
        actual = method(*args)
    except Exception as exc:
        if not trace_error:
            trace_error = f"{type(exc).__name__}: {exc}"
        if events:
            events[-1].error = trace_error
    finally:
        sys.settrace(old_trace)
        sys.stdout = old_stdout

    if isinstance(actual, ListNode):
        actual_val: Any = serialize_linked_list(actual)[0]
    elif isinstance(actual, TreeNode):
        actual_val = serialize_binary_tree(actual)[0]
    else:
        actual_val = actual

    is_incomplete = actual_val is None and not trace_error and (
        len(events) <= 1 or any(ln.strip() in ("pass", "...") for ln in code_lines)
    )

    is_correct: Optional[bool] = None
    if not trace_error and has_exp and not is_incomplete:
        is_correct = actual_val == exp_out
        if not is_correct and events:
            events[-1].error = f"Wrong Answer: returned {actual_val!r}, expected {exp_out!r}"

    return TraceResult(
        code_lines=code_lines,
        events=events,
        actual_output=actual_val,
        expected_output=exp_out,
        has_expected=has_exp,
        is_correct=is_correct,
        error_message=trace_error,
        incomplete_solution=is_incomplete,
    )

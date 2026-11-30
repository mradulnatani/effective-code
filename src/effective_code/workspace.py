"""Local solution file scaffolding, metadata headers, and language mapping."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import textwrap
from typing import Optional

from .leetcode_api import ProblemDetail, parse_problem_html


LANG_INFO: dict[str, tuple[str, str]] = {
    "python3": (".py", "#"),
    "python": (".py", "#"),
    "cpp": (".cpp", "//"),
    "c": (".c", "//"),
    "java": (".java", "//"),
    "golang": (".go", "//"),
    "rust": (".rs", "//"),
    "javascript": (".js", "//"),
    "typescript": (".ts", "//"),
}

LANG_ALIASES: dict[str, str] = {
    "py": "python3",
    "python": "python3",
    "python3": "python3",
    "c++": "cpp",
    "cpp": "cpp",
    "c": "c",
    "java": "java",
    "go": "golang",
    "golang": "golang",
    "rs": "rust",
    "rust": "rust",
    "js": "javascript",
    "javascript": "javascript",
    "ts": "typescript",
    "typescript": "typescript",
}

EXT_TO_LANG: dict[str, str] = {
    ".py": "python3",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".c": "c",
    ".java": "java",
    ".go": "golang",
    ".rs": "rust",
    ".js": "javascript",
    ".ts": "typescript",
}

META_MARKER = "@effective-code:"
CODE_END_MARKER = "@effective-code-end"


@dataclass
class SolutionMeta:
    question_id: str
    frontend_id: str
    slug: str
    lang: str


def normalize_lang(lang: str) -> str:
    key = lang.strip().lower()
    return LANG_ALIASES.get(key, key)


def default_filename(problem: ProblemDetail, lang: str) -> str:
    norm = normalize_lang(lang)
    ext, _ = LANG_INFO.get(norm, (".txt", "#"))
    fid = problem.frontend_id.zfill(4) if problem.frontend_id.isdigit() else problem.frontend_id
    return f"{fid}-{problem.title_slug}{ext}"


def _format_problem_comments(problem: ProblemDetail, comment: str) -> list[str]:
    """Format problem description, examples, constraints, and CLI hints as comments."""
    parsed = parse_problem_html(problem.content_html)
    lines: list[str] = []

    if parsed.description:
        lines.append(f"{comment} --- Description ---")
        for para in parsed.description.splitlines():
            stripped = para.strip()
            if not stripped:
                lines.append(comment)
                continue
            for wrapped in textwrap.wrap(stripped, width=78):
                lines.append(f"{comment} {wrapped}")

    if parsed.examples:
        lines.append(f"{comment}")
        lines.append(f"{comment} --- Examples ---")
        for ex in parsed.examples:
            lines.append(f"{comment} {ex['title']}")
            if ex.get("input"):
                lines.append(f"{comment}   Input:  {ex['input']}")
            if ex.get("output"):
                lines.append(f"{comment}   Output: {ex['output']}")
            if ex.get("explanation"):
                for wrapped in textwrap.wrap(f"Why: {ex['explanation']}", width=76):
                    lines.append(f"{comment}   {wrapped}")

    if parsed.constraints:
        lines.append(f"{comment}")
        lines.append(f"{comment} --- Constraints ---")
        for c in parsed.constraints:
            lines.append(f"{comment}   * {c}")

    return lines


def create_solution_file(
    problem: ProblemDetail,
    lang: str,
    directory: Path,
    *,
    overwrite: bool = False,
    include_description: bool = True,
) -> Path:
    """Create a solution file with starter snippet, problem statement, and metadata header."""
    norm = normalize_lang(lang)
    _, comment = LANG_INFO.get(norm, (".py", "#"))
    target = directory / default_filename(problem, norm)

    if target.exists() and not overwrite:
        return target

    snippet = problem.snippet_for(norm)
    starter = snippet.code if snippet else f"{comment} Write your solution for {problem.title} here\n"

    meta = {
        "question_id": problem.question_id,
        "frontend_id": problem.frontend_id,
        "slug": problem.title_slug,
        "lang": norm,
    }
    header_lines = [
        f"{comment} {META_MARKER} {json.dumps(meta)}",
        f"{comment} Problem: #{problem.frontend_id} {problem.title} [{problem.difficulty}]",
        f"{comment} URL: https://leetcode.com/problems/{problem.title_slug}/",
        f"{comment} Commands: :EcodeViz (<leader>ev) | :EcodeTest (<leader>et) | :EcodeSubmit (<leader>ep)",
        f"{comment} CLI:      effective-code viz {problem.title_slug} | test {target.name} | submit {target.name}",
    ]
    if include_description:
        header_lines.append(comment)
        header_lines.extend(_format_problem_comments(problem, comment))
    header_lines.extend([f"{comment} {CODE_END_MARKER}", ""])

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(header_lines) + starter.rstrip() + "\n", encoding="utf-8")
    return target


def read_solution_file(path: Path) -> tuple[Optional[SolutionMeta], str]:
    """Read metadata (if present) and clean user code from a solution file."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    meta: Optional[SolutionMeta] = None
    body_start = 0

    for idx, line in enumerate(lines[:250]):
        if META_MARKER in line:
            raw_json = line.split(META_MARKER, 1)[1].strip()
            try:
                data = json.loads(raw_json)
                meta = SolutionMeta(
                    question_id=str(data.get("question_id") or ""),
                    frontend_id=str(data.get("frontend_id") or ""),
                    slug=str(data.get("slug") or ""),
                    lang=normalize_lang(str(data.get("lang") or "")),
                )
            except json.JSONDecodeError:
                pass
        if CODE_END_MARKER in line:
            body_start = idx + 1
            break

    if meta is None:
        # Infer from filename like 0001-two-sum.py or two-sum.py
        stem = path.stem
        m = re.match(r"^(?:\d+[-_])?([a-z0-9-]+)$", stem, re.IGNORECASE)
        slug = m.group(1).lower() if m else ""
        lang = EXT_TO_LANG.get(path.suffix.lower(), "python3")
        if slug:
            meta = SolutionMeta(question_id="", frontend_id="", slug=slug, lang=lang)
    elif not meta.lang:
        meta.lang = EXT_TO_LANG.get(path.suffix.lower(), "python3")

    code = "\n".join(lines[body_start:]).strip() + "\n"
    return meta, code

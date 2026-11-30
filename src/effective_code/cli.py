"""Command-line interface for effective-code."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
from typing import Optional

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import __version__
from .browser_auth import BrowserCookies, find_leetcode_cookies
from .catalog import BUILTIN_PROBLEMS, get_builtin_problem
from .config import (
    Credentials,
    clear_credentials,
    get_config_dir,
    load_config,
    load_credentials,
    save_config,
    save_credentials,
)
from .dsa_visualizer import render_snapshot, run_interactive_visualizer
from .leetcode_api import (
    AuthenticationError,
    LeetCodeAPIError,
    LeetCodeClient,
    ProblemDetail,
    SubmissionResult,
    parse_cookie_input,
    parse_problem_html,
)
from .workspace import create_solution_file, normalize_lang, read_solution_file


console = Console()
err_console = Console(stderr=True)


def _fetch_problem_with_fallback(client: LeetCodeClient, target: str) -> ProblemDetail:
    """Resolve a file path, problem ID, or slug into a ProblemDetail (with offline catalog fallback)."""
    candidate_path = Path(target)
    if candidate_path.exists() and candidate_path.is_file():
        meta, _ = read_solution_file(candidate_path)
        if meta and meta.slug:
            target = meta.slug

    try:
        return client.get_question(target)
    except LeetCodeAPIError as exc:
        fallback = get_builtin_problem(target)
        if fallback is not None:
            err_console.print(
                f"[yellow]Note:[/yellow] Could not reach LeetCode ({exc}). Using built-in offline problem data."
            )
            return fallback
        raise click.ClickException(str(exc)) from exc


def _resolve_file_target(client: LeetCodeClient, file_path: Path) -> tuple[str, str, str, str]:
    """Return (slug, question_id, lang, code) for a local solution file."""
    if not file_path.exists():
        raise click.ClickException(f"File not found: {file_path}")
    meta, code = read_solution_file(file_path)
    if meta is None or not meta.slug:
        raise click.ClickException(
            f"Could not determine LeetCode problem from {file_path}. "
            "Use `effective-code pick <problem>` to create a tracked solution file."
        )
    qid = meta.question_id
    if not qid:
        detail = client.get_question(meta.slug)
        qid = detail.question_id
    return meta.slug, qid, meta.lang, code


def _difficulty_color(diff: str) -> str:
    d = diff.lower()
    if d == "easy":
        return "green"
    if d == "medium":
        return "yellow"
    if d == "hard":
        return "red"
    return "white"


def _print_submission_result(res: SubmissionResult, is_submit: bool) -> None:
    color = "green" if res.is_accepted else "red"
    kind = "Submission" if is_submit else "Test Run"
    lines = [f"[bold {color}]{res.status_msg}[/bold {color}]"]
    if res.total_correct is not None and res.total_testcases is not None:
        lines.append(f"Testcases Passed: [bold]{res.total_correct}/{res.total_testcases}[/bold]")
    if res.runtime:
        rt_pct = f" (beats {res.runtime_percentile:.1f}%)" if res.runtime_percentile is not None else ""
        lines.append(f"Runtime: [cyan]{res.runtime}[/cyan]{rt_pct}")
    if res.memory:
        mem_pct = f" (beats {res.memory_percentile:.1f}%)" if res.memory_percentile is not None else ""
        lines.append(f"Memory: [cyan]{res.memory}[/cyan]{mem_pct}")

    if res.compile_error or res.full_compile_error:
        lines.append("\n[bold red]Compile Error:[/bold red]")
        lines.append(res.full_compile_error or res.compile_error)
    elif res.runtime_error or res.full_runtime_error:
        lines.append("\n[bold red]Runtime Error:[/bold red]")
        lines.append(res.full_runtime_error or res.runtime_error)
    elif not res.is_accepted:
        if res.last_testcase or res.input_formatted:
            lines.append(f"\n[bold]Input:[/bold]\n{res.last_testcase or res.input_formatted}")
        if res.code_output not in ("", None, []):
            lines.append(f"[bold]Your Output:[/bold] {res.code_output}")
        if res.expected_output:
            lines.append(f"[bold]Expected:[/bold] {res.expected_output}")

    if res.std_output:
        lines.append(f"\n[bold]Stdout:[/bold]\n{res.std_output}")

    console.print(Panel("\n".join(lines), title=f"LeetCode {kind} #{res.submission_id}", border_style=color))


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, "-V", "--version")
def main() -> None:
    """effective-code: Interactive 3D DSA visualizer & LeetCode CLI for Vim/Neovim."""


@main.command()
@click.option(
    "--browser",
    default="auto",
    show_default=True,
    type=click.Choice(["auto", "chrome", "chromium", "brave", "firefox", "edge", "vivaldi", "manual"], case_sensitive=False),
    help="Automatically extract LeetCode cookies from a local browser, or use 'manual' to paste.",
)
@click.option("--cookie", default="", help="Raw Cookie header, cURL command, or JSON containing LEETCODE_SESSION & csrftoken.")
@click.option("--session", "lc_session", default="", help="LEETCODE_SESSION cookie value.")
@click.option("--csrf", default="", help="csrftoken cookie value.")
@click.option("--firefox", is_flag=True, help="Shortcut for --browser firefox.")
@click.option("--no-verify", is_flag=True, help="Save tokens without verifying online.")
def login(browser: str, cookie: str, lc_session: str, csrf: str, firefox: bool, no_verify: bool) -> None:
    """Log in to LeetCode automatically from your browser session (no DevTools needed)."""
    sess = lc_session.strip()
    token = csrf.strip()
    source_note = ""

    if cookie and not (sess and token):
        parsed_s, parsed_c = parse_cookie_input(cookie)
        sess = sess or parsed_s
        token = token or parsed_c

    target_browser = "firefox" if firefox else browser.lower()

    if not (sess and token) and target_browser != "manual":
        with console.status("Scanning local browsers (Chrome, Brave, Chromium, Firefox, Edge) for LeetCode session..."):
            found_list = find_leetcode_cookies(target_browser)

        if not found_list and sys.stdin.isatty():
            console.print("[yellow]No active LeetCode session found in local browsers yet.[/yellow]")
            if click.confirm("Open https://leetcode.com/accounts/login/ in your browser now?", default=True):
                try:
                    subprocess.Popen(
                        ["xdg-open", "https://leetcode.com/accounts/login/"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except OSError:
                    console.print("Please open [bold]https://leetcode.com/accounts/login/[/bold] in your browser.")
                click.prompt("Sign in to LeetCode in your browser, then press Enter to auto-import", default="", show_default=False)
                with console.status("Re-scanning browsers for your new LeetCode session..."):
                    found_list = find_leetcode_cookies(target_browser)

        picked: Optional[BrowserCookies] = None
        if len(found_list) == 1:
            picked = found_list[0]
        elif len(found_list) > 1:
            if sys.stdin.isatty():
                console.print("[cyan]Found LeetCode sessions in multiple browsers:[/cyan]")
                for idx, bc in enumerate(found_list, start=1):
                    console.print(f"  {idx}. {bc.browser} ({bc.profile})")
                choice = click.prompt("Select browser number", type=int, default=1)
                picked = found_list[max(0, min(choice - 1, len(found_list) - 1))]
            else:
                picked = found_list[0]

        if picked is not None:
            sess = picked.session
            token = picked.csrf_token
            source_note = f" (imported from {picked.browser}/{picked.profile})"

    if not (sess and token):
        console.print(
            Panel(
                "Could not auto-extract cookies (e.g., headless SSH or locked browser store).\n"
                "Fallback: open [bold]https://leetcode.com[/bold] -> DevTools -> Copy as cURL or Cookie header,\n"
                "or paste LEETCODE_SESSION and csrftoken below.",
                title="Manual Cookie Fallback",
                border_style="yellow",
            )
        )
        raw = click.prompt("Paste Cookie/cURL or LEETCODE_SESSION", hide_input=False)
        parsed_s, parsed_c = parse_cookie_input(raw)
        if parsed_s:
            sess = parsed_s
            token = parsed_c
        else:
            sess = raw.strip()
        if not token:
            token = click.prompt("Paste csrftoken", hide_input=False).strip()

    if not sess or not token:
        raise click.ClickException("Both LEETCODE_SESSION and csrftoken are required.")

    creds = Credentials(session=sess, csrf_token=token)
    if not no_verify:
        client = LeetCodeClient(credentials=creds)
        try:
            with console.status("Verifying LeetCode session..."):
                profile = client.verify_auth()
            creds.username = profile.username
            save_credentials(creds)
            console.print(
                f"[bold green]Logged in as {profile.username}[/bold green]{source_note} "
                f"(Solved: {profile.total_solved} — Easy {profile.easy_solved} / "
                f"Med {profile.medium_solved} / Hard {profile.hard_solved})"
            )
            return
        except LeetCodeAPIError as exc:
            raise click.ClickException(f"Login verification failed: {exc}") from exc

    path = save_credentials(creds)
    console.print(f"[green]Credentials saved to {path}[/green]{source_note}")


@main.command()
def logout() -> None:
    """Clear locally stored LeetCode credentials."""
    clear_credentials()
    console.print("[green]Logged out and cleared local LeetCode credentials.[/green]")


@main.command(name="whoami")
def whoami() -> None:
    """Show the currently logged-in LeetCode user and stats."""
    client = LeetCodeClient()
    try:
        with console.status("Fetching LeetCode profile..."):
            profile = client.verify_auth()
    except LeetCodeAPIError as exc:
        raise click.ClickException(str(exc)) from exc

    table = Table(title=f"LeetCode Profile: {profile.username}", show_header=False)
    table.add_row("Username", f"[bold]{profile.username}[/bold]")
    table.add_row("Premium", "Yes" if profile.is_premium else "No")
    table.add_row("Ranking", str(profile.ranking or "N/A"))
    table.add_row("Total Solved", f"[bold cyan]{profile.total_solved}[/bold cyan]")
    table.add_row("Easy / Medium / Hard", f"[green]{profile.easy_solved}[/green] / [yellow]{profile.medium_solved}[/yellow] / [red]{profile.hard_solved}[/red]")
    console.print(table)


@main.command()
def stat() -> None:
    """Alias for whoami: display your LeetCode solve statistics."""
    whoami.callback()


def _fetch_problem_page(
    client: LeetCodeClient,
    *,
    difficulty: Optional[str],
    tag: str,
    status: Optional[str],
    search: str,
    limit: int,
    skip: int,
) -> tuple[int, list]:
    status_map = {"todo": "NOT_STARTED", "ac": "AC", "attempted": "TRIED"}
    try:
        return client.list_problems(
            difficulty=difficulty,
            tag=tag or None,
            status=status_map.get(status.lower()) if status else None,
            search=search or None,
            limit=limit,
            skip=skip,
        )
    except LeetCodeAPIError as exc:
        from .leetcode_api import ProblemSummary

        items = []
        for p in BUILTIN_PROBLEMS.values():
            if difficulty and p.difficulty.lower() != difficulty.lower():
                continue
            if search and search.lower() not in p.title.lower() and search != p.frontend_id:
                continue
            items.append(
                ProblemSummary(
                    question_id=p.question_id,
                    frontend_id=p.frontend_id,
                    title=p.title,
                    title_slug=p.title_slug,
                    difficulty=p.difficulty,
                    topic_tags=p.topic_tags,
                )
            )
        return len(items), items[skip : skip + limit]


def _print_problem_table(items: list, total: int, page: int, page_size: int, plain: bool) -> None:
    if plain:
        total_pages = max(1, (total + page_size - 1) // max(1, page_size))
        sys.stdout.write(
            f"# LeetCode Problems — Page {page}/{total_pages} ({total} total) | "
            "[Enter] Pick & Open  [v] 3D Viz  [n/p] Next/Prev Page  [q] Close\n"
        )
        sys.stdout.write("-" * 86 + "\n")
        for p in items:
            st = "✔" if p.status == "ac" else ("~" if p.status == "notac" else " ")
            lock = " [PRO]" if p.paid_only else ""
            ac = f"{p.ac_rate:5.1f}%" if p.ac_rate else "   -  "
            sys.stdout.write(
                f"{p.frontend_id:>5}  {st}  {p.difficulty:<6}  {ac}  {p.title}{lock}  [{p.title_slug}]\n"
            )
        return

    table = Table(title=f"LeetCode Problems (Page {page}, showing {len(items)} of {total})")
    table.add_column("ID", justify="right", style="cyan")
    table.add_column("Status", justify="center")
    table.add_column("Title", style="bold")
    table.add_column("Slug", style="dim")
    table.add_column("Difficulty")
    table.add_column("AC %", justify="right")

    for p in items:
        st_icon = "[green]✔[/green]" if p.status == "ac" else ("[yellow]~[/yellow]" if p.status == "notac" else " ")
        lock = " 🔒" if p.paid_only else ""
        dc = _difficulty_color(p.difficulty)
        table.add_row(
            p.frontend_id,
            st_icon,
            f"{p.title}{lock}",
            p.title_slug,
            f"[{dc}]{p.difficulty}[/{dc}]",
            f"{p.ac_rate:.1f}%" if p.ac_rate else "-",
        )
    console.print(table)


@main.command(name="list")
@click.option("-d", "--difficulty", type=click.Choice(["easy", "medium", "hard"], case_sensitive=False))
@click.option("-t", "--tag", default="", help="Topic tag slug (e.g. array, tree, dynamic-programming).")
@click.option("-s", "--status", type=click.Choice(["todo", "ac", "attempted"], case_sensitive=False))
@click.option("-q", "--search", default="", help="Search keyword or problem number.")
@click.option("-n", "--limit", default=30, show_default=True, help="Problems per page.")
@click.option("--page", default=1, show_default=True, help="Page number (1-based) to browse all problems.")
@click.option("--all", "fetch_all", is_flag=True, help="Fetch and list all matching LeetCode problems.")
@click.option("--plain", is_flag=True, help="Plain formatted output (for editor integration).")
@click.option("-i", "--interactive", is_flag=True, help="Interactive page-by-page problem explorer.")
def list_cmd(
    difficulty: Optional[str],
    tag: str,
    status: Optional[str],
    search: str,
    limit: int,
    page: int,
    fetch_all: bool,
    plain: bool,
    interactive: bool,
) -> None:
    """Browse and filter all LeetCode problems (paginated, --all, or -i interactive)."""
    client = LeetCodeClient()
    if interactive:
        _run_interactive_browser(client, difficulty=difficulty, tag=tag, status=status, search=search, limit=limit)
        return

    if fetch_all:
        all_items = []
        skip = 0
        batch = 100
        total = 0
        while True:
            with console.status(f"Fetching problems ({skip} loaded)..."):
                total, chunk = _fetch_problem_page(
                    client,
                    difficulty=difficulty,
                    tag=tag,
                    status=status,
                    search=search,
                    limit=batch,
                    skip=skip,
                )
            if not chunk:
                break
            all_items.extend(chunk)
            skip += len(chunk)
            if skip >= total or len(chunk) < batch:
                break
        _print_problem_table(all_items, total, page=1, page_size=max(1, len(all_items)), plain=plain)
        return

    skip = max(0, (page - 1) * limit)
    if plain:
        total, items = _fetch_problem_page(
            client, difficulty=difficulty, tag=tag, status=status, search=search, limit=limit, skip=skip
        )
    else:
        with console.status("Fetching problems from LeetCode..."):
            total, items = _fetch_problem_page(
                client, difficulty=difficulty, tag=tag, status=status, search=search, limit=limit, skip=skip
            )
    _print_problem_table(items, total, page=page, page_size=limit, plain=plain)


def _run_interactive_browser(
    client: LeetCodeClient,
    *,
    difficulty: Optional[str] = None,
    tag: str = "",
    status: Optional[str] = None,
    search: str = "",
    limit: int = 25,
) -> None:
    """Paginated interactive explorer across all LeetCode problems."""
    page = 1
    diff = difficulty
    query = search
    cfg = load_config()
    while True:
        skip = (page - 1) * limit
        with console.status(f"Loading LeetCode problems (page {page})..."):
            total, items = _fetch_problem_page(
                client, difficulty=diff, tag=tag, status=status, search=query, limit=limit, skip=skip
            )
        total_pages = max(1, (total + limit - 1) // max(1, limit))
        console.clear()
        _print_problem_table(items, total, page=page, page_size=limit, plain=False)
        console.print(
            f"[dim]Page {page}/{total_pages} | Total: {total} | "
            "Commands: [bold]n[/bold] next, [bold]p[/bold] prev, [bold]/text[/bold] search, "
            "[bold]d easy|med|hard|all[/bold], [bold]v <id>[/bold] 3D viz, "
            "[bold]s <id>[/bold] show, [bold]<id>[/bold] pick & open, [bold]q[/bold] quit[/dim]"
        )
        cmd = click.prompt("browse", default="n", show_default=False).strip()
        low = cmd.lower()
        if low in ("q", "quit", "exit"):
            break
        elif low == "n":
            page = 1 if page >= total_pages else page + 1
        elif low == "p":
            page = total_pages if page <= 1 else page - 1
        elif low.startswith("/"):
            query = cmd[1:].strip()
            page = 1
        elif low.startswith("d "):
            dval = low[2:].strip()
            diff = None if dval in ("all", "") else ("medium" if dval == "med" else dval)
            page = 1
        elif low.startswith("v "):
            tgt = cmd[2:].strip()
            if tgt:
                detail = _fetch_problem_with_fallback(client, tgt)
                run_interactive_visualizer(detail, initial_projection=cfg.projection)
        elif low.startswith("s "):
            tgt = cmd[2:].strip()
            if tgt:
                show.callback(tgt, plain=False)
                click.prompt("Press Enter to return", default="", show_default=False)
        elif cmd:
            detail = _fetch_problem_with_fallback(client, cmd)
            path = create_solution_file(detail, cfg.language, cfg.resolved_workspace_dir())
            subprocess.run(build_editor_command(cfg.resolved_editor(), path), check=False)


@main.command()
@click.option("-d", "--difficulty", type=click.Choice(["easy", "medium", "hard"], case_sensitive=False))
@click.option("-q", "--search", default="", help="Initial search keyword.")
@click.option("-n", "--limit", default=25, show_default=True, help="Problems per page.")
def browse(difficulty: Optional[str], search: str, limit: int) -> None:
    """Interactively browse all LeetCode problems, visualize in 3D, or pick & edit."""
    _run_interactive_browser(LeetCodeClient(), difficulty=difficulty, search=search, limit=limit)


@main.command()
@click.option("--pick", "do_pick", is_flag=True, help="Create local solution file for today's daily problem.")
@click.option("--viz", "do_viz", is_flag=True, help="Launch 3D visualizer for today's daily problem.")
@click.option("-l", "--lang", default="", help="Language for --pick (e.g. python3, cpp, rust, golang).")
def daily(do_pick: bool, do_viz: bool, lang: str) -> None:
    """Show, pick, or visualize today's LeetCode Daily Challenge."""
    client = LeetCodeClient()
    try:
        with console.status("Fetching today's Daily Challenge..."):
            date_str, summary = client.get_daily_problem()
    except LeetCodeAPIError as exc:
        raise click.ClickException(str(exc)) from exc

    dc = _difficulty_color(summary.difficulty)
    console.print(
        Panel(
            f"[bold]#{summary.frontend_id} {summary.title}[/bold] ([{dc}]{summary.difficulty}[/{dc}])\n"
            f"Slug: [cyan]{summary.title_slug}[/cyan]  |  Topics: {', '.join(summary.topic_tags)}\n"
            f"URL: https://leetcode.com/problems/{summary.title_slug}/",
            title=f"Daily Coding Challenge ({date_str})",
            border_style="cyan",
        )
    )

    if do_viz:
        detail = client.get_question(summary.title_slug)
        run_interactive_visualizer(detail)
    elif do_pick:
        cfg = load_config()
        chosen_lang = normalize_lang(lang or cfg.language)
        detail = client.get_question(summary.title_slug)
        out = create_solution_file(detail, chosen_lang, cfg.resolved_workspace_dir())
        console.print(f"[green]Created {out}[/green]")


@main.command()
@click.argument("problem")
@click.option("--plain", is_flag=True, help="Print clean Markdown without terminal box borders.")
def show(problem: str, plain: bool) -> None:
    """Show problem description, examples, constraints, and topic tags."""
    client = LeetCodeClient()
    detail = _fetch_problem_with_fallback(client, problem)
    parsed = parse_problem_html(detail.content_html)

    if plain:
        md: list[str] = [
            f"# #{detail.frontend_id} {detail.title} ({detail.difficulty})",
            f"URL: https://leetcode.com/problems/{detail.title_slug}/",
            f"Topics: {', '.join(detail.topic_tags) or 'N/A'}",
            "",
            "Commands in Editor:",
            "  :EcodeViz  (<leader>ev)  -> 3D Problem & Algorithm Visualizer",
            "  :EcodeTest (<leader>et)  -> Run Sample Test Cases",
            "  :EcodeSubmit (<leader>ep) -> Submit to LeetCode",
            "  :EcodeList (<leader>el)  -> Browse All Problems",
            "",
            "---",
            "",
        ]
        if parsed.description:
            md.append(parsed.description)
            md.append("")
        if parsed.examples:
            md.append("## Examples")
            md.append("")
            for ex in parsed.examples:
                md.append(f"### {ex['title']}")
                if ex["input"]:
                    md.append(f"Input:  {ex['input']}")
                if ex["output"]:
                    md.append(f"Output: {ex['output']}")
                if ex["explanation"]:
                    md.append(f"Why:    {ex['explanation']}")
                md.append("")
        if parsed.constraints:
            md.append("## Constraints")
            md.append("")
            for c in parsed.constraints:
                md.append(f"- {c}")
            md.append("")
        sys.stdout.write("\n".join(md).strip() + "\n")
        return

    dc = _difficulty_color(detail.difficulty)
    parts = [
        f"{parsed.description}\n" if parsed.description else "",
    ]
    for ex in parsed.examples:
        parts.append(f"[bold cyan]{ex['title']}[/bold cyan]")
        if ex["input"]:
            parts.append(f"  Input:  {ex['input']}")
        if ex["output"]:
            parts.append(f"  Output: {ex['output']}")
        if ex["explanation"]:
            parts.append(f"  Why:    {ex['explanation']}")
        parts.append("")
    if parsed.constraints:
        parts.append("[bold yellow]Constraints:[/bold yellow]")
        for c in parsed.constraints:
            parts.append(f"  • {c}")
    if detail.topic_tags:
        parts.append(f"\n[dim]Topics: {', '.join(detail.topic_tags)}[/dim]")

    console.print(
        Panel(
            "\n".join(parts).strip(),
            title=f"#{detail.frontend_id} {detail.title} [{dc}]{detail.difficulty}[/{dc}]",
            border_style=dc,
        )
    )


def _resolve_launcher_bin() -> str:
    repo_launcher = Path(__file__).resolve().parents[2] / "effective-code"
    if repo_launcher.exists():
        return str(repo_launcher)
    which_bin = shutil.which("effective-code")
    return which_bin or "effective-code"


def _code_start_line(file_path: Path) -> int:
    try:
        for idx, line in enumerate(file_path.read_text(encoding="utf-8").splitlines(), start=1):
            if "@effective-code-end" in line:
                return idx + 1
    except OSError:
        pass
    return 1


def build_editor_command(editor: str, file_path: Path) -> list[str]:
    """Build editor invocation that auto-loads effective-code plugin & problem panel."""
    repo_root = Path(__file__).resolve().parents[2]
    editors_dir = repo_root / "editors"
    bin_path = _resolve_launcher_bin()
    try:
        bin_file = get_config_dir(create=True) / "bin_path"
        bin_file.write_text(bin_path + "\n", encoding="utf-8")
    except OSError:
        pass
    start_line = _code_start_line(file_path)
    ed_name = Path(editor).name.lower()
    escaped_file = str(file_path).replace("'", "''")
    escaped_bin = bin_path.replace("'", "''")

    if "nvim" in ed_name and (editors_dir / "nvim").exists():
        nvim_dir = str(editors_dir / "nvim").replace("'", "''")
        return [
            editor,
            "--cmd",
            f"set rtp^={nvim_dir}",
            "--cmd",
            f"let g:effective_code_bin='{escaped_bin}'",
            f"+{start_line}",
            "-c",
            f"lua package.loaded['effective_code']=nil; require('effective_code').show('{escaped_file}', true)",
            "-c",
            "echom 'effective-code: :EcodeTest (<leader>et) | :EcodeSubmit (<leader>ep) | Run `effective-code viz` in another terminal'",
            str(file_path),
        ]

    if "vim" in ed_name and (editors_dir / "vim" / "plugin" / "effective_code.vim").exists():
        vim_plugin = str(editors_dir / "vim" / "plugin" / "effective_code.vim")
        return [
            editor,
            "--cmd",
            f"let g:effective_code_bin='{escaped_bin}'",
            "-S",
            vim_plugin,
            f"+{start_line}",
            "-c",
            f"call EcodeShow('{escaped_file}') | wincmd p",
            str(file_path),
        ]

    return [editor, f"+{start_line}", str(file_path)]


@main.command()
@click.argument("problem")
@click.option("-l", "--lang", default="", help="Language slug (python3, cpp, java, golang, rust, ...).")
@click.option("-d", "--dir", "out_dir", default="", help="Target directory for the solution file.")
@click.option("-o", "--open", "open_editor", is_flag=True, help="Open the created file in Vim/Neovim immediately.")
@click.option("--force", is_flag=True, help="Overwrite existing solution file if present.")
def pick(problem: str, lang: str, out_dir: str, open_editor: bool, force: bool) -> None:
    """Create a local solution file for a LeetCode problem (coding only)."""
    cfg = load_config()
    chosen_lang = normalize_lang(lang or cfg.language)
    target_dir = Path(out_dir).expanduser() if out_dir else cfg.resolved_workspace_dir()

    client = LeetCodeClient()
    detail = _fetch_problem_with_fallback(client, problem)
    path = create_solution_file(detail, chosen_lang, target_dir, overwrite=force)
    console.print(f"[green]Ready:[/green] [bold]{path}[/bold] (lang={chosen_lang})")
    console.print(
        f"[dim]Visualize (separate terminal):[/dim] ./effective-code viz {path.name}  |  "
        f"[dim]Test:[/dim] ./effective-code test {path.name}  |  "
        f"[dim]Submit:[/dim] ./effective-code submit {path.name}"
    )

    if open_editor:
        editor = cfg.resolved_editor()
        subprocess.run(build_editor_command(editor, path), check=False)


@main.command()
@click.argument("problem")
@click.option("-l", "--lang", default="", help="Language slug (python3, cpp, java, golang, rust, ...).")
@click.option("-d", "--dir", "out_dir", default="", help="Target directory for the solution file.")
@click.option("--force", is_flag=True, help="Overwrite existing solution file if present.")
def solve(problem: str, lang: str, out_dir: str, force: bool) -> None:
    """Open a problem in Vim/Neovim to code your solution (separate from visualizer)."""
    cfg = load_config()
    chosen_lang = normalize_lang(lang or cfg.language)
    target_dir = Path(out_dir).expanduser() if out_dir else cfg.resolved_workspace_dir()

    client = LeetCodeClient()
    detail = _fetch_problem_with_fallback(client, problem)
    path = create_solution_file(detail, chosen_lang, target_dir, overwrite=force)
    console.print(f"[green]Opening editor for:[/green] [bold]{path}[/bold] (lang={chosen_lang})")
    console.print(f"[dim]Tip: run `./effective-code viz {path.name}` in a second terminal to visualize.[/dim]")
    subprocess.run(build_editor_command(cfg.resolved_editor(), path), check=False)


@main.command()
@click.argument("target", default="1")
@click.option("-i", "--input", "custom_input", default=None, help="Custom testcase input (use \\n between args).")
@click.option("-t", "--testcase", default=0, show_default=True, help="Example testcase index (0-based).")
@click.option(
    "-m",
    "--mode",
    default="auto",
    show_default=True,
    type=click.Choice(["auto", "two-sum", "water", "two-pointers", "tree", "grid", "linked-list", "dp", "binary-search", "intervals", "string", "array"]),
    help="Visualization mode.",
)
@click.option(
    "--view",
    default="all",
    show_default=True,
    type=click.Choice(["all", "trace", "problem", "algorithm"], case_sensitive=False),
    help="Visualize problem story, user code trace, algorithm walkthrough, or all.",
)
@click.option("--step", default=0, show_default=True, help="Step index to display in --snapshot mode.")
@click.option("--snapshot", is_flag=True, help="Print a single 3D frame and exit (non-interactive).")
@click.option("--projection", type=click.Choice(["perspective", "isometric"]), default=None, help="3D camera projection mode.")
def viz(
    target: str,
    custom_input: Optional[str],
    testcase: int,
    mode: str,
    view: str,
    step: int,
    snapshot: bool,
    projection: Optional[str],
) -> None:
    """Visualize any LeetCode problem in 3D just by its problem ID (e.g. `viz 42`) or slug."""
    cfg = load_config()
    client = LeetCodeClient()
    sol_path = Path(target) if Path(target).exists() and Path(target).is_file() else None
    detail = _fetch_problem_with_fallback(client, target)
    decoded_input = custom_input.replace("\\n", "\n") if custom_input is not None else None

    if snapshot:
        frame = render_snapshot(
            detail,
            step_index=step,
            testcase_index=testcase,
            custom_input=decoded_input,
            mode=mode,
            view=view.lower(),
            solution_file=sol_path,
        )
        sys.stdout.write(frame + "\n")
        return

    run_interactive_visualizer(
        detail,
        testcase_index=testcase,
        custom_input=decoded_input,
        mode=mode,
        view=view.lower(),
        solution_file=sol_path,
        initial_projection=projection or cfg.projection,
    )


@main.command()
@click.argument("target")
@click.option("-i", "--input", "custom_input", default=None, help="Custom testcase input (use \\n between args).")
@click.option("--snapshot", is_flag=True, help="Print a single 3D frame and exit.")
def explain(target: str, custom_input: Optional[str], snapshot: bool) -> None:
    """Visualize ONLY the problem statement & examples in 3D by problem ID (no code needed)."""
    viz.callback(
        target=target,
        custom_input=custom_input,
        testcase=0,
        mode="auto",
        view="problem",
        step=0,
        snapshot=snapshot,
        projection=None,
    )


@main.command()
@click.argument("file", type=click.Path(path_type=Path))
@click.option("-i", "--input", "custom_input", default=None, help="Custom test input (overrides sample testcase).")
def test(file: Path, custom_input: Optional[str]) -> None:
    """Run your solution against LeetCode sample/custom test cases."""
    client = LeetCodeClient()
    try:
        slug, qid, lang, code = _resolve_file_target(client, file)
        if custom_input is not None:
            data_input = custom_input.replace("\\n", "\n")
        else:
            detail = client.get_question(slug)
            data_input = detail.sample_testcase or "\n".join(detail.example_testcases[:1])
        with console.status(f"Running LeetCode testcases for {slug} ({lang})..."):
            res = client.interpret_solution(
                slug=slug,
                question_id=qid,
                lang=lang,
                typed_code=code,
                data_input=data_input,
            )
    except (AuthenticationError, LeetCodeAPIError) as exc:
        raise click.ClickException(str(exc)) from exc

    _print_submission_result(res, is_submit=False)
    if not res.is_accepted:
        sys.exit(1)


@main.command()
@click.argument("file", type=click.Path(path_type=Path))
@click.option("--viz-on-fail/--no-viz-on-fail", default=True, help="Visualize failing testcase in 3D on Wrong Answer.")
def submit(file: Path, viz_on_fail: bool) -> None:
    """Submit your local solution file directly to LeetCode."""
    client = LeetCodeClient()
    try:
        slug, qid, lang, code = _resolve_file_target(client, file)
        with console.status(f"Submitting {slug} ({lang}) to LeetCode judge..."):
            res = client.submit_solution(
                slug=slug,
                question_id=qid,
                lang=lang,
                typed_code=code,
            )
    except (AuthenticationError, LeetCodeAPIError) as exc:
        raise click.ClickException(str(exc)) from exc

    _print_submission_result(res, is_submit=True)
    if not res.is_accepted:
        fail_input = res.last_testcase or res.input_formatted
        if viz_on_fail and fail_input and sys.stdin.isatty() and sys.stdout.isatty():
            if click.confirm("Visualize the failing testcase in 3D?", default=False):
                detail = _fetch_problem_with_fallback(client, slug)
                run_interactive_visualizer(detail, custom_input=fail_input)
        sys.exit(1)


@main.command()
@click.option("--lang", default="", help="Set default language (e.g. python3, cpp, golang, rust).")
@click.option("--editor", default="", help="Set preferred editor (e.g. nvim, vim).")
@click.option("--workspace", default="", help="Set default workspace directory for picked problems.")
@click.option("--projection", type=click.Choice(["perspective", "isometric"]), default=None, help="Default 3D camera projection.")
def config(lang: str, editor: str, workspace: str, projection: Optional[str]) -> None:
    """View or update effective-code configuration."""
    cfg = load_config()
    changed = False
    if lang:
        cfg.language = normalize_lang(lang)
        changed = True
    if editor:
        cfg.editor = editor
        changed = True
    if workspace:
        cfg.workspace_dir = str(Path(workspace).expanduser())
        changed = True
    if projection:
        cfg.projection = projection
        changed = True
    if changed:
        path = save_config(cfg)
        console.print(f"[green]Updated config at {path}[/green]")

    table = Table(title="effective-code Configuration", show_header=False)
    table.add_row("Default Language", cfg.language)
    table.add_row("Editor", cfg.resolved_editor())
    table.add_row("Workspace Dir", cfg.workspace_dir or "(current directory)")
    table.add_row("3D Projection", cfg.projection)
    console.print(table)


@main.command(name="install-editor")
@click.option("--nvim", is_flag=True, help="Install Neovim plugin into ~/.config/nvim.")
@click.option("--vim", is_flag=True, help="Install Vim plugin into ~/.vim.")
def install_editor(nvim: bool, vim: bool) -> None:
    """Install Vim and/or Neovim plugin files so you can run effective-code inside your editor."""
    if not nvim and not vim:
        nvim = True
        vim = True

    repo_root = Path(__file__).resolve().parents[2]
    editors_dir = repo_root / "editors"
    if not editors_dir.exists():
        raise click.ClickException(f"Editor plugin directory not found at {editors_dir}")

    bin_file = get_config_dir(create=True) / "bin_path"
    bin_file.write_text(_resolve_launcher_bin() + "\n", encoding="utf-8")

    if nvim:
        nvim_dest = Path.home() / ".config" / "nvim"
        (nvim_dest / "lua" / "effective_code").mkdir(parents=True, exist_ok=True)
        (nvim_dest / "plugin").mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            editors_dir / "nvim" / "lua" / "effective_code" / "init.lua",
            nvim_dest / "lua" / "effective_code" / "init.lua",
        )
        shutil.copy2(
            editors_dir / "nvim" / "plugin" / "effective_code.lua",
            nvim_dest / "plugin" / "effective_code.lua",
        )
        console.print(f"[green]Installed Neovim plugin to {nvim_dest}[/green]")

    if vim:
        vim_dest = Path.home() / ".vim" / "plugin"
        vim_dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            editors_dir / "vim" / "plugin" / "effective_code.vim",
            vim_dest / "effective_code.vim",
        )
        console.print(f"[green]Installed Vim plugin to {vim_dest}[/green]")


if __name__ == "__main__":
    main()

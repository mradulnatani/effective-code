"""LeetCode GraphQL & REST API client, cookie auth helpers, and HTML parser."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import time
from typing import Any, Callable, Optional

from bs4 import BeautifulSoup
import requests

from .config import Credentials, get_cache_dir, load_credentials


LEETCODE_BASE_URL = "https://leetcode.com"
GRAPHQL_URL = f"{LEETCODE_BASE_URL}/graphql/"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


class LeetCodeAPIError(RuntimeError):
    """Raised when a LeetCode API request fails or returns an invalid payload."""


class AuthenticationError(LeetCodeAPIError):
    """Raised when authentication is missing, expired, or rejected."""


@dataclass
class ProblemSummary:
    question_id: str
    frontend_id: str
    title: str
    title_slug: str
    difficulty: str
    ac_rate: float = 0.0
    paid_only: bool = False
    status: Optional[str] = None
    topic_tags: list[str] = field(default_factory=list)


@dataclass
class CodeSnippet:
    lang: str
    lang_slug: str
    code: str


@dataclass
class ParsedProblemText:
    description: str
    examples: list[dict[str, str]]
    constraints: list[str]


@dataclass
class ProblemDetail:
    question_id: str
    frontend_id: str
    title: str
    title_slug: str
    difficulty: str
    content_html: str
    is_paid_only: bool = False
    topic_tags: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    example_testcases: list[str] = field(default_factory=list)
    sample_testcase: str = ""
    code_snippets: list[CodeSnippet] = field(default_factory=list)
    meta_data: dict[str, Any] = field(default_factory=dict)

    def snippet_for(self, lang_slug: str) -> Optional[CodeSnippet]:
        for snippet in self.code_snippets:
            if snippet.lang_slug == lang_slug:
                return snippet
        return None


@dataclass
class UserProfile:
    username: str
    is_signed_in: bool
    is_premium: bool = False
    total_solved: int = 0
    easy_solved: int = 0
    medium_solved: int = 0
    hard_solved: int = 0
    ranking: int = 0


@dataclass
class SubmissionResult:
    submission_id: str
    state: str
    status_msg: str
    status_code: int = 0
    run_success: bool = False
    runtime: str = ""
    memory: str = ""
    runtime_percentile: Optional[float] = None
    memory_percentile: Optional[float] = None
    total_correct: Optional[int] = None
    total_testcases: Optional[int] = None
    input_formatted: str = ""
    last_testcase: str = ""
    expected_output: str = ""
    code_output: Any = ""
    std_output: str = ""
    compile_error: str = ""
    runtime_error: str = ""
    full_compile_error: str = ""
    full_runtime_error: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def is_accepted(self) -> bool:
        return self.status_msg == "Accepted" or (
            self.run_success
            and self.total_correct is not None
            and self.total_testcases is not None
            and self.total_correct == self.total_testcases
        )


def parse_cookie_input(raw: str) -> tuple[str, str]:
    """Extract (LEETCODE_SESSION, csrftoken) from raw cookie string, cURL, or JSON."""
    text = raw.strip()
    if not text:
        return "", ""

    if text.startswith("{"):
        try:
            obj = json.loads(text)
            sess = str(obj.get("LEETCODE_SESSION") or obj.get("session") or "").strip()
            csrf = str(obj.get("csrftoken") or obj.get("csrf_token") or "").strip()
            if sess or csrf:
                return sess, csrf
        except json.JSONDecodeError:
            pass

    session_match = re.search(r"LEETCODE_SESSION=([^;\s'\"`]+)", text)
    csrf_match = re.search(r"csrftoken=([^;\s'\"`]+)", text)
    if not csrf_match:
        csrf_match = re.search(r"x-csrftoken\s*:\s*([^\s'\"`;]+)", text, re.IGNORECASE)

    return (
        session_match.group(1).strip() if session_match else "",
        csrf_match.group(1).strip() if csrf_match else "",
    )


def try_extract_firefox_cookies() -> Optional[tuple[str, str]]:
    """Best-effort read-only inspection of local Firefox cookies.sqlite for leetcode.com."""
    firefox_dir = Path.home() / ".mozilla" / "firefox"
    if not firefox_dir.exists():
        return None

    for sqlite_path in firefox_dir.glob("*/cookies.sqlite"):
        try:
            with tempfile.NamedTemporaryFile(suffix=".sqlite") as tmp:
                shutil.copy2(sqlite_path, tmp.name)
                conn = sqlite3.connect(f"file:{tmp.name}?mode=ro", uri=True)
                try:
                    rows = conn.execute(
                        "SELECT name, value FROM moz_cookies "
                        "WHERE host LIKE '%leetcode.com' AND name IN ('LEETCODE_SESSION', 'csrftoken')"
                    ).fetchall()
                finally:
                    conn.close()
            found = {name: value for name, value in rows}
            if found.get("LEETCODE_SESSION") and found.get("csrftoken"):
                return found["LEETCODE_SESSION"], found["csrftoken"]
        except (OSError, sqlite3.Error):
            continue
    return None


def _html_to_clean_text(content_html: str) -> str:
    """Render LeetCode HTML preserving inline text without splitting on <code>/<strong>."""
    soup = BeautifulSoup(content_html, "html.parser")
    for sup in soup.find_all("sup"):
        sup.replace_with(f"^{sup.get_text()}")
    for sub in soup.find_all("sub"):
        sub.replace_with(f"_{sub.get_text()}")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for code in soup.find_all("code"):
        if code.parent and code.parent.name != "pre":
            txt = code.get_text()
            if txt:
                code.replace_with(f"`{txt}`")
    for li in soup.find_all("li"):
        li_txt = re.sub(r"[ \t\r\n]+", " ", li.get_text()).strip()
        li.replace_with(f"\n• {li_txt}")
    for pre in soup.find_all("pre"):
        pre_lines = [ln.rstrip() for ln in pre.get_text().replace("\xa0", " ").splitlines()]
        pre.replace_with("\n" + "\n".join(pre_lines).strip() + "\n\n")
    for block in soup.find_all(["p", "div", "h1", "h2", "h3", "h4", "blockquote"]):
        block_txt = block.get_text().replace("\xa0", " ")
        # Preserve intentional newlines inside pre-like blocks while collapsing HTML source wraps
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in block_txt.splitlines()]
        joined = "\n".join(ln for ln in lines if ln)
        block.replace_with(f"\n\n{joined}\n\n" if joined else "\n")

    raw_text = soup.get_text().replace("\xa0", " ")
    cleaned_lines: list[str] = []
    prev_blank = False
    for line in raw_text.splitlines():
        norm = re.sub(r"[ \t]+", " ", line).strip()
        if not norm:
            if not prev_blank and cleaned_lines:
                cleaned_lines.append("")
            prev_blank = True
        else:
            cleaned_lines.append(norm)
            prev_blank = False
    return "\n".join(cleaned_lines).strip()


def parse_problem_html(content_html: str) -> ParsedProblemText:
    """Convert LeetCode HTML problem statement into clean description, examples, and constraints."""
    if not content_html:
        return ParsedProblemText(description="", examples=[], constraints=[])

    full_text = _html_to_clean_text(content_html)

    # Split into description / examples / constraints sections
    example_split = re.split(r"\n+(?=Example\s+\d+:)", full_text, maxsplit=1)
    description = example_split[0].strip()
    rest = example_split[1] if len(example_split) > 1 else ""

    constraints: list[str] = []
    if "Constraints:" in full_text:
        before_constraints, after_constraints = full_text.split("Constraints:", 1)
        if not rest:
            description = before_constraints.strip()
        else:
            rest = rest.split("Constraints:", 1)[0].strip()
        for raw_c in after_constraints.splitlines():
            item = raw_c.strip().lstrip("•-*").strip()
            if not item:
                continue
            constraints.append(item)

    examples: list[dict[str, str]] = []
    if rest:
        chunks = re.split(r"(?=Example\s+\d+:)", rest)
        for chunk in chunks:
            chunk = chunk.strip()
            if not chunk:
                continue
            header_match = re.match(r"^(Example\s+\d+:)", chunk)
            title = header_match.group(1) if header_match else "Example"
            inp = _extract_field(chunk, "Input:", ("Output:", "Explanation:"))
            out = _extract_field(chunk, "Output:", ("Explanation:",))
            exp = _extract_field(chunk, "Explanation:", ())
            examples.append(
                {
                    "title": title,
                    "input": inp,
                    "output": out,
                    "explanation": exp,
                    "raw": chunk,
                }
            )

    return ParsedProblemText(description=description, examples=examples, constraints=constraints)


def _extract_field(text: str, marker: str, stop_markers: tuple[str, ...]) -> str:
    idx = text.find(marker)
    if idx == -1:
        return ""
    start = idx + len(marker)
    end = len(text)
    for stop in stop_markers:
        s_idx = text.find(stop, start)
        if s_idx != -1 and s_idx < end:
            end = s_idx
    return text[start:end].strip()


class LeetCodeClient:
    """HTTP client for LeetCode GraphQL queries and REST submission endpoints."""

    def __init__(
        self,
        credentials: Optional[Credentials] = None,
        session: Optional[requests.Session] = None,
        timeout: float = 20.0,
    ) -> None:
        self.credentials = credentials if credentials is not None else load_credentials()
        self.http = session or requests.Session()
        self.timeout = timeout
        self._id_map_path = get_cache_dir() / "id_map.json"

    def _headers(self, referer: str = f"{LEETCODE_BASE_URL}/problemset/") -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Origin": LEETCODE_BASE_URL,
            "Referer": referer,
            "User-Agent": DEFAULT_USER_AGENT,
        }
        if self.credentials.csrf_token:
            headers["x-csrftoken"] = self.credentials.csrf_token
        cookies = []
        if self.credentials.csrf_token:
            cookies.append(f"csrftoken={self.credentials.csrf_token}")
        if self.credentials.session:
            cookies.append(f"LEETCODE_SESSION={self.credentials.session}")
        if cookies:
            headers["Cookie"] = "; ".join(cookies)
        return headers

    def graphql(
        self,
        query: str,
        variables: Optional[dict[str, Any]] = None,
        operation_name: Optional[str] = None,
        referer: str = f"{LEETCODE_BASE_URL}/problemset/",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"query": query, "variables": variables or {}}
        if operation_name:
            payload["operationName"] = operation_name

        try:
            resp = self.http.post(
                GRAPHQL_URL,
                json=payload,
                headers=self._headers(referer=referer),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise LeetCodeAPIError(f"Network error contacting LeetCode: {exc}") from exc

        if resp.status_code in (401, 403):
            raise AuthenticationError(
                f"LeetCode rejected authentication (HTTP {resp.status_code}). "
                "Please refresh your session with `effective-code login`."
            )
        if resp.status_code >= 400:
            raise LeetCodeAPIError(f"LeetCode GraphQL returned HTTP {resp.status_code}: {resp.text[:200]}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise LeetCodeAPIError(f"Invalid JSON from LeetCode: {resp.text[:200]}") from exc

        if data.get("errors"):
            msgs = "; ".join(str(e.get("message", e)) for e in data["errors"])
            raise LeetCodeAPIError(f"LeetCode GraphQL error: {msgs}")
        return data.get("data", {})

    def verify_auth(self) -> UserProfile:
        """Verify active credentials and fetch basic user stats."""
        if not self.credentials.is_authenticated:
            raise AuthenticationError("Not logged in. Run `effective-code login` first.")

        query = """
        query userProfileStatus {
          userStatus {
            userId
            username
            isSignedIn
            isPremium
          }
        }
        """
        data = self.graphql(query, operation_name="userProfileStatus")
        status = data.get("userStatus") or {}
        if not status.get("isSignedIn"):
            raise AuthenticationError("Session expired or invalid. Run `effective-code login`.")

        username = status.get("username") or ""
        profile = UserProfile(
            username=username,
            is_signed_in=True,
            is_premium=bool(status.get("isPremium", False)),
        )

        if username:
            stats_query = """
            query userPublicProfile($username: String!) {
              matchedUser(username: $username) {
                profile {
                  ranking
                }
                submitStatsGlobal {
                  acSubmissionNum {
                    difficulty
                    count
                  }
                }
              }
            }
            """
            try:
                stats_data = self.graphql(
                    stats_query,
                    variables={"username": username},
                    operation_name="userPublicProfile",
                )
                matched = stats_data.get("matchedUser") or {}
                profile.ranking = int((matched.get("profile") or {}).get("ranking") or 0)
                ac_nums = (matched.get("submitStatsGlobal") or {}).get("acSubmissionNum") or []
                for entry in ac_nums:
                    diff = entry.get("difficulty")
                    count = int(entry.get("count") or 0)
                    if diff == "All":
                        profile.total_solved = count
                    elif diff == "Easy":
                        profile.easy_solved = count
                    elif diff == "Medium":
                        profile.medium_solved = count
                    elif diff == "Hard":
                        profile.hard_solved = count
            except LeetCodeAPIError:
                pass

        return profile

    def list_problems(
        self,
        *,
        difficulty: Optional[str] = None,
        tag: Optional[str] = None,
        status: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 25,
        skip: int = 0,
    ) -> tuple[int, list[ProblemSummary]]:
        """Query the LeetCode problem catalog with optional filters."""
        filters: dict[str, Any] = {}
        if difficulty:
            filters["difficulty"] = difficulty.upper()
        if tag:
            filters["tags"] = [tag.lower()]
        if status:
            filters["status"] = status.upper()
        if search:
            filters["searchKeywords"] = search

        query = """
        query problemsetQuestionList($categorySlug: String, $limit: Int, $skip: Int, $filters: QuestionListFilterInput) {
          problemsetQuestionList: questionList(
            categorySlug: $categorySlug
            limit: $limit
            skip: $skip
            filters: $filters
          ) {
            total: totalNum
            questions: data {
              questionId
              frontendQuestionId: questionFrontendId
              title
              titleSlug
              difficulty
              acRate
              isPaidOnly
              status
              topicTags {
                name
                slug
              }
            }
          }
        }
        """
        data = self.graphql(
            query,
            variables={
                "categorySlug": "",
                "limit": limit,
                "skip": skip,
                "filters": filters,
            },
            operation_name="problemsetQuestionList",
        )
        plist = data.get("problemsetQuestionList") or {}
        total = int(plist.get("total") or 0)
        items: list[ProblemSummary] = []
        id_map = self._load_id_map()
        for q in plist.get("questions") or []:
            fid = str(q.get("frontendQuestionId") or q.get("questionId") or "")
            slug = q.get("titleSlug") or ""
            if fid and slug:
                id_map[fid] = slug
            items.append(
                ProblemSummary(
                    question_id=str(q.get("questionId") or fid),
                    frontend_id=fid,
                    title=q.get("title") or slug,
                    title_slug=slug,
                    difficulty=q.get("difficulty") or "Unknown",
                    ac_rate=float(q.get("acRate") or 0.0),
                    paid_only=bool(q.get("isPaidOnly", False)),
                    status=q.get("status"),
                    topic_tags=[t.get("slug") or t.get("name", "") for t in (q.get("topicTags") or [])],
                )
            )
        self._save_id_map(id_map)
        return total, items

    def get_daily_problem(self) -> tuple[str, ProblemSummary]:
        """Fetch today's LeetCode Daily Coding Challenge."""
        query = """
        query questionOfToday {
          activeDailyCodingChallengeQuestion {
            date
            link
            question {
              questionId
              frontendQuestionId: questionFrontendId
              title
              titleSlug
              difficulty
              acRate
              isPaidOnly
              status
              topicTags {
                name
                slug
              }
            }
          }
        }
        """
        data = self.graphql(query, operation_name="questionOfToday")
        daily = data.get("activeDailyCodingChallengeQuestion") or {}
        q = daily.get("question") or {}
        if not q:
            raise LeetCodeAPIError("Could not fetch today's daily challenge.")
        summary = ProblemSummary(
            question_id=str(q.get("questionId") or ""),
            frontend_id=str(q.get("frontendQuestionId") or q.get("questionId") or ""),
            title=q.get("title") or "",
            title_slug=q.get("titleSlug") or "",
            difficulty=q.get("difficulty") or "Unknown",
            ac_rate=float(q.get("acRate") or 0.0),
            paid_only=bool(q.get("isPaidOnly", False)),
            status=q.get("status"),
            topic_tags=[t.get("slug") or t.get("name", "") for t in (q.get("topicTags") or [])],
        )
        return str(daily.get("date") or ""), summary

    def _fetch_all_id_map(self) -> dict[str, str]:
        """Fetch full frontend_id -> title_slug mapping via LeetCode REST catalog."""
        url = f"{LEETCODE_BASE_URL}/api/problems/all/"
        try:
            resp = self.http.get(url, headers=self._headers(), timeout=self.timeout)
            if resp.status_code == 200:
                data = resp.json()
                id_map = self._load_id_map()
                for entry in data.get("stat_status_pairs") or []:
                    stat_obj = entry.get("stat") or {}
                    fid = stat_obj.get("frontend_question_id")
                    slug = stat_obj.get("question__title_slug")
                    if fid is not None and slug:
                        id_map[str(int(fid))] = str(slug)
                if id_map:
                    self._save_id_map(id_map)
                return id_map
        except (requests.RequestException, ValueError, TypeError):
            pass
        return {}

    def resolve_slug(self, identifier: str) -> str:
        """Resolve a numeric problem ID (e.g. '1', '#42'), URL, or title slug to a LeetCode titleSlug."""
        ident = identifier.strip().lower()
        if not ident:
            raise LeetCodeAPIError("Problem identifier cannot be empty.")

        # Handle full LeetCode problem URLs
        url_match = re.search(r"leetcode\.com/problems/([a-z0-9-]+)", ident)
        if url_match:
            return url_match.group(1)

        ident = ident.lstrip("#").strip("/")
        if not ident.isdigit():
            return ident

        num_key = str(int(ident))
        id_map = self._load_id_map()
        if num_key in id_map:
            return id_map[num_key]

        # Fetch full catalog map (fast 1-call lookup for all 3000+ IDs)
        full_map = self._fetch_all_id_map()
        if num_key in full_map:
            return full_map[num_key]

        # Fallback: GraphQL search with generous limit
        _, results = self.list_problems(search=num_key, limit=100)
        for item in results:
            if item.frontend_id == num_key:
                return item.title_slug
        raise LeetCodeAPIError(f"Could not find LeetCode problem with ID {num_key}.")

    def get_question(self, identifier: str) -> ProblemDetail:
        """Fetch full problem details, snippets, tags, and sample test cases."""
        slug = self.resolve_slug(identifier)
        query = """
        query questionData($titleSlug: String!) {
          question(titleSlug: $titleSlug) {
            questionId
            questionFrontendId
            title
            titleSlug
            content
            isPaidOnly
            difficulty
            exampleTestcaseList
            sampleTestCase
            hints
            metaData
            topicTags {
              name
              slug
            }
            codeSnippets {
              lang
              langSlug
              code
            }
          }
        }
        """
        data = self.graphql(
            query,
            variables={"titleSlug": slug},
            operation_name="questionData",
            referer=f"{LEETCODE_BASE_URL}/problems/{slug}/",
        )
        q = data.get("question")
        if not q:
            raise LeetCodeAPIError(f"Problem '{slug}' not found on LeetCode.")

        meta_raw = q.get("metaData") or "{}"
        try:
            meta_data = json.loads(meta_raw) if isinstance(meta_raw, str) else dict(meta_raw)
        except json.JSONDecodeError:
            meta_data = {}

        snippets = [
            CodeSnippet(
                lang=s.get("lang", ""),
                lang_slug=s.get("langSlug", ""),
                code=s.get("code", ""),
            )
            for s in (q.get("codeSnippets") or [])
        ]

        fid = str(q.get("questionFrontendId") or q.get("questionId") or "")
        if fid and q.get("titleSlug"):
            id_map = self._load_id_map()
            id_map[fid] = q["titleSlug"]
            self._save_id_map(id_map)

        return ProblemDetail(
            question_id=str(q.get("questionId") or ""),
            frontend_id=fid,
            title=q.get("title") or slug,
            title_slug=q.get("titleSlug") or slug,
            difficulty=q.get("difficulty") or "Unknown",
            content_html=q.get("content") or "",
            is_paid_only=bool(q.get("isPaidOnly", False)),
            topic_tags=[t.get("slug") or t.get("name", "") for t in (q.get("topicTags") or [])],
            hints=[BeautifulSoup(h, "html.parser").get_text(" ").strip() for h in (q.get("hints") or [])],
            example_testcases=list(q.get("exampleTestcaseList") or []),
            sample_testcase=str(q.get("sampleTestCase") or ""),
            code_snippets=snippets,
            meta_data=meta_data,
        )

    def interpret_solution(
        self,
        *,
        slug: str,
        question_id: str,
        lang: str,
        typed_code: str,
        data_input: str,
        on_poll: Optional[Callable[[str], None]] = None,
    ) -> SubmissionResult:
        """Run code against sample or custom test cases on LeetCode."""
        self._require_auth()
        url = f"{LEETCODE_BASE_URL}/problems/{slug}/interpret_solution/"
        payload = {
            "lang": lang,
            "question_id": str(question_id),
            "typed_code": typed_code,
            "data_input": data_input,
        }
        resp = self._post_judge(url, slug, payload)
        interpret_id = resp.get("interpret_id") or resp.get("submission_id")
        if not interpret_id:
            raise LeetCodeAPIError(f"Unexpected interpret response: {resp}")
        return self._poll_check(str(interpret_id), slug, on_poll=on_poll)

    def submit_solution(
        self,
        *,
        slug: str,
        question_id: str,
        lang: str,
        typed_code: str,
        on_poll: Optional[Callable[[str], None]] = None,
    ) -> SubmissionResult:
        """Submit final solution to LeetCode judge and poll until complete."""
        self._require_auth()
        url = f"{LEETCODE_BASE_URL}/problems/{slug}/submit/"
        payload = {
            "lang": lang,
            "question_id": str(question_id),
            "typed_code": typed_code,
        }
        resp = self._post_judge(url, slug, payload)
        submission_id = resp.get("submission_id")
        if not submission_id:
            raise LeetCodeAPIError(f"Unexpected submit response: {resp}")
        return self._poll_check(str(submission_id), slug, on_poll=on_poll)

    def _require_auth(self) -> None:
        if not self.credentials.is_authenticated:
            raise AuthenticationError(
                "LeetCode authentication required. Run `effective-code login` first."
            )

    def _post_judge(self, url: str, slug: str, payload: dict[str, Any]) -> dict[str, Any]:
        referer = f"{LEETCODE_BASE_URL}/problems/{slug}/"
        try:
            resp = self.http.post(
                url,
                json=payload,
                headers=self._headers(referer=referer),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise LeetCodeAPIError(f"Network error during submission: {exc}") from exc

        if resp.status_code in (401, 403):
            raise AuthenticationError(
                "LeetCode rejected session/CSRF token. Run `effective-code login` to refresh."
            )
        if resp.status_code == 429:
            raise LeetCodeAPIError("Rate-limited by LeetCode. Please wait a few seconds and retry.")
        if resp.status_code >= 400:
            raise LeetCodeAPIError(f"LeetCode judge returned HTTP {resp.status_code}: {resp.text[:250]}")

        try:
            return resp.json()
        except ValueError as exc:
            raise LeetCodeAPIError(f"Invalid JSON from judge: {resp.text[:200]}") from exc

    def _poll_check(
        self,
        job_id: str,
        slug: str,
        *,
        on_poll: Optional[Callable[[str], None]] = None,
        max_attempts: int = 30,
        poll_interval: float = 0.8,
    ) -> SubmissionResult:
        url = f"{LEETCODE_BASE_URL}/submissions/detail/{job_id}/check/"
        referer = f"{LEETCODE_BASE_URL}/problems/{slug}/"

        for _ in range(max_attempts):
            try:
                resp = self.http.get(
                    url,
                    headers=self._headers(referer=referer),
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                raise LeetCodeAPIError(f"Polling error: {exc}") from exc

            if resp.status_code in (401, 403):
                raise AuthenticationError("Session expired while polling submission result.")
            if resp.status_code >= 400:
                raise LeetCodeAPIError(f"Check endpoint returned HTTP {resp.status_code}")

            data = resp.json()
            state = str(data.get("state") or "")
            if on_poll:
                on_poll(state or "PENDING")
            if state == "SUCCESS":
                return SubmissionResult(
                    submission_id=job_id,
                    state=state,
                    status_msg=str(data.get("status_msg") or "Unknown"),
                    status_code=int(data.get("status_code") or 0),
                    run_success=bool(data.get("run_success", False)),
                    runtime=str(data.get("status_runtime") or ""),
                    memory=str(data.get("status_memory") or ""),
                    runtime_percentile=data.get("runtime_percentile"),
                    memory_percentile=data.get("memory_percentile"),
                    total_correct=data.get("total_correct"),
                    total_testcases=data.get("total_testcases"),
                    input_formatted=str(data.get("input_formatted") or data.get("input") or ""),
                    last_testcase=str(data.get("last_testcase") or ""),
                    expected_output=str(data.get("expected_output") or ""),
                    code_output=data.get("code_output", data.get("code_answer", "")),
                    std_output=str(data.get("std_output") or ""),
                    compile_error=str(data.get("compile_error") or ""),
                    runtime_error=str(data.get("runtime_error") or ""),
                    full_compile_error=str(data.get("full_compile_error") or ""),
                    full_runtime_error=str(data.get("full_runtime_error") or ""),
                    raw=data,
                )
            time.sleep(poll_interval)

        raise LeetCodeAPIError(f"Timed out waiting for LeetCode judge (job {job_id}).")

    def _load_id_map(self) -> dict[str, str]:
        if not self._id_map_path.exists():
            return {}
        try:
            return json.loads(self._id_map_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_id_map(self, id_map: dict[str, str]) -> None:
        try:
            self._id_map_path.parent.mkdir(parents=True, exist_ok=True)
            self._id_map_path.write_text(json.dumps(id_map, indent=2), encoding="utf-8")
        except OSError:
            pass

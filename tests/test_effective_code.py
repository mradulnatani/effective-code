"""Unit and integration tests for effective-code."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from click.testing import CliRunner
from cryptography.hazmat.primitives import hashes, padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from effective_code.browser_auth import (
    BrowserCookies,
    _read_chromium_db,
    _read_firefox_db,
    decrypt_chromium_cookie,
)

from effective_code.catalog import BUILTIN_PROBLEMS
from effective_code.cli import build_editor_command, main as cli_main
from effective_code.config import (
    Credentials,
    clear_credentials,
    load_credentials,
    save_credentials,
)
from effective_code.diagram3d import (
    render_3d_array_blocks,
    render_3d_binary_tree,
    render_3d_elevation_bars,
    render_3d_grid,
    render_3d_hashmap,
    render_3d_linked_list,
    strip_ansi,
)
from effective_code.dsa_visualizer import (
    build_viz_plan,
    detect_viz_mode,
    parse_testcase_values,
    render_snapshot,
)
from effective_code.leetcode_api import (
    AuthenticationError,
    LeetCodeClient,
    parse_cookie_input,
    parse_problem_html,
)
from effective_code.renderer3d import Box3D, Camera, Line3D, Renderer3D, Scene3D, Vec3
from effective_code.tracer import trace_python_solution
from effective_code.workspace import create_solution_file, read_solution_file


class FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self) -> dict:
        return self._payload


class TestConfigAndAuthParsing(unittest.TestCase):
    def test_parse_cookie_variants(self) -> None:
        raw_hdr = "Cookie: csrftoken=abc123; LEETCODE_SESSION=sess_xyz; other=1"
        s, c = parse_cookie_input(raw_hdr)
        self.assertEqual(s, "sess_xyz")
        self.assertEqual(c, "abc123")

        curl_cmd = "curl 'https://leetcode.com/graphql' -H 'cookie: LEETCODE_SESSION=tok99; csrftoken=cs77'"
        s2, c2 = parse_cookie_input(curl_cmd)
        self.assertEqual(s2, "tok99")
        self.assertEqual(c2, "cs77")

        json_raw = '{"LEETCODE_SESSION": "j_sess", "csrftoken": "j_csrf"}'
        s3, c3 = parse_cookie_input(json_raw)
        self.assertEqual(s3, "j_sess")
        self.assertEqual(c3, "j_csrf")

    def test_credentials_permissions_and_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_cfg = os.environ.get("XDG_CONFIG_HOME")
            old_sess = os.environ.get("LEETCODE_SESSION")
            old_csrf = os.environ.get("LEETCODE_CSRF_TOKEN")
            try:
                os.environ["XDG_CONFIG_HOME"] = tmp
                os.environ.pop("LEETCODE_SESSION", None)
                os.environ.pop("LEETCODE_CSRF_TOKEN", None)

                path = save_credentials(Credentials(session="s1", csrf_token="c1", username="alice"))
                mode = stat.S_IMODE(path.stat().st_mode)
                self.assertEqual(mode, 0o600)

                loaded = load_credentials()
                self.assertEqual(loaded.session, "s1")
                self.assertEqual(loaded.csrf_token, "c1")
                self.assertEqual(loaded.username, "alice")

                os.environ["LEETCODE_SESSION"] = "env_s"
                overridden = load_credentials()
                self.assertEqual(overridden.session, "env_s")
                self.assertEqual(overridden.csrf_token, "c1")

                clear_credentials()
                self.assertFalse(path.exists())
            finally:
                if old_cfg is not None:
                    os.environ["XDG_CONFIG_HOME"] = old_cfg
                else:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                if old_sess is not None:
                    os.environ["LEETCODE_SESSION"] = old_sess
                else:
                    os.environ.pop("LEETCODE_SESSION", None)
                if old_csrf is not None:
                    os.environ["LEETCODE_CSRF_TOKEN"] = old_csrf
                else:
                    os.environ.pop("LEETCODE_CSRF_TOKEN", None)

    def test_parse_problem_html(self) -> None:
        parsed = parse_problem_html(BUILTIN_PROBLEMS["two-sum"].content_html)
        self.assertIn("Given an array of integers `nums` and an integer `target`", parsed.description)
        self.assertNotIn("\nnums\n", parsed.description)
        self.assertEqual(len(parsed.examples), 1)
        self.assertIn("nums = [2,7,11,15]", parsed.examples[0]["input"])
        self.assertEqual(parsed.examples[0]["output"], "[0,1]")
        self.assertTrue(len(parsed.constraints) >= 1)


class TestLeetCodeAPIClient(unittest.TestCase):
    def test_verify_auth_and_submit_polling(self) -> None:
        mock_http = MagicMock()
        mock_http.post.side_effect = [
            FakeResponse(200, {"data": {"userStatus": {"username": "student1", "isSignedIn": True, "isPremium": False}}}),
            FakeResponse(200, {"data": {"matchedUser": {"profile": {"ranking": 12000}, "submitStatsGlobal": {"acSubmissionNum": [{"difficulty": "All", "count": 42}, {"difficulty": "Easy", "count": 30}, {"difficulty": "Medium", "count": 10}, {"difficulty": "Hard", "count": 2}]}}}}),
            FakeResponse(200, {"submission_id": "999001"}),
        ]
        mock_http.get.side_effect = [
            FakeResponse(200, {"state": "PENDING"}),
            FakeResponse(200, {
                "state": "SUCCESS",
                "status_msg": "Accepted",
                "run_success": True,
                "status_runtime": "34 ms",
                "status_memory": "16.5 MB",
                "runtime_percentile": 92.4,
                "memory_percentile": 88.1,
                "total_correct": 57,
                "total_testcases": 57,
            }),
        ]

        creds = Credentials(session="sess_abc", csrf_token="csrf_def")
        client = LeetCodeClient(credentials=creds, session=mock_http)

        profile = client.verify_auth()
        self.assertEqual(profile.username, "student1")
        self.assertEqual(profile.total_solved, 42)

        res = client.submit_solution(
            slug="two-sum",
            question_id="1",
            lang="python3",
            typed_code="class Solution: pass",
        )
        self.assertTrue(res.is_accepted)
        self.assertEqual(res.runtime, "34 ms")
        self.assertEqual(res.total_correct, 57)

        # Verify CSRF & Cookie headers were sent
        submit_call_kwargs = mock_http.post.call_args_list[-1].kwargs
        self.assertEqual(submit_call_kwargs["headers"]["x-csrftoken"], "csrf_def")
        self.assertIn("LEETCODE_SESSION=sess_abc", submit_call_kwargs["headers"]["Cookie"])

    def test_resolve_slug_via_all_problems_api_and_url(self) -> None:
        mock_http = MagicMock()
        mock_http.get.return_value = FakeResponse(
            200,
            {
                "stat_status_pairs": [
                    {"stat": {"frontend_question_id": 10, "question__title_slug": "regular-expression-matching"}},
                    {"stat": {"frontend_question_id": 121, "question__title_slug": "best-time-to-buy-and-sell-stock"}},
                ]
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            old_cache = os.environ.get("XDG_CACHE_HOME")
            try:
                os.environ["XDG_CACHE_HOME"] = tmp
                client = LeetCodeClient(credentials=Credentials(), session=mock_http)
                self.assertEqual(client.resolve_slug("10"), "regular-expression-matching")
                self.assertEqual(client.resolve_slug("#121"), "best-time-to-buy-and-sell-stock")
                self.assertEqual(
                    client.resolve_slug("https://leetcode.com/problems/regular-expression-matching/description/"),
                    "regular-expression-matching",
                )
            finally:
                if old_cache is not None:
                    os.environ["XDG_CACHE_HOME"] = old_cache
                else:
                    os.environ.pop("XDG_CACHE_HOME", None)

    def test_requires_auth_for_submit(self) -> None:
        client = LeetCodeClient(credentials=Credentials())
        with self.assertRaises(AuthenticationError):
            client.submit_solution(slug="two-sum", question_id="1", lang="python3", typed_code="pass")


class TestWorkspaceAndEditorFiles(unittest.TestCase):
    def test_create_and_read_solution_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            prob = BUILTIN_PROBLEMS["two-sum"]
            path = create_solution_file(prob, "python3", Path(tmp))
            self.assertTrue(path.exists())
            self.assertEqual(path.name, "0001-two-sum.py")
            raw_text = path.read_text(encoding="utf-8")
            self.assertIn("--- Description ---", raw_text)
            self.assertIn("--- Examples ---", raw_text)
            self.assertIn(":EcodeTest", raw_text)
            self.assertIn(":EcodeSubmit", raw_text)

            meta, code = read_solution_file(path)
            self.assertIsNotNone(meta)
            assert meta is not None
            self.assertEqual(meta.slug, "two-sum")
            self.assertEqual(meta.question_id, "1")
            self.assertEqual(meta.lang, "python3")
            self.assertIn("def twoSum", code)
            self.assertNotIn("@effective-code:", code)
            self.assertNotIn("--- Description ---", code)

            nvim_cmd = build_editor_command("nvim", path)
            joined_nvim = " ".join(nvim_cmd)
            self.assertIn("rtp^=", joined_nvim)
            self.assertIn("show(", joined_nvim)
            self.assertNotIn(".viz(", joined_nvim)
            vim_cmd = build_editor_command("vim", path)
            self.assertIn("effective_code.vim", " ".join(vim_cmd))
            self.assertIn("EcodeShow", " ".join(vim_cmd))


class TestRenderer3DAndDSAVisualizer(unittest.TestCase):
    def test_renderer3d_produces_ansi_frames_both_projections(self) -> None:
        scene = Scene3D(
            boxes=[
                Box3D(Vec3(0, 1.0, 0), Vec3(1.0, 2.0, 1.0), (80, 140, 255), label="val=5"),
                Box3D(Vec3(1.5, 0.8, 0), Vec3(1.0, 1.6, 1.0), (45, 200, 245), alpha=0.5, label="+2"),
            ],
            lines=[Line3D(Vec3(0, 2.1, 0), Vec3(1.5, 1.7, 0), (255, 210, 75), arrow=True)],
        )
        renderer = Renderer3D(80, 20)
        for mode in ("perspective", "isometric"):
            lines = renderer.render(scene, Camera(mode=mode))
            self.assertEqual(len(lines), 20)
            joined = "\n".join(lines)
            self.assertIn("\x1b[", joined)
            self.assertIn("val=5", joined)

    def test_all_builtin_problems_build_3d_steps(self) -> None:
        for slug, prob in BUILTIN_PROBLEMS.items():
            plan = build_viz_plan(prob)
            self.assertGreater(len(plan.steps), 0, f"No steps for {slug}")
            snap = render_snapshot(prob, step_index=0, cols=90, rows=28)
            self.assertIn(prob.title, snap)
            self.assertIn("effective-code", snap)

    def test_auto_mode_detection_and_testcase_parsing(self) -> None:
        vals = parse_testcase_values("[1,2,3]\n9\ntrue")
        self.assertEqual(vals, [[1, 2, 3], 9, True])

        self.assertEqual(detect_viz_mode(BUILTIN_PROBLEMS["trapping-rain-water"], [[0, 1, 0, 2]]), "water")
        self.assertEqual(detect_viz_mode(BUILTIN_PROBLEMS["invert-binary-tree"], [[4, 2, 7]]), "tree")
        self.assertEqual(detect_viz_mode(BUILTIN_PROBLEMS["number-of-islands"], [[["1", "0"]]]), "grid")
        self.assertEqual(detect_viz_mode(BUILTIN_PROBLEMS["reverse-linked-list"], [[1, 2, 3]]), "linked-list")
        self.assertEqual(detect_viz_mode(BUILTIN_PROBLEMS["coin-change"], [[1, 2, 5], 11]), "dp")
        self.assertEqual(detect_viz_mode(BUILTIN_PROBLEMS["binary-search"], [[-1, 0, 3], 3]), "binary-search")
        self.assertEqual(detect_viz_mode(BUILTIN_PROBLEMS["merge-intervals"], [[[1, 3], [2, 6]]]), "intervals")


class TestCLI(unittest.TestCase):
    def test_viz_snapshot_and_pick_commands(self) -> None:
        runner = CliRunner()
        story_res = runner.invoke(cli_main, ["viz", "trapping-rain-water", "--view", "problem", "--snapshot", "--step", "1"])
        self.assertEqual(story_res.exit_code, 0, story_res.output)
        self.assertIn("Problem Story 2/3", story_res.output)

        res = runner.invoke(cli_main, ["viz", "trapping-rain-water", "--view", "algorithm", "--snapshot", "--step", "4"])
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertIn("Trapping Rain Water", res.output)
        self.assertIn("Step 4:", res.output)

        by_id_res = runner.invoke(cli_main, ["explain", "42", "--snapshot"])
        self.assertEqual(by_id_res.exit_code, 0, by_id_res.output)
        self.assertIn("Trapping Rain Water", by_id_res.output)

        empty_plan = build_viz_plan(BUILTIN_PROBLEMS["two-sum"], custom_input="[]\n0")
        self.assertGreater(len(empty_plan.steps), 0)

        show_res = runner.invoke(cli_main, ["show", "two-sum", "--plain"])
        self.assertEqual(show_res.exit_code, 0, show_res.output)
        self.assertIn("# #1 Two Sum (Easy)", show_res.output)
        self.assertIn("Given an array of integers `nums` and an integer `target`", show_res.output)

        list_res = runner.invoke(cli_main, ["list", "--plain", "--page", "1", "--limit", "5"])
        self.assertEqual(list_res.exit_code, 0, list_res.output)
        self.assertIn("LeetCode Problems", list_res.output)

        with tempfile.TemporaryDirectory() as tmp:
            pick_res = runner.invoke(cli_main, ["pick", "two-sum", "--lang", "cpp", "--dir", tmp])
            self.assertEqual(pick_res.exit_code, 0, pick_res.output)
            self.assertTrue((Path(tmp) / "0001-two-sum.cpp").exists())

    def test_login_cookie_no_verify_and_logout(self) -> None:
        runner = CliRunner()
        with tempfile.TemporaryDirectory() as tmp:
            env = {"XDG_CONFIG_HOME": tmp}
            res = runner.invoke(
                cli_main,
                ["login", "--cookie", "LEETCODE_SESSION=abc; csrftoken=xyz", "--no-verify"],
                env=env,
            )
            self.assertEqual(res.exit_code, 0, res.output)
            self.assertTrue((Path(tmp) / "effective-code" / "credentials.json").exists())

            out_res = runner.invoke(cli_main, ["logout"], env=env)
            self.assertEqual(out_res.exit_code, 0, out_res.output)
            self.assertFalse((Path(tmp) / "effective-code" / "credentials.json").exists())

    def test_install_editor_copies_vim_and_nvim_plugins(self) -> None:
        runner = CliRunner()
        with tempfile.TemporaryDirectory() as fake_home:
            res = runner.invoke(cli_main, ["install-editor"], env={"HOME": fake_home})
            self.assertEqual(res.exit_code, 0, res.output)
            self.assertTrue((Path(fake_home) / ".config" / "nvim" / "lua" / "effective_code" / "init.lua").exists())
            self.assertTrue((Path(fake_home) / ".config" / "nvim" / "plugin" / "effective_code.lua").exists())
            self.assertTrue((Path(fake_home) / ".vim" / "plugin" / "effective_code.vim").exists())

    def test_login_auto_detects_browser_cookies(self) -> None:
        runner = CliRunner()
        with tempfile.TemporaryDirectory() as tmp:
            with patch(
                "effective_code.cli.find_leetcode_cookies",
                return_value=[BrowserCookies("chrome", "Default", "auto_sess", "auto_csrf")],
            ):
                res = runner.invoke(
                    cli_main,
                    ["login", "--no-verify"],
                    env={"XDG_CONFIG_HOME": tmp},
                )
            self.assertEqual(res.exit_code, 0, res.output)
            self.assertIn("chrome/Default", res.output)
            creds_text = (Path(tmp) / "effective-code" / "credentials.json").read_text(encoding="utf-8")
            self.assertIn("auto_sess", creds_text)
            self.assertIn("auto_csrf", creds_text)


def _encrypt_test_chromium_cookie(
    value: str,
    host_key: str,
    *,
    prefix: bytes = b"v10",
    password: bytes = b"peanuts",
    prepend_host_digest: bool = False,
) -> bytes:
    key = PBKDF2HMAC(algorithm=hashes.SHA1(), length=16, salt=b"saltysalt", iterations=1).derive(password)
    payload = value.encode("utf-8")
    if prepend_host_digest:
        payload = hashlib.sha256(host_key.encode("utf-8")).digest() + payload
    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(payload) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(b" " * 16))
    enc = cipher.encryptor()
    return prefix + enc.update(padded) + enc.finalize()


class TestBrowserCookieExtraction(unittest.TestCase):
    def test_decrypt_chromium_v10_v11_and_v24_digest(self) -> None:
        enc_v10 = _encrypt_test_chromium_cookie("sess_v10_abc", ".leetcode.com", prefix=b"v10", password=b"peanuts")
        self.assertEqual(decrypt_chromium_cookie(enc_v10, ".leetcode.com"), "sess_v10_abc")

        enc_v11_v24 = _encrypt_test_chromium_cookie(
            "csrf_v11_xyz",
            ".leetcode.com",
            prefix=b"v11",
            password=b"keyring_secret_pw",
            prepend_host_digest=True,
        )
        self.assertEqual(
            decrypt_chromium_cookie(enc_v11_v24, ".leetcode.com", db_version=24, keyring_password=b"keyring_secret_pw"),
            "csrf_v11_xyz",
        )

    def test_read_chromium_and_firefox_sqlite_dbs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            chrome_db = Path(tmp) / "Cookies"
            conn = sqlite3.connect(chrome_db)
            conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO meta VALUES ('version', '24')")
            conn.execute(
                "CREATE TABLE cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, last_access_utc INTEGER)"
            )
            conn.execute(
                "INSERT INTO cookies VALUES (?, ?, ?, ?, ?)",
                (
                    ".leetcode.com",
                    "LEETCODE_SESSION",
                    "",
                    _encrypt_test_chromium_cookie(
                        "chrome_sess_123", ".leetcode.com", prefix=b"v11", password=b"ring_pw", prepend_host_digest=True
                    ),
                    200,
                ),
            )
            conn.execute(
                "INSERT INTO cookies VALUES (?, ?, ?, ?, ?)",
                (
                    ".leetcode.com",
                    "csrftoken",
                    "",
                    _encrypt_test_chromium_cookie(
                        "chrome_csrf_456", ".leetcode.com", prefix=b"v11", password=b"ring_pw", prepend_host_digest=True
                    ),
                    200,
                ),
            )
            conn.commit()
            conn.close()

            bc = _read_chromium_db(chrome_db, "chrome", "Chrome Safe Storage", keyring_password=b"ring_pw")
            self.assertIsNotNone(bc)
            assert bc is not None
            self.assertEqual(bc.session, "chrome_sess_123")
            self.assertEqual(bc.csrf_token, "chrome_csrf_456")

            ff_db = Path(tmp) / "cookies.sqlite"
            fconn = sqlite3.connect(ff_db)
            fconn.execute("CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT, lastAccessed INTEGER)")
            fconn.execute("INSERT INTO moz_cookies VALUES ('.leetcode.com', 'LEETCODE_SESSION', 'ff_sess', 100)")
            fconn.execute("INSERT INTO moz_cookies VALUES ('.leetcode.com', 'csrftoken', 'ff_csrf', 100)")
            fconn.commit()
            fconn.close()

            fbc = _read_firefox_db(ff_db, "firefox")
            self.assertIsNotNone(fbc)
            assert fbc is not None
            self.assertEqual(fbc.session, "ff_sess")
            self.assertEqual(fbc.csrf_token, "ff_csrf")


class TestUserTracerAndCrispDiagrams(unittest.TestCase):
    def test_crisp_3d_diagrams_contain_readable_values(self) -> None:
        arr_txt = strip_ansi("\n".join(render_3d_array_blocks([2, 7, 11], pointers={1: ["i"]}, roles={1: "active"})))
        self.assertIn("2", arr_txt)
        self.assertIn("▼i", arr_txt)

        elev_txt = strip_ansi("\n".join(render_3d_elevation_bars([0, 2, 0, 2], trapped=[0, 0, 2, 0], pointers={2: ["L"]})))
        self.assertIn("≈≈", elev_txt)

        hm_txt = strip_ansi("\n".join(render_3d_hashmap({2: 0, 7: 1}, highlight_key=2)))
        self.assertIn("2→0", hm_txt)

        ll_txt = strip_ansi("\n".join(render_3d_linked_list([1, 2, 3], arrows_reversed={0}, pointers={1: ["curr"]})))
        self.assertIn("◀─", ll_txt)
        self.assertIn("▼curr", ll_txt)

        tree_txt = strip_ansi("\n".join(render_3d_binary_tree([4, 2, 7, 1, 3], active_idx=1)))
        self.assertIn("[4]", tree_txt)
        self.assertIn("[2]", tree_txt)

        grid_txt = strip_ansi("\n".join(render_3d_grid([["1", "0"], ["0", "1"]], cursor=(0, 0))))
        self.assertIn("3D Isometric Grid", grid_txt)

    def test_trace_user_solution_passing_wrong_answer_and_crash(self) -> None:
        prob = BUILTIN_PROBLEMS["two-sum"]
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Passing solution
            ok_file = Path(tmp) / "ok.py"
            ok_file.write_text(
                "class Solution:\n"
                "    def twoSum(self, nums, target):\n"
                "        seen = {}\n"
                "        for i, num in enumerate(nums):\n"
                "            diff = target - num\n"
                "            if diff in seen:\n"
                "                return [seen[diff], i]\n"
                "            seen[num] = i\n",
                encoding="utf-8",
            )
            tr_ok = trace_python_solution(ok_file, prob, [[2, 7, 11, 15], 9])
            self.assertTrue(tr_ok.is_correct)
            self.assertEqual(tr_ok.actual_output, [0, 1])
            self.assertGreater(len(tr_ok.events), 3)

            # 2. Wrong Answer solution (tracked as two-sum)
            wa_file = Path(tmp) / "0001-two-sum.py"
            wa_file.write_text(
                "class Solution:\n"
                "    def twoSum(self, nums, target):\n"
                "        return [0, 2]\n",
                encoding="utf-8",
            )
            tr_wa = trace_python_solution(wa_file, prob, [[2, 7, 11, 15], 9])
            self.assertFalse(tr_wa.is_correct)
            self.assertIn("Wrong Answer", tr_wa.events[-1].error)

            # 3. Runtime crash (IndexError)
            bug_file = Path(tmp) / "bug.py"
            bug_file.write_text(
                "class Solution:\n"
                "    def twoSum(self, nums, target):\n"
                "        x = nums[99]\n"
                "        return [0, x]\n",
                encoding="utf-8",
            )
            tr_bug = trace_python_solution(bug_file, prob, [[2, 7, 11, 15], 9])
            self.assertIn("IndexError", tr_bug.error_message)
            self.assertTrue(any("IndexError" in ev.error for ev in tr_bug.events))

            # 4. Snapshot CLI on user file includes problem statement + user code trace
            runner = CliRunner()
            snap_res = runner.invoke(cli_main, ["viz", str(wa_file), "--view", "trace", "--snapshot"])
            self.assertEqual(snap_res.exit_code, 0, snap_res.output)
            clean_out = strip_ansi(snap_res.output)
            self.assertIn("Two Sum", clean_out)
            self.assertIn("Your Solution Execution", clean_out)
            self.assertIn("Wrong Answer", clean_out)

            snap_wide = render_snapshot(prob, step_index=0, cols=110, rows=30)
            clean_wide = strip_ansi(snap_wide)
            self.assertIn("PROBLEM STATEMENT", clean_wide)
            self.assertIn("INPUT ANATOMY", clean_wide)
            self.assertIn("Legend:", clean_wide)
            self.assertIn("│", clean_wide)

            rain_goal = strip_ansi(render_snapshot(BUILTIN_PROBLEMS["trapping-rain-water"], step_index=1, cols=115, rows=34))
            self.assertIn("Total = 6", rain_goal)
            self.assertIn("≈≈", rain_goal)


if __name__ == "__main__":
    unittest.main()

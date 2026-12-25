"""Unit tests for x_algorithm_watch."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import x_algorithm_watch as watch  # noqa: E402

SAMPLE_PARAMS_RS = """// mirrored from config; param!(FakeComment, f64, "fake", 1.0);
/* block comment with param!(FakeBlock, i32, "fake_block", 2); */
use xai_feature_switches::param;

param!(ReplyWeight, f64, "rust_home_mixer_reply_weight", 5.0);
param!(
    QuoteWeight,
    f64,
    "rust_home_mixer_quote_weight",
    7.0,
);
param!(
    NotInterestedWeight,
    f64,
    "rust_home_mixer_not_interested_weight",
    -61.8
);
param!(
    CompletionMinVideoDurationMs,
    i32,
    "rust_home_mixer_completion_min_video_duration_ms",
    30_000
);
param!(
    EnableAuthorDiversity,
    bool,
    "rust_home_mixer_enable_author_diversity",
    true
);
param!(
    DisableSomething,
    bool,
    "rust_home_mixer_disable_something",
    false
);
param!(
    UserDebiasHeads,
    String,
    "rust_home_mixer_user_debias_heads",
    "fav,reply,retweet,quote"
);
"""

SAMPLE_THREAD_PY = """
class ThreadRenderer:
    @classmethod
    def _render_signals(cls, post):
        lines = []
        user = post.user
        if user:
            if user.has_missing_client_events is not None:
                lines.append(
                    f"  - Has Missing Client Events: {user.has_missing_client_events}"
                )
            if user.tfe_top_country:
                lines.append(f"  - TFE Top Country: {user.tfe_top_country}")
            if user.follower_count is not None:
                lines.append(f"  - Follower Count: {user.follower_count}")
        if post.is_pasted is not None:
            lines.append(f"  - Reply Was Pasted: {post.is_pasted}")
        return lines

    @classmethod
    def _render_other(cls):
        return f"  - Should Be Ignored: {1}"
"""

SAMPLE_LOGGED_PY = """
import logging

logger = logging.getLogger(__name__)

class TaskRankReplies:
    @classmethod
    async def _exec_with_post(cls, ctx, post):
        user = post.user
        logger.info(
            f"[task_rank_replies] {post.id=} "
            f"is_pasted={post.is_pasted} "
            f"user_agent={post.user_agent!r} "
            f"composition_source={post.composition_source!r} "
            f"app_attestation_status={post.app_attestation_status!r} "
            f"has_risky_user_safety_label={user.has_risky_user_safety_label if user else None} "
            f"num_legit_blocks_received_last_24hrs={user.num_legit_blocks_received_last_24hrs if user else None}"
        )
"""


def _write_fixture_repo(root: Path, params_rs: str, thread_py: str, logged_py: str) -> None:
    files = {
        watch.PARAMS_PATH: params_rs,
        watch.SIGNALS_PATH: thread_py,
        watch.LOGGED_FIELDS_PATH: logged_py,
    }
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


class ParseTests(unittest.TestCase):
    def test_parse_params_variants_and_comments(self) -> None:
        parsed = watch.parse_params(SAMPLE_PARAMS_RS)
        by_name = {item["name"]: item for item in parsed}

        self.assertEqual(len(parsed), 7)
        self.assertNotIn("FakeComment", by_name)
        self.assertNotIn("FakeBlock", by_name)
        self.assertEqual(by_name["ReplyWeight"]["value"], 5.0)
        self.assertEqual(by_name["QuoteWeight"]["value"], 7.0)
        self.assertEqual(by_name["NotInterestedWeight"]["value"], -61.8)
        self.assertEqual(by_name["CompletionMinVideoDurationMs"]["value"], 30000)
        self.assertIs(by_name["EnableAuthorDiversity"]["value"], True)
        self.assertIs(by_name["DisableSomething"]["value"], False)
        self.assertEqual(
            by_name["UserDebiasHeads"]["value"],
            "fav,reply,retweet,quote",
        )

    def test_parse_signals_only_from_render_signals(self) -> None:
        signals = watch.parse_signals(SAMPLE_THREAD_PY)
        self.assertEqual(
            signals,
            [
                "Has Missing Client Events",
                "TFE Top Country",
                "Follower Count",
                "Reply Was Pasted",
            ],
        )

    def test_parse_logged_fields_preserves_order(self) -> None:
        fields = watch.parse_logged_fields(SAMPLE_LOGGED_PY)
        self.assertEqual(
            fields,
            [
                "is_pasted",
                "user_agent",
                "composition_source",
                "app_attestation_status",
                "has_risky_user_safety_label",
                "num_legit_blocks_received_last_24hrs",
            ],
        )


class DiffTests(unittest.TestCase):
    def test_diff_detects_added_removed_changed_and_numeric_equality(self) -> None:
        previous = {
            "params": [
                {"name": "QuoteWeight", "type": "f64", "switch": "sw_quote", "value": 7},
                {"name": "ReplyWeight", "type": "f64", "switch": "sw_reply", "value": 5.0},
                {"name": "OldWeight", "type": "f64", "switch": "sw_old", "value": 1.0},
            ],
            "signals": ["Follower Count", "Old Signal"],
            "logged_fields": ["is_pasted", "old_field"],
        }
        current = {
            "params": [
                {"name": "QuoteWeight", "type": "f64", "switch": "sw_quote", "value": 7.0},
                {"name": "ReplyWeight", "type": "f64", "switch": "sw_reply", "value": 9.5},
                {"name": "NewWeight", "type": "bool", "switch": "sw_new", "value": True},
            ],
            "signals": ["Follower Count", "New Signal"],
            "logged_fields": ["is_pasted", "new_field"],
        }
        diff = watch.diff_snapshots(previous, current)
        self.assertFalse(diff["baseline"])
        self.assertTrue(diff["has_changes"])
        self.assertEqual([p["name"] for p in diff["params"]["added"]], ["NewWeight"])
        self.assertEqual([p["name"] for p in diff["params"]["removed"]], ["OldWeight"])
        self.assertEqual(len(diff["params"]["changed"]), 1)
        self.assertEqual(diff["params"]["changed"][0]["name"], "ReplyWeight")
        self.assertEqual(diff["params"]["changed"][0]["old"], 5.0)
        self.assertEqual(diff["params"]["changed"][0]["new"], 9.5)
        self.assertEqual(diff["signals"]["added"], ["New Signal"])
        self.assertEqual(diff["signals"]["removed"], ["Old Signal"])
        self.assertEqual(diff["logged_fields"]["added"], ["new_field"])
        self.assertEqual(diff["logged_fields"]["removed"], ["old_field"])


class CliTests(unittest.TestCase):
    def _run_main(self, argv: list[str]) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = watch.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_md_json_baseline_diff_and_fail_on_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            state = root / "state.json"
            _write_fixture_repo(repo, SAMPLE_PARAMS_RS, SAMPLE_THREAD_PY, SAMPLE_LOGGED_PY)

            code, out, err = self._run_main(
                ["--repo-dir", str(repo), "--state", str(state), "--fail-on-change"]
            )
            self.assertEqual(code, 0, err)
            self.assertTrue(state.exists())
            self.assertIn("## Ranking parameters (vm-ranker/params.rs)", out)
            self.assertIn("Baseline saved.", out)
            self.assertIn("QuoteWeight", out)
            self.assertIn("-61.8", out)

            code, out, err = self._run_main(
                [
                    "--repo-dir",
                    str(repo),
                    "--state",
                    str(state),
                    "--format",
                    "json",
                    "--fail-on-change",
                ]
            )
            self.assertEqual(code, 0, err)
            payload = json.loads(out)
            self.assertFalse(payload["changes"]["baseline"])
            self.assertFalse(payload["changes"]["has_changes"])

            updated_params = SAMPLE_PARAMS_RS.replace("7.0,", "8.5,")
            _write_fixture_repo(repo, updated_params, SAMPLE_THREAD_PY, SAMPLE_LOGGED_PY)

            code, out, err = self._run_main(
                [
                    "--repo-dir",
                    str(repo),
                    "--state",
                    str(state),
                    "--diff-only",
                    "--no-save",
                    "--fail-on-change",
                ]
            )
            self.assertEqual(code, 2, err)
            self.assertIn("7.0 -> 8.5", out)
            self.assertNotIn("| Parameter | Type |", out)

            code, out, err = self._run_main(
                ["--repo-dir", str(repo), "--state", str(state), "--fail-on-change"]
            )
            self.assertEqual(code, 2, err)
            self.assertIn("Changed `QuoteWeight`: 7.0 -> 8.5", out)

    def test_missing_file_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = self._run_main(["--repo-dir", tmp])
            self.assertEqual(code, 1)
            self.assertIn("Missing tracked file", err)

    def test_cli_subprocess_version(self) -> None:
        result = subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "x_algorithm_watch.py"), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn(watch.__version__, result.stdout)


if __name__ == "__main__":
    unittest.main()

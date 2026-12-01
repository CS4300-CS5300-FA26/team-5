"""Tests for production-release.sh against a fake Heroku API (a fake `curl` on PATH)."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "production-release.sh"

# Newest first, like the API. v30 failed, so it never became current.
RELEASES = [
    {"id": "r30", "version": 30, "status": "failed", "slug": {"id": "s30"}},
    {"id": "r29", "version": 29, "status": "succeeded", "slug": {"id": "s29"}},
    {"id": "r28", "version": 28, "status": "succeeded", "slug": {"id": "s28"}},
]

FAKE_CURL = r"""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if os.environ.get("FAKE_FAIL"):
    sys.exit("curl: (22) The requested URL returned error: 503")
url = args[-1]
if "POST" in args:
    print(json.dumps({"id": "r-new", "version": 31, "description": "Rollback to v28"}))
elif url.endswith("/releases"):
    live = os.environ["FAKE_LIVE"]
    releases = json.loads(os.environ["FAKE_RELEASES"])
    print(json.dumps([dict(r, current=r["id"] == live) for r in releases]))
elif "/slugs/" in url:
    print(json.dumps({"commit": "commit-of-" + url.rsplit("/", 1)[1]}))
else:
    sys.exit("unexpected URL " + url)
"""


class ProductionReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        fake_bin = self.tmp / "bin"
        fake_bin.mkdir()
        curl = fake_bin / "curl"
        curl.write_text(FAKE_CURL)
        curl.chmod(0o755)
        self.log = self.tmp / "curl.log"
        self.outputs = self.tmp / "github_output"
        self.env = {
            "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
            "HEROKU_API_KEY": "fake-key",
            "HEROKU_APP": "fake-app",
            "GITHUB_OUTPUT": str(self.outputs),
            "FAKE_LOG": str(self.log),
            "FAKE_RELEASES": json.dumps(RELEASES),
        }

    def run_script(self, *args, live="r28", fail=False):
        self.log.write_text("")
        self.outputs.write_text("")
        env = dict(self.env, FAKE_LIVE=live)
        if fail:
            env["FAKE_FAIL"] = "1"
        return subprocess.run(
            ["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, check=False
        )

    def step_outputs(self):
        lines = self.outputs.read_text().splitlines()
        return dict(line.split("=", 1) for line in lines)

    def posts(self):
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        return [call for call in calls if "POST" in call]

    def test_live_skips_failed_release_and_saves_current_one(self):
        result = self.run_script("live", live="r28")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.step_outputs(),
            {"release_id": "r28", "version": "28", "commit": "commit-of-s28"},
        )
        self.assertEqual(self.posts(), [])

    def test_rollback_does_nothing_when_saved_release_is_still_live(self):
        # The new release command failed, so Heroku never switched releases.
        result = self.run_script("rollback", "r28", live="r28")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.step_outputs(), {"rolled_back": "false"})
        self.assertEqual(self.posts(), [])

    def test_rollback_restores_saved_release_when_new_one_is_live(self):
        result = self.run_script("rollback", "r28", live="r29")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.step_outputs(), {"rolled_back": "true"})
        [post] = self.posts()
        self.assertEqual(json.loads(post[post.index("-d") + 1]), {"release": "r28"})
        self.assertTrue(post[-1].endswith("/apps/fake-app/releases"))
        self.assertIn("::warning::", result.stdout)

    def test_api_failure_fails_without_rolling_back(self):
        for args in (["live"], ["rollback", "r28"]):
            with self.subTest(args=args):
                result = self.run_script(*args, live="r29", fail=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.step_outputs(), {})
                self.assertEqual(self.posts(), [])

    def test_no_current_release_fails(self):
        result = self.run_script("live", live="none")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No current release", result.stderr)
        self.assertEqual(self.step_outputs(), {})


if __name__ == "__main__":
    unittest.main()

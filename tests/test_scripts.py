"""Behaviour tests for the repo scripts.

Runs scripts/check.sh and scripts/install-skills.sh the way a user
would, against a temporary destination. Nothing outside the temp
directory is written.
"""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run(
        args, cwd=ROOT, capture_output=True, text=True, timeout=300
    )


class CheckScriptTest(unittest.TestCase):
    def test_check_sh_passes_on_this_repo(self):
        result = run("bash", "scripts/check.sh")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("OK: checks passed", result.stdout)


class InstallSkillsTest(unittest.TestCase):
    def test_list_shows_presets(self):
        result = run("bash", "scripts/install-skills.sh", "--list")
        self.assertEqual(result.returncode, 0, result.stderr)
        for preset in ("default", "web-app", "android", "vps-ops", "agent-research"):
            self.assertIn(preset, result.stdout)

    def test_unknown_preset_fails(self):
        result = run("bash", "scripts/install-skills.sh", "no-such-preset")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no such preset", result.stderr)

    def test_dry_run_copies_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "skills"
            result = run(
                "bash", "scripts/install-skills.sh", "default",
                "--dest", str(dest), "--dry-run",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("would copy", result.stdout)
            self.assertFalse(dest.exists())

    def test_install_is_idempotent_and_writes_manifest(self):
        preset_names = [
            line.strip()
            for line in (ROOT / "presets" / "default.list").read_text().splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "skills"
            first = run(
                "bash", "scripts/install-skills.sh", "default", "--dest", str(dest)
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            for name in preset_names:
                self.assertTrue((dest / name / "SKILL.md").is_file(), name)
            manifest = dest / ".installed-default"
            self.assertTrue(manifest.is_file())
            self.assertEqual(
                len(manifest.read_text().splitlines()), len(preset_names)
            )

            second = run(
                "bash", "scripts/install-skills.sh", "default", "--dest", str(dest)
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("0 copied", second.stdout)


if __name__ == "__main__":
    unittest.main()

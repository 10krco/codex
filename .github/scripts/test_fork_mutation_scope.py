import contextlib
import subprocess
import tempfile
import unittest
from pathlib import Path

from fork_mutation_scope import changed_packages, scheduled_baseline


class ScheduledBaselineTest(unittest.TestCase):
    def test_most_recent_prior_scheduled_success(self):
        def run(number, event="schedule", conclusion="success", branch="main"):
            return {
                "run_number": number,
                "head_sha": str(number),
                "event": event,
                "head_branch": branch,
                "conclusion": conclusion,
            }

        pages = [
            {
                "workflow_runs": [
                    run(12),
                    run(11),
                    run(10, event="workflow_dispatch"),
                    run(9, conclusion="failure"),
                    run(8, conclusion="cancelled"),
                    run(7, branch="other"),
                    run(5),
                ]
            },
            {"workflow_runs": [run(6), run(4)]},
        ]
        self.assertEqual(scheduled_baseline(pages, 11), "6")
        self.assertIsNone(scheduled_baseline(pages, 4))
        self.assertIsNone(scheduled_baseline([{"workflow_runs": []}], 11))


class ChangedPackagesTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve()
        self.enterContext(contextlib.chdir(self.root))
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.com")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *args):
        return subprocess.check_output(["git", *args]).decode().strip()

    def write_file(self, name, contents):
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "Fixture")
        return self.git("rev-parse", "HEAD")

    def metadata(self, members):
        return {
            "workspace_members": [name for name, _ in members],
            "packages": [
                {
                    "id": name,
                    "name": name,
                    "manifest_path": str(self.root / path / "Cargo.toml"),
                }
                for name, path in members
            ],
        }

    def test_unchanged_workspace(self):
        self.write_file("codex-rs/Cargo.toml", "[workspace]")
        self.write_file("codex-rs/a/Cargo.toml", "[package]")
        baseline = self.commit()
        metadata = self.metadata([("a", "codex-rs/a")])
        self.assertEqual(changed_packages(baseline, baseline, self.root, metadata), [])
        self.write_file("codex-rs/Cargo.toml", "[workspace]\nresolver = '3'")
        self.assertEqual(
            changed_packages(baseline, self.commit(), self.root, metadata), []
        )

    def test_longest_owner_move_deletion_and_new_package(self):
        self.write_file("codex-rs/a/Cargo.toml", "[package]")
        self.write_file("codex-rs/a/nested/Cargo.toml", "[package]")
        self.write_file("codex-rs/a/nested/move.rs", "move")
        self.write_file("codex-rs/a/obsolete/Cargo.toml", "[package]")
        self.write_file("codex-rs/a/obsolete/removed.rs", "removed")
        self.write_file("codex-rs/deletion/Cargo.toml", "[package]")
        self.write_file("codex-rs/deletion/old.rs", "old")
        self.write_file("codex-rs/used/Cargo.toml", "[package]")
        self.write_file("codex-rs/used/main.rs", "old")
        baseline = self.commit()

        self.write_file("codex-rs/new/Cargo.toml", "[package]")
        Path("codex-rs/a/nested/move.rs").rename("codex-rs/new/moved\nfile.rs")
        self.git("rm", "-qr", "codex-rs/a/obsolete")
        self.git("rm", "-q", "codex-rs/deletion/old.rs")
        self.write_file("codex-rs/used/main.rs", "modified")
        metadata = self.metadata(
            [
                ("a", "codex-rs/a"),
                ("nested", "codex-rs/a/nested"),
                ("new", "codex-rs/new"),
                ("deletion", "codex-rs/deletion"),
                ("used", "codex-rs/used"),
            ]
        )
        self.assertEqual(
            changed_packages(baseline, self.commit(), self.root, metadata),
            ["deletion", "nested", "new", "used"],
        )

    def test_missing_and_non_ancestor_baseline_fails(self):
        self.write_file("file", "first")
        baseline = self.commit()
        self.write_file("file", "second")
        descendant = self.commit()
        with self.assertRaises(subprocess.CalledProcessError):
            changed_packages(descendant, baseline, self.root, self.metadata([]))
        with self.assertRaises(subprocess.CalledProcessError):
            changed_packages("1" * 40, baseline, self.root, self.metadata([]))

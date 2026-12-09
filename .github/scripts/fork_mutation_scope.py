"""Select workspace packages changed since the previous successful scheduled run."""

import json
import os
import re
import subprocess
from pathlib import Path, PurePosixPath


def output(*args):
    return subprocess.check_output(args)


def scheduled_baseline(pages, run_number):
    runs = (
        run
        for page in pages
        for run in page["workflow_runs"]
        if run["run_number"] < run_number
        and run["head_branch"] == "main"
        and run["event"] == "schedule"
        and run["conclusion"] == "success"
    )
    previous = max(runs, key=lambda run: run["run_number"], default=None)
    return previous["head_sha"] if previous else None


def changed_packages(baseline, head, root, metadata):
    if not re.fullmatch(r"[0-9a-f]{40}", baseline):
        raise ValueError(f"Invalid baseline commit: {baseline!r}")
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", baseline, head],
        check=True,
    )

    member_ids = set(metadata["workspace_members"])
    owners = {
        PurePosixPath(
            Path(package["manifest_path"]).parent.relative_to(root).as_posix()
        ): package["name"]
        for package in metadata["packages"]
        if package["id"] in member_ids
    }
    # Disable rename detection so Git always reports both ends of a move.
    diff = ("git", "diff", "--no-renames", "--name-only", "-z")
    deleted_manifests = {
        path.parent
        for raw_path in output(*diff, "--diff-filter=D", baseline, head).split(b"\0")
        if raw_path
        and (path := PurePosixPath(os.fsdecode(raw_path))).name == "Cargo.toml"
        and path.parent not in owners
    }
    packages = set()
    for raw_path in output(*diff, baseline, head).split(b"\0"):
        if not raw_path:
            continue
        for parent in PurePosixPath(os.fsdecode(raw_path)).parents:
            if parent in deleted_manifests:
                break
            if parent in owners:
                packages.add(owners[parent])
                break
    return sorted(packages)


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    run_number = int(os.environ["GITHUB_RUN_NUMBER"])
    head = os.environ["GITHUB_SHA"]
    pages = json.loads(
        output(
            "gh",
            "api",
            "--paginate",
            "--slurp",
            f"repos/{repository}/actions/workflows/nightly.yml/runs"
            "?branch=main&event=schedule&status=success&per_page=100",
        )
    )
    baseline = scheduled_baseline(pages, run_number)
    packages = []
    if baseline:
        root = Path(
            os.fsdecode(output("git", "rev-parse", "--show-toplevel")).rstrip("\n")
        )
        metadata = json.loads(
            output(
                "cargo",
                "metadata",
                "--no-deps",
                "--locked",
                "--format-version",
                "1",
                "--manifest-path",
                "codex-rs/Cargo.toml",
            )
        )
        packages = changed_packages(baseline, head, root, metadata)
        print(
            f"Mutation range {baseline}..{head}: {', '.join(packages) or '(no packages)'}"
        )
    else:
        print("No previous successful scheduled run. Skipping mutation testing.")

    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        print(f"packages={json.dumps(packages)}", file=stream)


if __name__ == "__main__":
    main()

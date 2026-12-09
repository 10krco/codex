# Developing on the 10krco fork

Open integration pull requests against `10krco/codex:main`. Install the
Development System and Tiber plugins, start with `nix develop` from the
repository root, and run `lefthook install pre-commit` once per clone. The
hook checks formatting, runs workspace Clippy, and runs ordinary workspace
tests. Clippy reports warnings and fails on lints the workspace explicitly
denies. The fork task board is on `origin/tiber`.

The hook uses Codex's Bazel targets to build V8 and its Rust binding from
the same pinned source. For ordinary workspace tests, Bazel also builds the
Voice SDK and runtime. It reuses build outputs on later runs. On NixOS,
Bazel and the tests run in a Nix filesystem environment that provides
the standard paths used by the build and test fixtures.
On Linux, the test process masks personal skills so installed skills do
not affect snapshots. Workspace tests enable the V8 proof-of-concept
sandbox feature to match the native V8 archive. From `nix develop`, run
`python3 scripts/fork-rust-check.py clippy` or
`python3 scripts/fork-rust-check.py test`.

GitHub runs `Verification (PR)` for changes to `main`. Formatting and workflow
lint use the locked Nix shell. Hosted Rust jobs use Codex's pinned Rust toolchain
and Ubuntu's native libraries so nested sandbox tests see standard system paths.
The native build jobs prefetch the pinned musl archive from Debian's mirror
and verify its SHA-256 before making it available to Bazel.
The nightly workflow compares the current `main` commit with the last successful
scheduled run and tests mutations in Cargo packages that own changed files.
The first scheduled run establishes the baseline. Follow-up scheduled
successes advance it.
Results for each package are in the workflow's `mutation-results` artifact.

## Sending a contribution upstream

Start from the upstream branch and select the product commits you want to send.
Use one or more explicit commit IDs in place of `<commit>`.

```sh
git fetch upstream main
git switch -c upstream/<topic> upstream/main
git cherry-pick <commit>
git log --oneline upstream/main..HEAD
git diff --stat upstream/main...HEAD
git diff upstream/main...HEAD
```

Review the full diff for fork CI, Development System settings, Lefthook,
documentation, and Nix changes intended only for the fork. Once the diff
contains the intended product changes, push the topic branch to `origin` and
open the PR against `openai/codex:main`.

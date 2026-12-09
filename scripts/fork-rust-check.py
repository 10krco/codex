"""Run the fork's local Rust gates with Codex's native build inputs."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOICE = ROOT / "third_party/voice/cargo_ci.py"
V8 = ROOT / ".github/scripts/rusty_v8_bazel.py"
V8_PLATFORMS = {
    "x86_64-unknown-linux-gnu": "linux_amd64",
    "aarch64-unknown-linux-gnu": "linux_arm64",
    "x86_64-apple-darwin": "macos_amd64",
    "aarch64-apple-darwin": "macos_arm64",
}


def configure_v8(target: str, env: dict[str, str], fhs: list[str]) -> None:
    archive = env.get("RUSTY_V8_ARCHIVE")
    binding = env.get("RUSTY_V8_SRC_BINDING_PATH")
    if archive and binding:
        return
    if archive or binding:
        raise SystemExit("Set RUSTY_V8_ARCHIVE and RUSTY_V8_SRC_BINDING_PATH together.")

    output = ROOT / "codex-rs/target/fork-v8-source" / target
    subprocess.run(
        [
            *fhs,
            sys.executable,
            str(V8),
            "stage-release-pair",
            "--platform",
            V8_PLATFORMS[target],
            "--target",
            target,
            "--output-dir",
            str(output),
            "--sandbox",
        ],
        env={**env, "CODEX_BAZEL_BIN": "bazelisk"},
        check=True,
    )
    profile = f"ptrcomp_sandbox_release_{target}"
    checksums = output / f"rusty_v8_{profile}.sha256"
    env["RUSTY_V8_ARCHIVE"] = str(output / f"librusty_v8_{profile}.a.gz")
    # The archive hash changes Cargo's build fingerprint when its path stays fixed.
    env["RUSTY_V8_ARCHIVE_SHA256"] = checksums.read_text(encoding="utf-8").split()[0]
    env["RUSTY_V8_SRC_BINDING_PATH"] = str(output / f"src_binding_{profile}.rs")


def run_voice_tests(
    command: list[str], target: str, env: dict[str, str], fhs: list[str]
) -> int:
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    bazel_options = ["--config=release", "--lockfile_mode=error"]
    if target.endswith("darwin"):
        bazel_options.append("--macos_minimum_os=14.0")
    subprocess.run(
        [
            *fhs,
            "bazelisk",
            "build",
            *bazel_options,
            f"--build_metadata=COMMIT_SHA={commit}",
            "//third_party/voice:native_sdk",
            "//third_party/voice:native_runtime",
        ],
        env=env,
        check=True,
    )
    platform = "macos" if target.endswith("darwin") else "linux"
    arch = target.split("-", 1)[0]
    native_dir = ROOT / "bazel-bin/third_party/voice"
    runtime = native_dir / f"native_runtime_{platform}_{arch}"
    sdk = runtime.with_name(f"{runtime.name}_sdk")
    with tempfile.TemporaryDirectory(prefix="codex-fork-voice-") as temp:
        staged = Path(temp) / "inputs"
        env_file = Path(temp) / "env"
        voice_env = {**env, "GITHUB_SHA": commit, "GITHUB_ENV": str(env_file)}
        subprocess.run(
            [
                sys.executable,
                str(VOICE),
                "stage",
                "--target",
                target,
                "--sdk",
                str(sdk),
                "--runtime",
                str(runtime),
                "--output",
                str(staged),
            ],
            env=voice_env,
            check=True,
        )
        subprocess.run(
            [
                sys.executable,
                str(VOICE),
                "configure",
                "--target",
                target,
                "--root",
                str(staged),
            ],
            env=voice_env,
            check=True,
        )
        env.update(line.split("=", 1) for line in env_file.read_text().splitlines())
        suffix = target.replace("-", "_")
        pkg_config_path = f"PKG_CONFIG_PATH_{suffix}"
        env[pkg_config_path] = os.pathsep.join(
            filter(None, (env[pkg_config_path], env.get("PKG_CONFIG_PATH")))
        )
        return subprocess.run(command, env=env, check=False).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("clippy", "test"))
    args = parser.parse_args()
    os.chdir(ROOT)
    os.environ["CODEX_REPO_ROOT"] = str(ROOT)

    target = subprocess.check_output(
        ["rustc", "--print", "host-tuple"], text=True
    ).strip()
    fhs = ["codex-fork-fhs"] if Path("/etc/NIXOS").exists() else []
    env = dict(os.environ)
    # Git hooks inherit checkout-specific variables that affect nested repositories.
    git_vars = subprocess.check_output(
        ["git", "rev-parse", "--local-env-vars"], text=True
    )
    for name in git_vars.splitlines():
        env.pop(name, None)
    configure_v8(target, env, fhs)
    command = ["just", args.check, "--workspace", "--locked"]
    if args.check == "test":
        # Keep terminal snapshots independent of the caller's output preferences.
        env.pop("NO_COLOR", None)
        env["INSTA_UPDATE"] = "no"
        if target.endswith("linux-gnu"):
            # The session importer fixtures exercise punctuation in paths under /tmp.
            env.pop("TMPDIR", None)

        # Match the sandboxed V8 artifact supplied to the entire workspace.
        command.extend(["--features", "codex-v8-poc/sandbox"])
        command = [*fhs, *command]
        skills = Path.home() / ".agents/skills"
        if target.endswith("linux-gnu") and skills.is_dir():
            # Test snapshots assume no host skills are installed.
            command = [
                "bwrap",
                "--dev-bind",
                "/",
                "/",
                "--tmpfs",
                str(skills),
                "--",
                *command,
            ]
        if not env.get("CODEX_TEST_VOICE_RUNTIME"):
            return run_voice_tests(command, target, env, fhs)
    return subprocess.run(command, env=env, check=False).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        print(error, file=sys.stderr)
        raise SystemExit(error.returncode)

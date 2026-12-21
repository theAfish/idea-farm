"""Optional Codex runner. Only the outer CLI has credentials and network access."""

import json
import os
import subprocess as sp
import sys
from pathlib import Path

home = Path.home()
research_cli = Path(os.environ.get("IDEA_FARM_CLI", home / ".local/bin/codex"))


def ro(src, dst):
    return ["--ro-bind", str(src), dst]


def command(mode, prompt, box, python, profile):
    model_flags = [
        "-c",
        "model=" + json.dumps(profile.get("model") or os.getenv("IDEA_FARM_MODEL", "gpt-6.3-astra")),
        "-c",
        "model_reasoning_effort="
        + json.dumps(profile.get("effort") or os.getenv("IDEA_FARM_EFFORT", "xhigh")),
    ]
    if not research_cli.is_file():
        sys.exit("Set IDEA_FARM_CLI to a native Linux Codex executable")
    cli = research_cli.resolve(strict=True)
    with cli.open("rb") as stream:
        native = stream.read(4) == b"\x7fELF"
    if not native:
        sys.exit("Set IDEA_FARM_CLI to the native Linux codex binary")
    tools = ro(cli, "/opt/cli/codex")
    helper = cli.with_name("codex-code-mode-host")
    if helper.is_file():
        tools += ro(helper, "/opt/cli/codex-code-mode-host")
    box = box + [
        *tools,
        "--dir",
        "/session",
        "--symlink",
        "/opt/cli/codex",
        "/opt/bin/codex-linux-sandbox",
        "--symlink",
        "/opt/cli/codex",
        "/opt/bin/apply_patch",
        *ro(Path(__file__).with_suffix(".toml"), "/session/config.toml"),
        "--setenv",
        "CODEX_HOME",
        "/session",
    ]
    test = ["--", "/opt/cli/codex", "sandbox", "-P", "research", "--", python]
    probe_box = box + ro(Path(__file__).with_suffix(".toml"), "/session/auth.json")
    if sp.call(probe_box + test + ["/project/engine/probe.py"], env={}):
        sys.exit("Codex sandbox check failed; no model session started.")
    if mode == "check-isolation":
        probe = sp.run(
            box + ["--", "/opt/cli/codex", *model_flags, "debug", "prompt-input", "check"],
            capture_output=True,
            env={},
            check=False,
        )
        if probe.returncode or b"Idea Farm" not in probe.stdout:
            sys.exit(
                "Could not confirm Codex loaded the lab instructions. "
                + probe.stderr.decode(errors="replace")[-500:]
            )
        print("Codex CLI loaded Idea Farm instructions without login or network", flush=True)
        return None
    auth = home / ".codex/auth.json"
    if not auth.is_file():
        sys.exit("WSL Codex login required")
    # Only the CLI's outer process needs the login and model connection.
    # The command profile denies auth.json and disables network. No host home or Windows disk is mounted.
    client = box + [
        "--share-net",
        *ro("/etc/ssl/certs", "/etc/ssl/certs"),
        *ro("/etc/resolv.conf", "/etc/resolv.conf"),
        *ro("/etc/hosts", "/etc/hosts"),
        *ro("/etc/nsswitch.conf", "/etc/nsswitch.conf"),
        *ro(auth, "/session/auth.json"),
        "--setenv",
        "TERM",
        os.environ.get("TERM", "xterm-256color"),
        "--",
        "/opt/cli/codex",
        "--strict-config",
        "-a",
        "never",
        *model_flags,
    ]
    if mode == "auto":
        client += ["exec", "--ephemeral", "--skip-git-repo-check", "--ignore-rules"]
    else:
        client += ["--no-daemon"]
    return client + [prompt]

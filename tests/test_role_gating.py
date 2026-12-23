"""The shared Claude settings skip the Hindsight hooks for short-lived roles and keep a lean thinking budget (#304).

Each hook command runs in a real shell against a sandbox HOME, with a fake `node` that records what it was given.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest

SHARED = json.loads((Path(__file__).resolve().parents[1] / "home/.claude/settings.shared.json").read_text())
HINDSIGHT = [
    hook["command"]
    for groups in SHARED["hooks"].values()
    for group in groups
    for hook in group["hooks"]
    if ".hindsight/" in hook["command"]
]
ROLE_VARS = ("AGENT_ROLE", "OMNIGENT_ROLE", "OMNI_ROLE")


def ran_node(command: str, tmp_path: Path, env: dict[str, str]) -> bool:
    dist = tmp_path / ".hindsight/coding-agents/dist"
    dist.mkdir(parents=True, exist_ok=True)
    for name in ("claude-sessionstart-hook.js", "claude-hook.js", "claude-stop-hook.js"):
        (dist / name).touch()
    node = tmp_path / "node"
    node.write_text('#!/bin/sh\ncat > "$HOME/ran"\n')
    node.chmod(0o755)
    marker = tmp_path / "ran"
    marker.unlink(missing_ok=True)
    base = {k: v for k, v in os.environ.items() if k not in ROLE_VARS}
    base |= {"HOME": str(tmp_path), "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    subprocess.run(["sh", "-c", command], input="payload", text=True, env=base | env, check=True)
    return marker.exists() and marker.read_text() == "payload"


def test_all_three_hindsight_hooks_are_covered():
    assert len(HINDSIGHT) == 3


@pytest.mark.parametrize("command", HINDSIGHT)
@pytest.mark.parametrize("var", ROLE_VARS)
@pytest.mark.parametrize("role", ["worker", "verifier", "cron"])
def test_short_lived_roles_skip_hindsight(command, var, role, tmp_path):
    assert not ran_node(command, tmp_path, {var: role})


@pytest.mark.parametrize("command", HINDSIGHT)
@pytest.mark.parametrize("env", [{}, {"AGENT_ROLE": "lead"}, {"AGENT_ROLE": "pm"}, {"OMNIGENT_ROLE": "cos"}])
def test_other_sessions_keep_hindsight(command, env, tmp_path):
    assert ran_node(command, tmp_path, env)


def test_thinking_budget_is_lean():
    assert SHARED["env"]["MAX_THINKING_TOKENS"] == "8000"

"""Install bounds its external commands: a hung one is killed with its children and reported."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from test_doctor import fake_tool, skill
from test_install_subsets import make_checkout


@pytest.fixture(params=["timeout", "python"])
def sandbox(tmp_path, request):
    """A checkout and a PATH of fakes, once with GNU timeout and once with the python3 fallback only."""
    repo, home = make_checkout(tmp_path)
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    # system dirs only, so no real brew or mise is run
    path = "/usr/bin:/bin"
    if request.param == "timeout":
        if not shutil.which("timeout", path=path):
            pytest.skip("no GNU timeout on this host")
    else:
        system = tmp_path / "system"
        system.mkdir()
        for tool in [*Path("/usr/bin").iterdir(), *Path("/bin").iterdir()]:
            if tool.name not in ("timeout", "gtimeout", "python3") and not (system / tool.name).is_symlink():
                (system / tool.name).symlink_to(tool)
        (system / "python3").symlink_to(sys.executable)
        path = str(system)
    env = {**os.environ, "HOME": str(home), "PATH": f"{fakes}:{path}", "DOTAGENTS_CMD_TIMEOUT": "1"}
    env.pop("AGENT_SKILLS_DIR", None)

    def install(*args):
        started = time.monotonic()
        result = subprocess.run(
            ["/bin/bash", str(repo / "bin/dotagents"), "install", "--no-pull", *args],
            env=env,
            input="not for any command\n",
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert time.monotonic() - started < 30, "install waited for the hung command"
        return result

    return repo, home, fakes, install


def hang(path, pids, before=""):
    """A command that hangs in a child process, recording the child's pid. `before` runs first."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{before}\nsleep 60 &\necho $! >> {pids}\nwait\n")
    path.chmod(0o755)


def assert_all_dead(pids):
    for pid in map(int, pids.read_text().split()):
        for _ in range(50):
            stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout
            if not stat.strip() or stat.strip().startswith("Z"):
                break
            time.sleep(0.1)
        else:
            pytest.fail(f"sleep {pid} outlived install")


def test_hung_pack_install_times_out_and_fails_install(sandbox, tmp_path):
    repo, _, fakes, install = sandbox
    pids = tmp_path / "pids"
    (repo / "apm.lock.yaml").write_text("pin: 1\n")
    hang(fakes / "mise", pids)
    result = install("--only", ".agents")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "WARNING: timed out after 1s: mise exec -- apm install --frozen" in result.stderr
    assert "could not install the pinned pack" in result.stderr
    assert_all_dead(pids)


@pytest.mark.parametrize(
    "hung, shown",
    [
        ("probe", "htool --version"),
        ("prefix", "brew --prefix"),
        ("upgrade", "brew upgrade htool"),
        ("mise", "mise use -g htool@latest"),
        ("install", "brew install htool"),
    ],
)
def test_hung_tool_step_times_out_and_counts_as_a_problem(sandbox, tmp_path, hung, shown):
    repo, _, fakes, install = sandbox
    pids = tmp_path / "pids"
    skill(repo / ".agents/skills", "demo", requires="htool>=2.0.0", scripts=["demo.sh"])
    # tmp_path is the brew prefix, so a fake htool on PATH counts as Homebrew's copy
    answers_prefix = f'[ "$1" = --prefix ] && {{ echo {tmp_path}; exit 0; }}'
    brew = fakes / "brew"
    brew_calls = tmp_path / "brew-calls"
    brew.write_text(f'#!/bin/sh\necho "$1" >> {brew_calls}\n{answers_prefix}\nexit 0\n')
    brew.chmod(0o755)
    if hung == "probe":
        hang(fakes / "htool", pids)
    elif hung == "prefix":
        hang(brew, pids)
        fake_tool(fakes, "htool", "2.0.0")
    elif hung == "upgrade":
        fake_tool(fakes, "htool", "1.0.0")
        hang(brew, pids, answers_prefix)
    elif hung == "mise":
        hang(fakes / "mise", pids)
    elif hung == "install":
        (fakes / "mise").write_text("#!/bin/sh\nexit 1\n")
        (fakes / "mise").chmod(0o755)
        hang(brew, pids, answers_prefix)
    result = install("--only", ".agents")

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"WARNING: timed out after 1s: {shown}" in result.stderr
    assert "0 validation problems" not in result.stdout
    if hung == "probe":
        assert "upgrade" not in brew_calls.read_text(), "upgraded a tool on a hung version probe"
    assert_all_dead(pids)


def test_hung_probe_of_a_newly_provided_tool_counts_as_a_problem(sandbox, tmp_path):
    repo, _, fakes, install = sandbox
    pids, hung_tool = tmp_path / "pids", tmp_path / "hung-tool"
    skill(repo / ".agents/skills", "demo", requires="htool", scripts=["demo.sh"])
    hang(hung_tool, pids)
    (fakes / "mise").write_text(f"#!/bin/sh\ncp {hung_tool} {fakes}/htool\n")
    (fakes / "mise").chmod(0o755)
    result = install("--only", ".agents")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "WARNING: timed out after 1s: htool --version" in result.stderr
    assert "PROVIDED:" not in result.stdout
    assert_all_dead(pids)


def test_hung_gh_quota_warns_without_failing_install(sandbox, tmp_path):
    repo, _, _, install = sandbox
    pids = tmp_path / "pids"
    script = repo / ".agents/skills/gh-quota/scripts/gh_quota.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "import pathlib, subprocess\n"
        "child = subprocess.Popen(['sleep', '60'])\n"
        f"pathlib.Path({str(pids)!r}).write_text(str(child.pid))\n"
        "child.wait()\n"
    )
    result = install("--only", ".local")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "WARNING: timed out after 1s: python3" in result.stderr
    assert "WARNING: gh-quota shim not installed" in result.stderr
    assert_all_dead(pids)


def test_fast_commands_read_no_stdin_and_succeed(sandbox):
    repo, _, fakes, install = sandbox
    (repo / "apm.lock.yaml").write_text("pin: 1\n")
    (fakes / "mise").write_text('#!/bin/sh\n[ -z "$(cat)" ] || exit 1\nmkdir -p .agents/skills\n')
    (fakes / "mise").chmod(0o755)
    result = install("--only", ".agents")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "INSTALLED: the pinned pack" in result.stdout
    assert "timed out" not in result.stderr

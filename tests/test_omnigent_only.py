import json
import shutil
import subprocess

import pytest

from test_install_subsets import ROOT

HOOK = ROOT / "home/.claude/hooks/omnigent-only.py"
RULES = ROOT / "home/.codex/rules/omnigent-only.rules"

DENIED = [
    "claude -p hi",
    "claude --print hi",
    "claude --model haiku -p hi",
    "/home/x/.local/bin/claude -p hi",
    "codex exec 'fix it'",
    "codex e hi",
    "codex review",
    "omp",
    "omp 'do the thing'",
    "omp commit",
    "gemini -p hi",
    "agy -p hi",
    "agy --prompt hi",
    "cd x && claude -p hi",
    "ls | claude -p hi",
    "FOO=1 claude -p hi",
    "env FOO=1 claude -p hi",
    "timeout 60 codex exec hi",
    "nohup omp hi &",
    "x=$(claude -p hi)",
    "bash -lc 'claude -p hi'",
    'sh -c "codex exec hi"',
    "true\nclaude -p hi",
    "(claude -p hi)",
    "echo `claude -p hi`",
    "# start the worker\nclaude -p go",
    "cd repo  # go\ncodex exec fix",
    "curl -s http://h/#x; claude -p hi",
    "echo ${#a[@]}; claude -p hi",
    "for i in 1; do claude -p hi; done",
    "while true; do codex exec x; done",
    "if true; then claude -p hi; fi",
    "{ claude -p hi; }",
    "! claude -p hi",
    "# don't forget\nclaude -p hi",
    "claude -p hi  # it's the reviewer",
    "cd repo  # let's go\ncodex exec fix",
    "git commit -m 'fix #12'  # don't amend\nclaude -p hi",
    "grep -n ' #' f  # it's a probe\nclaude -p hi",
    "command -p omp",
    'echo "one #\ntwo" # don\'t amend\nclaude -p hi',
]
ALLOWED = [
    "grep claude file",
    "grep -r 'claude -p' docs",
    "claude --version",
    "claude mcp list",
    "omp --version",
    "codex --version",
    "codex execpolicy check --rules r -- ls",
    "ls ~/.claude",
    "cat /usr/bin/claude",
    "echo 'claude -p hi'",
    "git commit -m 'run codex exec'",
    "agy agents",
    "gemini --version",
    "python3 omnigent_agent.py run claude t b r",
    "python3 omnigent_agent.py status s1",
    "cat > f <<'EOF'\nclaude -p hi\ncodex exec x\nEOF\necho done",
    "cat <<EOF\nomp\nEOF",
    "echo 'unbalanced",
    "cat <<<claude",
    "",
    "omp --upgrade-status",
    "omp safe-update",
    "omp config path",
    "claude mcp add srv -- docker run -i -p 8080:8080 img",
    "codex mcp add x -- server --mode e",
    "command -v omp",
    "command -v omp >/dev/null && omp --version",
    "if ! command -v omp >/dev/null 2>&1; then echo missing; fi",
    "! command -v omp",
    "command -pv omp",
    "command -pV omp",
]

KILL_DENIED = [
    "pkill -f 'local-ci --record'",
    "killall java",
    "pkill node",
    "pkill -9 node",
    "pkill -TERM -f gate-runner",
    "pkill -x java",
    "killall -9 java",
    "sudo pkill -f build",
    "cd x && pkill -f 'mise run'",
    "echo $(pkill -f gate)",
    "echo `pkill gate`",
    "true; pkill gate",
    "bash -c 'pkill -f gate'",
    "for p in a; do pkill $p; done",
    "pkill -u 1000 node",
    "pkill --signal TERM gate",
    "pkill -f gate-runner || true",
    "pkill -SIGKILL gate",
    "pkill -f -- 'local-ci --record'",
    "pkill -n gate",
    "pkill -fn gate",
    "pkill --newest gate",
    "killall -s TERM java",
    "pkill -f python3",
    "pkill -f node18",
    "killall -- java",
    "killall /work/wt/run.sh java",
    "killall -- /work/wt/run.sh java",
]
KILL_ALLOWED = [
    "kill 1234",
    "kill -TERM -1234",
    "kill -9 -- -1234",
    "pkill -P 1234",
    "pkill -g 1234",
    "pkill -9 -P 1234",
    "pkill -fP 1234 run",
    "pkill -P1234",
    "pkill --parent 1234",
    "pkill --pgroup=1234 gate",
    "pkill -SIGPIPE -g 7",
    "pkill -f /work/wt/run.sh",
    "pkill -f '/work/wt/run.sh --record'",
    'pkill -f "$PWD/run.sh"',
    "pkill",
    "grep -r pkill docs",
    "echo 'killall java'",
    "git commit -m 'pkill -f x'",
    "which pkill",
    "cat <<EOF\nkillall java\nEOF",
]


def hook(command, cwd="/Users/x/repo", tool="Bash", tool_input=None):
    return subprocess.run(
        ["python3", str(HOOK)],
        input=json.dumps({"tool_name": tool, "cwd": cwd, "tool_input": tool_input or {"command": command}}),
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.parametrize("command", DENIED)
def test_hook_denies_bare_agent_launch(command):
    result = hook(command)
    assert result.returncode == 2 and "omnigent_agent.py" in result.stderr, command


@pytest.mark.parametrize("command", ALLOWED)
def test_hook_allows_near_misses(command):
    result = hook(command)
    assert (result.returncode, result.stderr) == (0, ""), command


@pytest.mark.parametrize("matcher", ["Bash", "mcp__omnigent__sys_session_create"])
def test_hook_is_wired(matcher):
    pre = json.loads((ROOT / "home/.claude/settings.shared.json").read_text())["hooks"]["PreToolUse"]
    assert {
        "matcher": matcher,
        "hooks": [{"type": "command", "command": 'python3 "$HOME/.claude/hooks/omnigent-only.py"'}],
    } in pre


@pytest.mark.skipif(not shutil.which("codex"), reason="codex not installed")
@pytest.mark.parametrize(
    "argv,forbidden",
    [
        (["claude", "-p", "hi"], True),
        (["codex", "exec", "hi"], True),
        (["codex", "e", "hi"], True),
        (["codex", "review"], True),
        (["omp", "hi"], True),
        (["gemini", "-p", "hi"], True),
        (["agy", "--prompt", "hi"], True),
        (["claude", "--version"], False),
        (["codex", "execpolicy", "check"], False),
        (["agy", "agents"], False),
    ],
)
def test_codex_rules(argv, forbidden):
    out = subprocess.run(
        ["codex", "execpolicy", "check", "--rules", str(RULES), "--", *argv],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    ).stdout
    assert ('"decision":"forbidden"' in out) == forbidden, out


@pytest.mark.parametrize("command", KILL_DENIED)
def test_hook_denies_kill_by_shared_name(command):
    result = hook(command)
    assert result.returncode == 2 and "process group" in result.stderr, command


@pytest.mark.parametrize("command", KILL_ALLOWED)
def test_hook_allows_scoped_kill(command):
    result = hook(command)
    assert (result.returncode, result.stderr) == (0, ""), command


SLEEP_DENIED = [
    "until [ -f run.exit ]; do sleep 20; done",
    "while true; do curl -s h; sleep 5; done",
    "while ! test -f x; do sleep 1; done; cat x",
    "while sleep 5; do date; done",
    "cd w && until grep -q DONE log; do sleep 30; done",
    "x=$(until [ -s f ]; do sleep 1; done; cat f)",
    "nohup sh -c 'until [ -f e ]; do sleep 20; done; echo ok' >/dev/null 2>&1 &",
    'bash -c "while :; do sleep 60; done"',
    "until x\ndo\n  sleep 2\ndone",
    "while true; do timeout 5 sleep 1; done",
    "for i in 1 2; do while true; do sleep 1; done; done",
    "until [ -f ok ]; do for h in a b; do ping -c1 $h; done; sleep 5; done",
]
SLEEP_ALLOWED = [
    "sleep 5",
    "sleep 5 && cat log",
    "for f in a b c; do gh run view $f; sleep 2; done",
    "while read l; do echo $l; done < f",
    "while read l; do echo $l; done < f; sleep 3",
    'echo "while x; do sleep 1; done"',
    "cat <<EOF\nwhile true; do sleep 1; done\nEOF",
    "# while true; do sleep 1; done\nls",
    "grep -n 'until .* sleep' notes.md",
    "while read h; do for p in 1 2; do echo $h$p; done; done < f; sleep 2",
]


@pytest.mark.parametrize("command", SLEEP_DENIED)
def test_hook_denies_a_sleep_loop(command):
    result = hook(command)
    assert result.returncode == 2 and "wait-for --log <log> --pid <pidfile> --notify" in result.stderr, command


@pytest.mark.parametrize("command", SLEEP_ALLOWED)
def test_hook_allows_a_single_sleep_and_paced_loops(command):
    result = hook(command)
    assert (result.returncode, result.stderr) == (0, ""), command


# (command, cwd): the worktree path resolves under /tmp or /private/tmp.
WORKTREE_DENIED = [
    ("git worktree add /tmp/wt-x -b x origin/main", "/Users/x/repo"),
    ("git worktree add -b x /private/tmp/wt origin/main", "/Users/x/repo"),
    ("git worktree add --detach -B y --lock --reason r /tmp/wt HEAD", "/Users/x/repo"),
    ("git worktree add -- /tmp/wt", "/Users/x/repo"),
    ("git -C /tmp worktree add wt", "/Users/x/repo"),
    ("git -c core.x=1 -C /Users/x/repo worktree add ../../../tmp/wt", "/"),
    ("cd repo && git worktree add /tmp/wt-schept main", "/Users/x"),
    ("git worktree add ../wt-x", "/tmp/repo"),
    ("git worktree add wt", "/private/tmp/repo"),
    ("bash -c 'git worktree add /tmp/wt'", "/Users/x/repo"),
]
WORKTREE_ALLOWED = [
    ("git worktree add ../dotagents-worktrees/x -b x origin/main", "/Users/x/repo"),
    ("git worktree add -b tmp ../repo-worktrees/tmp", "/Users/x/repo"),
    ("git worktree add /tmpfoo/wt", "/Users/x/repo"),
    ("git clone https://github.com/a/b /tmp/b", "/Users/x/repo"),
    ("git worktree list", "/tmp/repo"),
    ("git worktree remove /tmp/wt-x", "/Users/x/repo"),
    ("echo git worktree add /tmp/wt", "/Users/x/repo"),
    ("git worktree add", "/tmp/repo"),
]


@pytest.mark.parametrize("command,cwd", WORKTREE_DENIED)
def test_hook_denies_a_worktree_under_tmp(command, cwd):
    result = hook(command, cwd)
    assert result.returncode == 2 and "<repo>-worktrees/<branch>" in result.stderr, command


@pytest.mark.parametrize("command,cwd", WORKTREE_ALLOWED)
def test_hook_allows_a_durable_worktree_and_tmp_clones(command, cwd):
    result = hook(command, cwd)
    assert (result.returncode, result.stderr) == (0, ""), command


@pytest.mark.parametrize("workspace", ["/tmp/wt-x", "/private/tmp/a/b", "/tmp"])
def test_hook_denies_a_session_workspace_under_tmp(workspace):
    args = {"placement": "host", "host_id": "h", "workspace": workspace, "git": {"branch_name": "b"}}
    result = hook(None, tool="mcp__omnigent__sys_session_create", tool_input=args)
    assert result.returncode == 2 and "<repo>-worktrees/<branch>" in result.stderr, workspace


@pytest.mark.parametrize("args", [{"placement": "host", "workspace": "/Users/x/repo"}, {"agent_id": "a"}])
def test_hook_allows_a_durable_session_workspace(args):
    result = hook(None, tool="mcp__omnigent__sys_session_create", tool_input=args)
    assert (result.returncode, result.stderr) == (0, ""), args

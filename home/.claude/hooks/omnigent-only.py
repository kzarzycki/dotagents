#!/usr/bin/env python3
"""PreToolUse hook on Bash: deny an agent CLI launched outside Omnigent, and a
kill by a name shared between agents.

Separate agents (worker, reviewer, lead) run as Omnigent sessions, which keeps
them visible, resumable and on the owner's board. A bare `claude -p`,
`codex exec`, `omp`, `gemini -p` or `agy -p` from a tool call bypasses that.
Only command words count: `grep claude`, paths and `claude --version` pass.
Processes not started by a tool call (systemd units) never reach this hook.

Agents on one machine share process names, so `pkill -f 'local-ci --record'` or
`killall java` stops every other agent's matching run. `pkill` passes when it is
scoped by `-P <ppid>` or `-g <pgid>`. Either passes when its pattern holds a `/`
(a path the session owns, like a worktree's `run.sh`) or a token of 8+ letters,
digits and hyphens (a run id).

A host also forbids commands its own config lists: `~/.agents/host-commands`, one
command prefix per line (`swift build`), `#` comments, absent or empty forbids nothing.
A prefix matches the words of a command, so `swiftly run swift build` matches
`swift build`, `echo swift test` and `grep swiftc` do not, and a Gradle build that
compiles Swift underneath is not a `swift` call. Dotagents installs no file there:
the host owns it, so no host name lives in the repo. On a host with a `swift` rule, env.sh puts
swift-shims/ first on PATH (`--has-rule swift` asks this file), so a Swift call nested in a script
is refused too.

A wait is one command that ends on every outcome (`omnigent_agent.py wait-for
--log <log> --pid <pidfile> --notify`), so a `while` or `until` loop that runs
`sleep` is refused: a hand-written check misses an ending it did not foresee, and
the work sits finished unnoticed. A single `sleep`, and a `for` loop paced by one,
pass.

A task's files live in its workspace (home/.agents/AGENTS.md), and a workspace under /tmp or
/private/tmp is lost on reboot with everything in it: a `git worktree add` whose path resolves
there is refused, and so is an Omnigent `sys_session_create` whose `workspace` is there (this
hook is wired for that tool too). A `git clone` into /tmp passes, since a throwaway read is what
/tmp is for.

Cases: tests/test_omnigent_only.py.
"""

import json
import os
import re
import shlex
import sys

WRAPPERS = {"env", "exec", "command", "nohup", "time", "sudo", "nice", "setsid", "timeout", "xargs", "stdbuf"}
SHELLS = {"sh", "bash", "zsh", "dash"}
SEPARATORS = set("();|&")
# omp commands that start no agent: the audited-upgrade gate (docs/knowledge/omp.md) and housekeeping.
OMP_TOOLS = {
    "--version",
    "-v",
    "--help",
    "-h",
    "--upgrade-status",
    "--upgrade-check",
    "--upgrade-apply",
    "safe-update",
    "config",
    "plugin",
    "install",
    "models",
    "completions",
    "login",
    "gc",
}
# Short options that take a value in the next word, per command.
VALUE_FLAGS = {"pkill": set("PgsStuUG"), "killall": set("sutyoNZ")}
KILL = "kill by name"
SLEEP_LOOP = "sleep loop"
HOST = "host rule: "
HOST_RULES = os.path.expanduser("~/.agents/host-commands")
TMP_WORKTREE = "worktree under /tmp"
TMP_DIRS = ("/tmp", "/private/tmp")
CWD = os.getcwd()  # main() sets the session's cwd from the hook input
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "{", "!"}


def agent_launch(name, args):
    if name == "claude":
        return bool({"-p", "--print"} & set(args))
    if name == "codex":
        return bool({"exec", "e", "review"} & set(args))
    if name == "omp":
        return not args or args[0] not in OMP_TOOLS
    if name in ("gemini", "agy"):
        return bool({"-p", "--print", "--prompt", "-i", "--prompt-interactive"} & set(args))
    return False


def host_rules(strict=False):
    """The rules as word lists. A missing file is no rules; with strict, an unreadable one raises."""
    try:
        with open(HOST_RULES, errors="replace") as f:  # a stray byte in a comment keeps the valid rules
            lines = f.read().splitlines()
    except OSError as err:
        if strict and not isinstance(err, FileNotFoundError):
            raise
        return []
    return [r for r in (line.split("#")[0].split() for line in lines) if r]


# Launchers whose next word is the command that runs: a rule names that command, not them.
LAUNCHERS = (["swiftly", "run"], ["uv", "run"], ["python3"], ["python"])


def host_forbidden(words):
    """The host-config rule (as written) the command words start with, or None. A path word
    counts by its basename, so a rule `approvals.py local-ci` matches every path to the script."""
    words = [os.path.basename(w) if "/" in w else w for w in words]
    while launcher := next((x for x in LAUNCHERS if words[: len(x)] == x), None):
        words = words[len(launcher) :]
    return next((" ".join(r) for r in host_rules() if words[: len(r)] == r), None)


def under_tmp(path):
    """True when a path, relative ones read from the session's cwd, lies in /tmp or /private/tmp."""
    if not path:
        return False
    full = os.path.join(CWD, os.path.expanduser(path))
    return any(
        p == t or p.startswith(t + "/") for p in {os.path.normpath(full), os.path.realpath(full)} for t in TMP_DIRS
    )


def worktree_target(args):
    """The path a `git [-C <dir>] worktree add` creates (joined to -C's dir), or None for any other git call."""
    base, i = "", 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args):
            base = os.path.join(base, args[i + 1])
        i += 1 + (args[i] in ("-C", "-c"))
    if args[i : i + 2] != ["worktree", "add"]:
        return None
    rest, j = args[i + 2 :], 0
    while j < len(rest) and rest[j].startswith("-"):
        j += 1 + (rest[j] in ("-b", "-B", "--reason"))
        if rest[j - 1] == "--":
            break
    return os.path.join(base, rest[j]) if j < len(rest) else None


def shared_kill(name, args):
    """True for a `pkill`/`killall` whose pattern is a bare name or a command line others share."""
    if name not in VALUE_FLAGS:
        return False
    patterns, i = [], 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg == "--":  # end of options: the next word is the pattern
            patterns += args[i:]
            break
        if re.match(r"^-[A-Z0-9]{2,}$", arg):  # a signal: -9, -TERM, -SIGPIPE
            continue
        if arg.startswith("--"):
            if name == "pkill" and arg.split("=")[0] in ("--parent", "--pgroup"):
                return False
            i += arg in ("--session", "--terminal", "--euid", "--uid", "--group", "--signal")
        elif arg.startswith("-") and len(arg) > 1:
            if name == "pkill" and re.search(r"[Pg]", arg[1:]):  # -P <ppid>, -g <pgid>, bundled or attached
                return False
            i += arg[-1] in VALUE_FLAGS[name]
        else:
            patterns.append(arg)
    # A path, or a token of 8+ letters, digits and hyphens holding both (a run id), is the session's own.
    return any("/" not in p and not re.search(r"(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{8,}", p) for p in patterns)


def drop_heredoc_bodies(cmd):
    lines, out, i = cmd.split("\n"), [], 0
    while i < len(lines):
        out.append(lines[i])
        tags = re.findall(r"(?<!<)<<(?!<)-?\s*['\"]?([\w.-]+)", lines[i])
        i += 1
        for tag in tags:
            while i < len(lines) and lines[i].strip() != tag:
                i += 1
            i += 1
    return out


def uncomment(text):
    """The text with each comment cut: from a word-initial `#` outside quotes (the first whose prefix,
    earlier comments cut, lexes) to the end of its line. Quotes may span lines."""
    kept, start = "", 0
    for m in re.finditer(r"(?:^|(?<=[\s;&|]))#", text, re.MULTILINE):
        if m.start() < start:
            continue
        try:
            shlex.split(kept + text[start : m.start()], comments=False)
        except ValueError:  # the `#` sits inside a quote
            continue
        kept += text[start : m.start()]
        start = text.find("\n", m.start()) % (len(text) + 1)  # no newline: the end
    return kept + text[start:]


def launches(cmd):
    """Return the first agent-launching command word in a shell string, or None."""
    lines = drop_heredoc_bodies(cmd)
    # A comment is read as harmless words (shlex would end the whole command at
    # the first #). If one holds an apostrophe (`# don't`), retry without comments.
    for text in (lines, uncomment("\n".join(lines)).split("\n")):
        lexer = shlex.shlex(";".join(text).replace("`", ";"), posix=True, punctuation_chars=True)
        lexer.whitespace_split, lexer.commenters = True, ""
        try:
            tokens = list(lexer)
            break
        except ValueError:
            tokens = None
    if tokens is None:  # unbalanced quotes: let the shell report it
        return None
    segment, loops = [], []  # loops: the loops open at this segment, innermost last, True for while/until
    for tok in tokens + [";"]:
        if tok and set(tok) <= SEPARATORS:
            lead = segment[: next((i for i, w in enumerate(segment) if w not in KEYWORDS), len(segment))]
            loops += [True for w in lead if w in ("while", "until")]
            if segment[len(lead) : len(lead) + 1] in (["for"], ["select"]):
                loops.append(False)
            if segment[:1] == ["done"] and loops:
                loops.pop()
            words = command_words(segment)
            if any(loops) and words and os.path.basename(words[0]) == "sleep":
                return SLEEP_LOOP
            hit = check_segment(segment)
            if hit:
                return hit
            segment = []
        else:
            segment.append(tok)
    return None


def command_words(words):
    """The words from the command on: assignments, shell keywords (`do`, `then`) and wrappers with their flags
    (`env -i`, `timeout 60`) skipped. Empty for a `command -v` lookup, which runs nothing."""
    # ponytail: a wrapper flag that takes a value (`sudo -u bob`) hides the command.
    while words and (re.match(r"^\w+=", words[0]) or words[0] in WRAPPERS or words[0] in KEYWORDS):
        if words[0] == "command" and re.fullmatch(r"-p?[vV]", "".join(words[1:2])):
            return []
        wrapper = words[0] in WRAPPERS
        words = words[1:]
        while wrapper and words and (words[0].startswith("-") or re.match(r"^\d+[smhd]?$", words[0])):
            words = words[1:]
    return words


def check_segment(words):
    words = command_words(words)
    if not words:
        return None
    name, args = os.path.basename(words[0]), words[1:]
    rule = host_forbidden([name, *args])
    if rule:
        return f"{HOST}{rule}\0{' '.join(words)}"
    if shared_kill(name, args):
        return KILL
    if name == "git" and (target := worktree_target(args)) and under_tmp(target):
        return TMP_WORKTREE
    if "--" in args:  # what follows is another program's argv (`claude mcp add x -- cmd -p 1`)
        args = args[: args.index("--")]
    if name in SHELLS:
        for flag, script in zip(args, args[1:]):
            if flag.startswith("-") and "c" in flag:
                return launches(script)
        return None
    return " ".join(words[:2]) if agent_launch(name, args) else None


def deny_tmp(what):
    print(
        f"Denied {what} under /tmp: /tmp and /private/tmp are cleared on reboot, and a task's files live in its "
        "workspace, so they would go too. Put a worktree beside the main checkout, at <repo>-worktrees/<branch> "
        "or the location the project's docs name (docs/agents/loop.md, Worktree); task files go in its tmp/, "
        "which git ignores in every repo.",
        file=sys.stderr,
    )
    sys.exit(2)


def main():
    if sys.argv[1:2] == ["--has-rule"]:  # env.sh asks whether this host forbids a command word
        try:  # exit 0 a rule, 1 none, 3 unreadable: a caller must not read a crash (1) as "none"
            sys.exit(0 if any(r[0] == sys.argv[2] for r in host_rules(strict=True)) else 1)
        except (OSError, ValueError):
            sys.exit(3)
    global CWD
    payload = json.load(sys.stdin)
    tool_input = payload.get("tool_input") or {}
    CWD = payload.get("cwd") or CWD
    if payload.get("tool_name", "").endswith("__sys_session_create"):
        if under_tmp(tool_input.get("workspace") or ""):
            deny_tmp(f"a session workspace {tool_input['workspace']}")
        return
    hit = launches(tool_input.get("command", ""))
    if hit == TMP_WORKTREE:
        deny_tmp("a git worktree")
    if hit == KILL:
        print(
            "Denied pkill/killall on a name: other agents on this machine run the same command lines, so "
            "it stops their runs too. Save the pid at launch (`cmd & echo $! > run.pid`) and stop its "
            "process group (`kill -TERM -- -<pgid>`, `pkill -g <pgid>`), or use `pkill -P <pid>`; "
            "a `pkill -f` pattern passes only with a path of your own in it.",
            file=sys.stderr,
        )
        sys.exit(2)
    if hit == SLEEP_LOOP:
        print(
            "Denied a `while`/`until` loop that runs `sleep`: a hand-written wait misses endings it did not "
            "foresee. Wait with one command that ends on every outcome: `python3 <orchestrating-agents>/scripts/"
            "omnigent_agent.py wait-for --log <log> --pid <pidfile> --notify` for a run, `wait <session> <report> "
            "--notify` for a session, `wait-for --pr <n>` for a PR's checks; in Claude Code the Monitor tool "
            "waits on a condition. A single `sleep N` passes.",
            file=sys.stderr,
        )
        sys.exit(2)
    if hit and hit.startswith(HOST):
        rule, shown = hit[len(HOST) :].split("\0")
        print(
            f"Denied `{shown}`: this host's config forbids `{rule}` (a line in {HOST_RULES}). "
            "Run it in a claude-cloud worker (or on a Mac for Apple toolchains).",
            file=sys.stderr,
        )
        sys.exit(2)
    if hit:
        print(
            f"Denied `{hit}`: separate agents run as Omnigent sessions, never as a bare CLI call. "
            "Use the orchestrating-agents skill: `python3 <skill>/scripts/omnigent_agent.py run|start ...` "
            "(backends/omnigent.md); for an in-process helper use the Agent tool.",
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()

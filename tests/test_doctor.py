import os
import subprocess

import pytest

from test_install_subsets import make_checkout, run_install


def skill(root, name, requires=None, scripts=()):
    d = root / name
    (d / "scripts").mkdir(parents=True)
    meta = f'metadata:\n  requires: "{requires}"\n' if requires else ""
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: x\n{meta}---\n\n# {name}\n")
    for s in scripts:
        (d / "scripts" / s).write_text("#!/bin/sh\n")


def lock(root, version, *skill_dirs, commit=None):
    root.mkdir(parents=True, exist_ok=True)
    deployed = "".join(f"  - {d}\n" for d in skill_dirs)
    resolved = f"  resolved_commit: {commit}\n" if commit else ""
    (root / "apm.lock.yaml").write_text(
        f"dependencies:\n- repo_url: x/pack\n  version: {version}\n{resolved}  deployed_files:\n{deployed}"
    )


DELETE = "delete the copy, or the clone if unused"


def git(*args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True
    )


def project_with_worktrees(main, *worktrees):
    """A main checkout with one commit, and a linked worktree at each path."""
    git("init", "-q", str(main))
    git("-C", str(main), "commit", "-q", "--allow-empty", "-m", "init")
    for i, w in enumerate(worktrees):
        git("-C", str(main), "worktree", "add", "-q", "-b", f"wt{i}", str(w))


def fake_tool(bindir, name, version):
    bindir.mkdir(parents=True, exist_ok=True)
    tool = bindir / name
    tool.write_text(f"#!/bin/sh\necho '{name} version {version} (2026-10-01)'\n")
    tool.chmod(0o755)


def doctor(repo, home, path):
    return subprocess.run(
        ["/bin/bash", str(repo / "bin/dotagents"), "doctor"],
        env={**os.environ, "HOME": str(home), "PATH": f"{path}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_doctor_reports_a_declared_tool_the_host_lacks_or_has_too_old(tmp_path):
    repo, home = make_checkout(tmp_path)
    pack = repo / ".agents/skills"
    skill(pack, "demo", requires="dtool>=2.99.0 dother", scripts=["demo.sh"])
    skill(home / ".claude-knowledge/skills", "kskill", requires="ktool")
    bindir = tmp_path / "bin"
    fake_tool(bindir, "dtool", "2.87.0")

    result = doctor(repo, home, bindir)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        "too old: dtool 2.87.0, skill demo needs >= 2.99.0",
        "missing: dother, needed by skill demo",
        "missing: ktool, needed by skill kskill",
    ]

    fake_tool(bindir, "dtool", "2.103.1")
    fake_tool(bindir, "dother", "1")
    fake_tool(bindir, "ktool", "1")
    result = doctor(repo, home, bindir)
    assert (result.returncode, result.stdout) == (0, ""), result.stdout + result.stderr

    # Without the declaration there is nothing to report.
    fake_tool(bindir, "dtool", "2.87.0")
    (bindir / "dother").unlink()
    (pack / "demo/SKILL.md").write_text("---\nname: demo\ndescription: x\n---\n")
    result = doctor(repo, home, bindir)
    assert (result.returncode, result.stdout) == (0, ""), result.stdout + result.stderr


def test_doctor_reports_a_skill_script_the_pinned_pack_does_not_have(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    lock(repo, "0.25.0", ".agents/skills/demo")
    # An old pin in a project, and the same in its .claude copy.
    for d in (".agents/skills", ".claude/skills"):
        skill(home / "dev/old" / d, "demo", scripts=["demo.sh", "post_demo.sh"])
    lock(home / "dev/old", "0.24.4", ".claude/skills/demo")
    skill(home / ".claude-knowledge/skills", "demo", scripts=["post_demo.sh"])
    # A project on a newer pin is ahead, not stale.
    skill(home / "dev/ahead/.claude/skills", "demo", scripts=["demo.sh", "new_helper.sh"])
    lock(home / "dev/ahead", "0.26.0", ".claude/skills/demo")
    # A directory the account can't read is skipped, not a failed run.
    (home / "private").mkdir()
    (home / "private").chmod(0)
    # Current copies, a pack source tree and the apm cache are not reported.
    skill(home / "dev/new/.claude/skills", "demo", scripts=["demo.sh"])
    skill(home / "dev/src/engineering/skills", "demo", scripts=["post_demo.sh"])
    skill(home / ".cache/apm/x/.claude/skills", "demo", scripts=["post_demo.sh"])
    skill(home / "dev/x/.cache/y/.claude/skills", "demo", scripts=["post_demo.sh"])
    # A loop's evidence copy of another repo is no skill path either.
    skill(home / "dev/old/tmp/loop/pr1-evidence/upstream/.agents/skills", "demo", scripts=["post_demo.sh"])
    # A spike harness copies a repo into workspaces/<run> or runs/<run> per run: disposable.
    for d in ("workspaces", "runs"):
        skill(home / f"dev/x/{d}/run1/.claude/skills", "demo", scripts=["post_demo.sh"])
    skill(home / "dev/new/apm_modules/x/.claude/skills", "demo", scripts=["post_demo.sh"])
    # Codex clones its marketplaces under .tmp in each Codex home; agents load no skill there.
    skill(home / ".codex/.tmp/marketplaces/x/.agents/skills", "demo", scripts=["post_demo.sh"])
    skill(
        home / ".omnigent/codex-native/abc/codex-home/.tmp/marketplaces/x/.claude/skills",
        "demo",
        scripts=["post_demo.sh"],
    )
    # A deleted plugin's trash and a plugin's backup folder are no skill path.
    skill(home / ".claude/plugins/.trash/p1/.claude/skills", "demo", scripts=["post_demo.sh"])
    skill(home / "dev/y/.trash/.claude/skills", "demo", scripts=["post_demo.sh"])
    skill(home / ".claude/plugins/cache/p.bak/.claude/skills", "demo", scripts=["post_demo.sh"])
    skill(home / ".agents/skills", "other", scripts=["any.sh"])

    stale = (".claude-knowledge/skills", "dev/old/.agents/skills", "dev/old/.claude/skills")
    try:
        result = doctor(repo, home, tmp_path / "bin")
        for d in stale:
            (home / d / "demo/scripts/post_demo.sh").unlink()
        clean = doctor(repo, home, tmp_path / "bin")
    finally:
        (home / "private").chmod(0o755)
    assert result.returncode == 1, result.stdout + result.stderr
    assert sorted(result.stdout.splitlines()) == [
        f"pack behind: {home}/dev/old (no git origin) pack 0.24.4 behind 0.25.0: bump the project's pack",
        f"stale skill copy: {home}/.claude-knowledge/skills/demo: post_demo.sh: re-run bin/dotagents install",
    ]
    assert (clean.returncode, clean.stdout) == (0, ""), clean.stdout + clean.stderr


def test_doctor_folds_a_project_whose_pack_is_behind_into_one_line(tmp_path):
    repo, home = make_checkout(tmp_path)
    names = ("alpha", "beta", "gamma")
    for name in names:
        skill(repo / ".agents/skills", name, scripts=["run.sh"])
    lock(repo, "0.26.0", *(f".agents/skills/{n}" for n in names))
    # A project on an older pack: three skills whose scripts changed since.
    project = home / "dev/widgets"
    for name in names:
        skill(project / ".agents/skills", name, scripts=["run.sh", "old_helper.sh"])
    lock(project, "0.25.1", *(f".agents/skills/{n}" for n in names))
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    subprocess.run(
        ["git", "-C", str(project), "remote", "add", "origin", "git@example.com:acme/widgets.git"], check=True
    )
    # A stray copy with no lock to explain it.
    skill(home / "dev/stray/.claude/skills", "beta", scripts=["old_helper.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert sorted(result.stdout.splitlines()) == [
        f"pack behind: {project} (acme/widgets) pack 0.25.1 behind 0.26.0: bump the project's pack",
        f"stale skill copy: {home}/dev/stray/.claude/skills/beta: old_helper.sh: {DELETE}",
    ]

    # The same version doesn't explain a changed script: each copy keeps its own line.
    lock(project, "0.26.0", *(f".agents/skills/{n}" for n in names))
    result = doctor(repo, home, tmp_path / "bin")
    assert sum(line.startswith("stale skill copy:") for line in result.stdout.splitlines()) == 4, result.stdout


def test_doctor_skips_a_project_pinned_between_two_releases_but_not_one_at_the_pinned_commit(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "alpha", scripts=["run.sh"])
    lock(repo, "0.26.5", ".agents/skills/alpha", commit="dd7f054")
    # A project pinned at a later commit: the same version (only a release PR bumps it), another commit, and a script
    # the pinned pack lacks. It is ahead, not stale.
    project = home / "dev/widgets"
    skill(project / ".agents/skills", "alpha", scripts=["run.sh", "new_helper.sh"])
    lock(project, "0.26.5", ".agents/skills/alpha", commit="a5496b0")
    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 0 and result.stdout == "", result.stdout + result.stderr

    # The same commit with an extra script is still a stale copy.
    lock(project, "0.26.5", ".agents/skills/alpha", commit="dd7f054")
    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [f"stale skill copy: {project}/.agents/skills/alpha: new_helper.sh: {DELETE}"]


def checkout_behind_its_remote(home, upstream_pin):
    """A project on pack 0.25.1, one commit behind its origin/main, which pins upstream_pin."""
    project = home / "dev/widgets"
    deployed = (".agents/skills/demo", ".agents/skills/other")
    for name in ("demo", "other"):
        skill(project / ".agents/skills", name, scripts=["run.sh", "old_helper.sh"])
    lock(project, "0.25.1", *deployed)
    git("init", "-q", "-b", "main", str(project))
    git("-C", str(project), "add", "-A")
    git("-C", str(project), "commit", "-q", "-m", "old pin")
    lock(project, upstream_pin, *deployed)
    git("-C", str(project), "commit", "-q", "--allow-empty", "-am", "newer")
    git("-C", str(project), "update-ref", "refs/remotes/origin/main", "HEAD")
    git("-C", str(project), "reset", "-q", "--hard", "HEAD~1")
    return project


def pinned_demo(tmp_path):
    repo, home = make_checkout(tmp_path)
    for name in ("demo", "other"):
        skill(repo / ".agents/skills", name, scripts=["run.sh"])
    lock(repo, "0.26.0", ".agents/skills/demo", ".agents/skills/other")
    return repo, home


def behind_line(project):
    return f"pack behind: {project} (no git origin) pack 0.25.1 behind 0.26.0: bump the project's pack"


@pytest.mark.parametrize("default", ["main", "trunk"])
def test_doctor_judges_a_lagging_checkout_by_the_remote_default_branch(tmp_path, default):
    repo, home = pinned_demo(tmp_path)
    project = checkout_behind_its_remote(home, "0.26.0")
    if default != "main":
        git("-C", str(project), "update-ref", f"refs/remotes/origin/{default}", "refs/remotes/origin/main")
        git("-C", str(project), "update-ref", "-d", "refs/remotes/origin/main")
        git("-C", str(project), "symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{default}")

    result = doctor(repo, home, tmp_path / "bin")
    assert result.stdout.splitlines() == [
        f"stale checkout: {project} (no git origin) pack 0.25.1, origin/{default} already has 0.26.0: pull it"
    ], result.stderr

    git("-C", str(project), "checkout", "-q", "--detach")
    result = doctor(repo, home, tmp_path / "bin")
    assert (result.returncode, result.stdout) == (0, ""), result.stdout + result.stderr


def test_doctor_still_asks_for_a_bump_when_the_remote_is_behind_too(tmp_path):
    repo, home = pinned_demo(tmp_path)
    project = checkout_behind_its_remote(home, "0.25.9")
    git("-C", str(project), "checkout", "-q", "--detach")
    result = doctor(repo, home, tmp_path / "bin")
    assert result.stdout.splitlines() == [behind_line(project)], result.stderr


def test_doctor_still_asks_for_a_bump_in_a_checkout_that_does_not_just_lag(tmp_path):
    repo, home = pinned_demo(tmp_path)
    project = checkout_behind_its_remote(home, "0.26.0")
    # A detached commit of its own: not an older commit of the default branch.
    git("-C", str(project), "checkout", "-q", "--detach")
    git("-C", str(project), "commit", "-q", "--allow-empty", "-m", "local")
    result = doctor(repo, home, tmp_path / "bin")
    assert result.stdout.splitlines() == [behind_line(project)], result.stderr

    # At the remote's tip, an older lock in the working tree is a local change.
    git("-C", str(project), "checkout", "-q", "--detach", "refs/remotes/origin/main")
    lock(project, "0.25.1", ".agents/skills/demo", ".agents/skills/other")
    result = doctor(repo, home, tmp_path / "bin")
    assert result.stdout.splitlines() == [behind_line(project)], result.stderr


@pytest.mark.parametrize(
    "hostile",
    [
        # Quotes, $(...) and backticks: the quotes alone break a double-quoted command.
        "q'\"$(touch${IFS}m1)`touch${IFS}m2`",
        # No stray quote: a double-quoted command still runs the $(...).
        "$(touch${IFS}m3)",
    ],
)
def test_doctor_never_runs_a_directory_name_as_shell_code(tmp_path, monkeypatch, hostile):
    # The name is in the checkout, HOME and project paths.
    repo, home = make_checkout(tmp_path / hostile)
    skill(repo / ".agents/skills", "demo", scripts=["run.sh"])
    lock(repo, "0.26.0", ".agents/skills/demo")
    project = home / "dev" / hostile
    skill(project / ".agents/skills", "demo", scripts=["run.sh", "old_helper.sh"])
    lock(project, "0.25.1", ".agents/skills/demo")
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    subprocess.run(
        ["git", "-C", str(project), "remote", "add", "origin", "git@example.com:acme/widgets.git"], check=True
    )
    monkeypatch.chdir(tmp_path)

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        f"pack behind: {project} (acme/widgets) pack 0.25.1 behind 0.26.0: bump the project's pack",
    ]
    assert not [p for p in tmp_path.rglob("m[123]")], "a directory name ran as shell code"


def test_doctor_asks_for_the_pinned_pack_when_it_is_not_installed(tmp_path):
    repo, home = make_checkout(tmp_path)
    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1
    assert "no pinned pack: run `mise run setup:dev`" in result.stdout


def install_env(tmp_path, monkeypatch):
    """A PATH whose fake mise and brew each install a current version of a tool."""
    bindir, shims, brew = tmp_path / "bin", tmp_path / "mise/shims", tmp_path / "brew"
    bindir.mkdir()
    current = "printf '#!/bin/sh\\necho %s version 2.103.1\\n' > {d}/$t; chmod +x {d}/$t"
    (bindir / "mise").write_text(
        f'#!/bin/sh\ncase "$*" in "use -g nosuch@latest") exit 1;; "use -g xttyd@latest") echo "unsupported env: darwin/arm64" >&2; exit 1;; "use -g "*@latest) t=${{3%@latest}};; *) exit 9;; esac\n'
        f"mkdir -p {shims}\n{current.replace('{d}', str(shims))}\n"
    )
    (bindir / "brew").write_text(
        f'#!/bin/sh\ncase "$1" in --prefix) echo {brew};; upgrade|install) t=$2; [ "$t" = nosuch ] && exit 1; mkdir -p {brew / "bin"}; {current.replace("{d}", str(brew / "bin"))};; *) exit 9;; esac\n'
    )
    for f in ("mise", "brew"):
        (bindir / f).chmod(0o755)
    monkeypatch.setenv("MISE_DATA_DIR", str(tmp_path / "mise"))
    monkeypatch.setenv("PATH", f"{bindir}:{brew / 'bin'}:{tmp_path / 'system'}:{os.environ['PATH']}")
    return bindir, shims, brew


def test_install_provides_a_declared_tool_through_its_installer_and_doctor_passes(tmp_path, monkeypatch):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", requires="mtool>=2.99.0 btool>=2.99.0", scripts=["demo.sh"])
    bindir, shims, brew = install_env(tmp_path, monkeypatch)
    fake_tool(brew / "bin", "btool", "2.87.0")  # Homebrew's copy, too old; mtool is missing

    result = run_install(repo, home, "--profile", "vps", "--dry-run")
    assert "DRY: mise use -g mtool@latest" in result.stdout
    assert "DRY: brew upgrade btool" in result.stdout
    assert f"DRY: ln -sfn {shims}/mtool {home}/.local/bin/mtool" in result.stdout
    assert not (home / ".local/bin/mtool").is_symlink()

    result = run_install(repo, home, "--profile", "vps", "--only", ".claude")
    assert "PROVIDED:" not in result.stdout and "TOOL:" not in result.stdout

    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PROVIDED: mtool 2.103.1 via mise, for skill demo" in result.stdout
    assert "PROVIDED: btool 2.103.1 via brew, for skill demo" in result.stdout
    assert os.readlink(home / ".local/bin/mtool") == f"{shims}/mtool"
    assert not (home / ".local/bin/btool").exists()

    result = run_install(repo, home, "--profile", "vps")
    assert f"TOOL: mtool 2.103.1 at {home}/.local/bin/mtool, for skill demo (needs >= 2.99.0)" in result.stdout
    assert f"TOOL: btool 2.103.1 at {brew}/bin/btool, for skill demo (needs >= 2.99.0)" in result.stdout
    check = doctor(repo, home, bindir)
    assert (check.returncode, check.stdout) == (0, ""), check.stdout + check.stderr


def test_install_leaves_a_system_package_to_its_package_manager(tmp_path, monkeypatch):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", requires="stool>=2.99.0 nosuch", scripts=["demo.sh"])
    install_env(tmp_path, monkeypatch)
    fake_tool(tmp_path / "system", "stool", "2.87.0")

    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode != 0
    assert (
        f"WARNING: stool 2.87.0 at {tmp_path}/system/stool is too old for skill demo (needs >= 2.99.0); "
        "upgrade it with the package manager that installed it" in result.stderr
    )
    assert not (home / ".local/bin/stool").exists()
    # A tool neither mise nor Homebrew provides leaves no link to a shim that isn't there.
    assert "WARNING: brew did not provide nosuch >= any for skill demo" in result.stderr
    assert not (home / ".local/bin/nosuch").is_symlink()


def test_install_provides_through_brew_a_tool_mise_lacks_for_the_platform(tmp_path, monkeypatch):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", requires="xttyd", scripts=["demo.sh"])
    bindir, _, brew = install_env(tmp_path, monkeypatch)  # its mise has no darwin build of xttyd, like ttyd

    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PROVIDED: xttyd 2.103.1 via brew, for skill demo" in result.stdout
    assert (brew / "bin/xttyd").exists() and not (home / ".local/bin/xttyd").exists()
    check = doctor(repo, home, bindir)
    assert (check.returncode, check.stdout) == (0, ""), check.stdout + check.stderr


def test_install_refreshes_a_global_skill_install_from_the_pinned_pack(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "orchestrating-agents", scripts=["omnigent_agent.py"])
    skill(home / ".agents/skills", "orchestrating-agents", scripts=["herdr_watch.sh"])
    (home / ".agents/skills/orchestrating-agents/NOTES.md").write_text("mine\n")
    (home / ".claude/skills").mkdir(parents=True)
    (home / ".claude/skills/orchestrating-agents").symlink_to("../../.agents/skills/orchestrating-agents")
    skill(home / ".agents/skills", "find-skills", scripts=["own.sh"])  # not the pack's: left alone

    assert "REFRESHED" not in run_install(repo, home, "--profile", "vps", "--only", "claude").stdout
    result = run_install(repo, home, "--profile", "vps")
    bak = home / ".dotagents-bak/.agents_skills_orchestrating-agents"
    assert result.stdout.count("REFRESHED:") == 1, result.stdout
    assert (
        f"REFRESHED: {home}/.agents/skills/orchestrating-agents from the pinned pack; the old copy is in {bak}"
        in result.stdout
    )
    scripts = home / ".agents/skills/orchestrating-agents/scripts"
    assert sorted(p.name for p in scripts.iterdir()) == ["omnigent_agent.py"]
    assert (bak / "NOTES.md").read_text() == "mine\n" and (bak / "scripts/herdr_watch.sh").exists()
    assert (home / ".claude/skills/orchestrating-agents").is_symlink()
    assert (home / ".agents/skills/find-skills/scripts/own.sh").exists()
    # A run of the skill leaves bytecode behind; that is no reason to refresh it again.
    (scripts / "__pycache__").mkdir()
    (scripts / "__pycache__/omnigent_agent.cpython-312.pyc").write_bytes(b"x")
    assert "REFRESHED" not in run_install(repo, home, "--profile", "vps").stdout
    assert doctor(repo, home, tmp_path / "bin").stdout == ""
    # Drifted again: the new copy replaces the previous backup, twice over.
    for n in (2, 3):
        (home / f".agents/skills/orchestrating-agents/NOTES{n}.md").write_text("mine\n")
        result = run_install(repo, home, "--profile", "vps")
        assert result.returncode == 0 and result.stdout.count("REFRESHED:") == 1, result.stdout + result.stderr
        assert sorted(p.name for p in bak.glob("NOTES*")) == [f"NOTES{n}.md"]
        assert not (bak / "orchestrating-agents").exists()


def test_install_puts_dotagents_on_path(tmp_path):
    repo, home = make_checkout(tmp_path)
    run_install(repo, home, "--profile", "vps")
    # Run through the link, from elsewhere: it still finds its checkout.
    result = subprocess.run(
        [str(home / ".local/bin/dotagents"), "doctor"],
        env={**os.environ, "HOME": str(home)},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert f"no pinned pack: run `mise run setup:dev` in {repo}" in result.stdout, result.stdout + result.stderr


def test_a_codex_host_reports_only_real_stale_copies_and_install_clears_the_global_one(tmp_path):
    """The shape of a macOS host's first doctor run: Codex marketplace clones in .tmp under
    each Codex home (an upgrade staged beside them), a stale global skill install, and a
    project on an old pin."""
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    skill(repo / ".agents/skills", "orchestrating-agents", scripts=["omnigent_agent.py"])
    codex_homes = [home / ".codex"] + [home / f".omnigent/codex-native/{h * 32}/codex-home" for h in "ab"]
    for codex_home in codex_homes:
        for clone in ("marketplaces/agent-skills", "marketplaces/.staging/marketplace-upgrade-Xy12"):
            for d in (".agents/skills", ".claude/skills"):
                skill(codex_home / ".tmp" / clone / d, "demo", scripts=["demo.sh", "post_demo.sh"])
    skill(home / ".agents/skills", "orchestrating-agents", scripts=["omnigent_agent.py", "herdr_watch.sh"])
    skill(home / "dev/old/.agents/skills", "demo", scripts=["demo.sh", "post_demo.sh"])

    expected = [
        f"stale skill copy: {home}/.agents/skills/orchestrating-agents: herdr_watch.sh: re-run bin/dotagents install",
        f"stale skill copy: {home}/dev/old/.agents/skills/demo: post_demo.sh: {DELETE}",
    ]
    assert sorted(doctor(repo, home, tmp_path / "bin").stdout.splitlines()) == expected
    run_install(repo, home, "--profile", "vps")
    assert doctor(repo, home, tmp_path / "bin").stdout.splitlines() == expected[1:]


def test_doctor_folds_linked_worktrees_into_their_main_checkouts_line(tmp_path):
    repo, home = make_checkout(tmp_path)
    for name in ("demo", "beta"):
        skill(repo / ".agents/skills", name, scripts=["run.sh"])
    main = home / "dev/widgets"
    # One worktree inside the project, as `.worktrees/<branch>`, one beside it; a third holds only another skill's copy.
    worktrees = (main / ".worktrees/a", home / "dev/widgets-worktrees/b")
    project_with_worktrees(main, *worktrees, main / ".worktrees/c")
    (main / "apm.yml").write_text("name: widgets\n")
    skill(main / ".agents/skills", "demo", scripts=["run.sh", "old_helper.sh"])
    skill(main / ".worktrees/c/.agents/skills", "beta", scripts=["run.sh", "old_helper.sh"])
    for w in worktrees:
        # Two skill paths in one worktree count it once.
        for d in (".agents/skills", ".claude/skills"):
            skill(w / d, "demo", scripts=["run.sh", "old_helper.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        f"stale skill copy: {main}/.agents/skills/demo: old_helper.sh: run apm install in {main} "
        "(also in 2 linked worktrees)"
    ]

    # Without the main checkout's copy, the worktree copies refresh with their branch: nothing to report.
    (main / ".agents/skills/demo/scripts/old_helper.sh").unlink()
    result = doctor(repo, home, tmp_path / "bin")
    assert (result.returncode, result.stdout) == (0, ""), result.stdout + result.stderr


def test_doctor_prints_nothing_when_only_linked_worktrees_hold_a_stale_copy(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["run.sh"])
    main = home / "dev/widgets"
    worktrees = (main / ".worktrees/a", home / "dev/widgets-worktrees/b")
    project_with_worktrees(main, *worktrees)
    (main / "apm.yml").write_text("name: widgets\n")
    for w in worktrees:
        skill(w / ".agents/skills", "demo", scripts=["run.sh", "old_helper.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert (result.returncode, result.stdout) == (0, ""), result.stdout + result.stderr


def test_doctor_folds_linked_worktrees_of_a_project_behind_the_pin_into_one_pack_behind_line(tmp_path):
    repo, home = make_checkout(tmp_path)
    for name in ("alpha", "beta"):
        skill(repo / ".agents/skills", name, scripts=["run.sh"])
    lock(repo, "0.26.0", ".agents/skills/alpha", ".agents/skills/beta")
    main = home / "dev/widgets"
    worktrees = (main / ".worktrees/a", main / ".worktrees/b")
    project_with_worktrees(main, *worktrees)
    for root in (main, *worktrees):
        for name in ("alpha", "beta"):
            skill(root / ".agents/skills", name, scripts=["run.sh", "old_helper.sh"])
        lock(root, "0.25.1", ".agents/skills/alpha", ".agents/skills/beta")

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        f"pack behind: {main} (no git origin) pack 0.25.1 behind 0.26.0: bump the project's pack "
        "(also in 2 linked worktrees)"
    ]


@pytest.mark.parametrize(
    "where, action",
    [
        ("dev/widgets", "run apm install in {home}/dev/widgets"),
        ("", "re-run bin/dotagents install"),
        ("dev/old-clone", DELETE),
    ],
    ids=["project-with-apm-yml", "global-skill-path", "other"],
)
def test_each_stale_copy_line_ends_with_the_action_that_clears_it(tmp_path, where, action):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    root = home / where
    if where == "dev/widgets":
        root.mkdir(parents=True)
        (root / "apm.yml").write_text("name: widgets\n")
    skill(root / ".agents/skills", "demo", scripts=["demo.sh", "old_helper.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        f"stale skill copy: {root}/.agents/skills/demo: old_helper.sh: {action.format(home=home)}"
    ]


def forwarder(root, name="orchestrating-agents", target="omnigent-agents"):
    skill(root, name, scripts=[])
    (root / name / "scripts/omnigent_agent.py").write_text(f'skill = "{target}"\n')


def test_install_puts_a_forwarders_target_beside_it_in_every_skills_dir(tmp_path):
    repo, home = make_checkout(tmp_path)
    forwarder(repo / ".agents/skills")
    skill(repo / ".agents/skills", "omnigent-agents", scripts=["omnigent_agent.py"])
    # An old full copy, as an earlier install left it; ~/.claude/skills links it.
    skill(home / ".agents/skills", "orchestrating-agents", scripts=["herdr_watch.sh"])
    (home / ".claude/skills").mkdir(parents=True)
    (home / ".claude/skills/orchestrating-agents").symlink_to("../../.agents/skills/orchestrating-agents")

    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 0, result.stdout + result.stderr
    for d in (".agents/skills", ".claude/skills"):
        assert (home / d / "omnigent-agents/SKILL.md").is_file(), d
    assert doctor(repo, home, tmp_path / "bin").stdout == ""


def snapshot(root):
    """Every path under root with what it is: a link's target, a file's bytes."""
    return {
        str(p.relative_to(root)): os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else "dir"
        for p in sorted(root.rglob("*"))
    }


@pytest.mark.parametrize("claude_forwarder", ["linked", "own-copy"])
@pytest.mark.parametrize("state", ["dangling-link", "link-into-another-repo", "missing"])
def test_install_puts_the_pack_copy_of_a_forwarders_target_over_a_link(tmp_path, state, claude_forwarder):
    repo, home = make_checkout(tmp_path)
    forwarder(repo / ".agents/skills")
    skill(repo / ".agents/skills", "omnigent-agents", scripts=["omnigent_agent.py"])
    agents, claude = home / ".agents/skills", home / ".claude/skills"
    agents.mkdir(parents=True)
    claude.mkdir(parents=True)
    # As the hand-made install left it: ~/.claude/skills links each skill into ~/.agents/skills,
    # or holds its own copy of the forwarder, with no forwarder in ~/.agents/skills.
    if claude_forwarder == "linked":
        forwarder(agents)
        (claude / "orchestrating-agents").symlink_to("../../.agents/skills/orchestrating-agents")
    else:
        forwarder(claude)
    (claude / "omnigent-agents").symlink_to("../../.agents/skills/omnigent-agents")
    other = tmp_path / "other-repo/.agents/plugins/omnigent/skills/omnigent-agents"
    if state == "link-into-another-repo":
        skill(other.parent, "omnigent-agents", scripts=["omnigent_agent.py", "old_helper.py"])
    if state != "missing":
        (agents / "omnigent-agents").symlink_to(other)

    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 0, result.stdout + result.stderr
    target = agents / "omnigent-agents"
    assert not target.is_symlink() and (target / "SKILL.md").is_file()
    assert sorted(p.name for p in (target / "scripts").iterdir()) == ["omnigent_agent.py"]
    assert os.readlink(claude / "omnigent-agents") == "../../.agents/skills/omnigent-agents"
    assert (claude / "omnigent-agents/SKILL.md").is_file()
    if state != "missing":
        assert os.readlink(home / ".dotagents-bak/.agents_skills_omnigent-agents") == str(other)
    assert doctor(repo, home, tmp_path / "bin").stdout == ""

    before = snapshot(home)
    again = run_install(repo, home, "--profile", "vps")
    assert again.returncode == 0, again.stdout + again.stderr
    assert snapshot(home) == before


@pytest.mark.parametrize("link", ["into-another-repo", "into-agents-skills-other-name"])
def test_install_judges_a_claude_forwarders_own_target_link(tmp_path, link):
    repo, home = make_checkout(tmp_path)
    forwarder(repo / ".agents/skills")
    skill(repo / ".agents/skills", "omnigent-agents", scripts=["omnigent_agent.py"])
    agents, claude = home / ".agents/skills", home / ".claude/skills"
    agents.mkdir(parents=True)
    forwarder(claude)
    if link == "into-another-repo":
        to = tmp_path / "other-repo/.agents/plugins/omnigent/skills/omnigent-agents"
        skill(to.parent, "omnigent-agents", scripts=["omnigent_agent.py"])
    else:
        skill(agents, "omnigent-agents-dev", scripts=["omnigent_agent.py"])
        to = "../../.agents/skills/omnigent-agents-dev"
    (claude / "omnigent-agents").symlink_to(to)

    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 0, result.stdout + result.stderr
    dest = claude / "omnigent-agents"
    if link == "into-another-repo":
        # Replaced by the pack's copy: the link names no ~/.agents/skills copy to repair.
        assert not dest.is_symlink() and (dest / "SKILL.md").is_file()
        assert os.readlink(home / ".dotagents-bak/.claude_skills_omnigent-agents") == str(to)
    else:
        # A link into ~/.agents/skills stays, under whatever name it uses there.
        assert os.readlink(dest) == to
        assert not (home / ".dotagents-bak").exists()
    assert not (agents / "omnigent-agents").exists()
    assert doctor(repo, home, tmp_path / "bin").stdout == ""


def test_install_keeps_a_copy_whose_pack_forwarder_has_no_target(tmp_path):
    repo, home = make_checkout(tmp_path)
    forwarder(repo / ".agents/skills")  # the pack lacks omnigent-agents
    skill(home / ".agents/skills", "orchestrating-agents", scripts=["herdr_watch.sh"])

    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode != 0
    assert "WARNING: kept" in result.stderr and "omnigent-agents" in result.stderr
    assert (home / ".agents/skills/orchestrating-agents/scripts/herdr_watch.sh").exists()
    assert not (home / ".dotagents-bak").exists()


def test_doctor_fails_on_a_forwarder_whose_target_is_missing(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo")
    forwarder(home / ".agents/skills")
    (home / ".claude/skills").mkdir(parents=True)
    (home / ".claude/skills/orchestrating-agents").symlink_to("../../.agents/skills/orchestrating-agents")
    skill(home / ".agents/skills", "omnigent-agents")  # beside the .agents copy only

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode != 0
    assert result.stdout == (
        f"broken forwarder: {home}/.claude/skills/orchestrating-agents needs the skill omnigent-agents "
        "beside it: re-run bin/dotagents install\n"
    )


def test_install_leaves_a_lock_that_apm_rewrote_as_it_was(tmp_path, monkeypatch):
    repo, home = make_checkout(tmp_path)
    lock(repo, "1.0.0", ".agents/skills/demo")
    before = (repo / "apm.lock.yaml").read_bytes()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "mise").write_text(f"#!/bin/sh\necho rewritten > {repo}/apm.lock.yaml\nmkdir -p {repo}/.agents/skills\n")
    (bindir / "mise").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")

    result = run_install(repo, home, "--profile", "vps")
    assert "INSTALLED: the pinned pack" in result.stdout, result.stdout + result.stderr
    assert (repo / "apm.lock.yaml").read_bytes() == before


def hashed_lock(root, version, rel_file, digest):
    root.mkdir(parents=True, exist_ok=True)
    (root / "apm.lock.yaml").write_text(
        f"dependencies:\n- repo_url: x/pack\n  version: {version}\n  deployed_files:\n  - {rel_file}\n"
        f"  deployed_file_hashes:\n    {rel_file}: sha256:{digest}\n"
    )


def consumer_with_extra_script(tmp_path, repo):
    project = tmp_path / "home/dev/proj"
    skill(project / ".agents/skills", "demo", scripts=["run.sh", "old_helper.sh"])
    lock(project, "0.26.0", ".agents/skills/demo")
    return project


def test_doctor_refuses_to_judge_consumers_when_its_own_pack_is_stale(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["run.sh"])
    hashed_lock(repo, "0.26.0", ".agents/skills/demo/SKILL.md", "0" * 64)
    consumer_with_extra_script(tmp_path, repo)
    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1
    assert "own pinned pack is stale" in result.stdout
    assert "1 changed" in result.stdout
    assert "mise run agent-sync" in result.stdout
    assert "stale skill copy" not in result.stdout


def test_doctor_refuses_to_judge_consumers_when_its_own_pack_lacks_a_locked_file(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["run.sh"])
    lock(repo, "0.26.0", ".agents/skills/demo", ".agents/skills/gone")
    consumer_with_extra_script(tmp_path, repo)
    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1
    assert "own pinned pack is stale" in result.stdout
    assert "1 missing" in result.stdout
    assert ".agents/skills/gone" in result.stdout
    assert "mise run agent-sync" in result.stdout
    assert "stale skill copy" not in result.stdout


def test_doctor_judges_consumers_when_its_own_pack_matches_the_lock(tmp_path):
    import hashlib

    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["run.sh"])
    digest = hashlib.sha256((repo / ".agents/skills/demo/SKILL.md").read_bytes()).hexdigest()
    hashed_lock(repo, "0.26.0", ".agents/skills/demo/SKILL.md", digest)
    project = consumer_with_extra_script(tmp_path, repo)
    result = doctor(repo, home, tmp_path / "bin")
    assert "own pinned pack is stale" not in result.stdout
    assert f"stale skill copy: {project}/.agents/skills/demo" in result.stdout


def hashed_files_lock(root, version, files_to_digests):
    root.mkdir(parents=True, exist_ok=True)
    deployed = "".join(f"  - {rel}\n" for rel in files_to_digests)
    hashes = "".join(f"    {rel}: sha256:{digest}\n" for rel, digest in files_to_digests.items())
    (root / "apm.lock.yaml").write_text(
        f"dependencies:\n- repo_url: x/pack\n  version: {version}\n  deployed_files:\n{deployed}"
        f"  deployed_file_hashes:\n{hashes}"
    )


def test_doctor_does_not_flag_stale_skill_copy_when_repo_matches_its_own_lock(tmp_path):
    import hashlib

    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["run.sh"])
    lock(repo, "0.37.203", ".agents/skills/demo")

    # 1. Pinned repo behind a newer global pack, matching its own apm.lock.yaml across
    #    .agents/, .claude/, and apm_modules/ -> only `pack behind`, never `stale skill copy`.
    behind = home / "dev/pinned-behind"
    behind.mkdir(parents=True)
    (behind / "apm.yml").write_text("name: pinned-behind\n")
    content = b"print('pinned')\n"
    digest = hashlib.sha256(content).hexdigest()
    files_to_digests = {}
    for d in (".agents/skills", ".claude/skills"):
        skill(behind / d, "demo", scripts=["run.sh", "digest_html.py"])
        (behind / d / "demo/scripts/digest_html.py").write_bytes(content)
        files_to_digests[f"{d}/demo/scripts/run.sh"] = hashlib.sha256(
            (behind / d / "demo/scripts/run.sh").read_bytes()
        ).hexdigest()
        files_to_digests[f"{d}/demo/scripts/digest_html.py"] = digest
    skill(behind / "apm_modules/x/pack/skills", "demo", scripts=["run.sh", "digest_html.py"])
    (behind / "apm_modules/x/pack/skills/demo/scripts/digest_html.py").write_bytes(content)
    hashed_files_lock(behind, "0.37.192", files_to_digests)

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "stale skill copy" not in result.stdout
    assert result.stdout.splitlines() == [
        f"pack behind: {behind} (no git origin) pack 0.37.192 behind 0.37.203: bump the project's pack"
    ]

    # 2. Repo matching its own apm.lock.yaml at the same version as the global pack
    #    (even when a locked script is absent from the global pack) -> clean exit 0.
    hashed_files_lock(behind, "0.37.203", files_to_digests)
    clean = doctor(repo, home, tmp_path / "bin")
    assert (clean.returncode, clean.stdout) == (0, ""), clean.stdout + clean.stderr


def test_doctor_ignores_vendored_copies_with_different_content(tmp_path):
    import hashlib

    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["digest_html.py"])
    lock(repo, "0.37.203", ".agents/skills/demo")

    project = home / "dev/widgets"
    project.mkdir(parents=True)
    (project / "apm.yml").write_text("name: widgets\n")
    content = b"print('pinned')\n"
    digest = hashlib.sha256(content).hexdigest()
    skill(project / ".agents/skills", "demo", scripts=["digest_html.py"])
    (project / ".agents/skills/demo/scripts/digest_html.py").write_bytes(content)
    hashed_files_lock(project, "0.37.203", {".agents/skills/demo/scripts/digest_html.py": digest})

    # Vendored copies with different content (both inside a skill's scripts and in a package tree).
    for vendored in (
        project / ".agents/skills/demo/scripts/_vendored/digest_html.py",
        project / "pkg/_vendored/digest_html.py",
        project / "pkg/_vendored/.agents/skills/demo/scripts/digest_html.py",
    ):
        vendored.parent.mkdir(parents=True, exist_ok=True)
        vendored.write_bytes(b"print('vendored-different')\n")

    result = doctor(repo, home, tmp_path / "bin")
    assert (result.returncode, result.stdout) == (0, ""), result.stdout + result.stderr


def test_doctor_still_reports_genuine_drift_against_repos_own_lock(tmp_path):
    import hashlib

    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["digest_html.py"])
    lock(repo, "0.37.203", ".agents/skills/demo")

    project = home / "dev/drifted"
    project.mkdir(parents=True)
    (project / "apm.yml").write_text("name: drifted\n")
    pinned_content = b"print('pinned')\n"
    digest = hashlib.sha256(pinned_content).hexdigest()
    for d in (".agents/skills", ".claude/skills"):
        skill(project / d, "demo", scripts=["digest_html.py"])
        (project / d / "demo/scripts/digest_html.py").write_bytes(pinned_content)
    hashed_files_lock(
        project,
        "0.37.192",
        {
            ".agents/skills/demo/scripts/digest_html.py": digest,
            ".claude/skills/demo/scripts/digest_html.py": digest,
        },
    )

    # Introduce genuine drift: modified hash in .claude/ and an extra untracked script in .agents/.
    (project / ".claude/skills/demo/scripts/digest_html.py").write_bytes(b"print('drifted')\n")
    (project / ".agents/skills/demo/scripts/leftover.py").write_bytes(b"print('leftover')\n")

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert sorted(result.stdout.splitlines()) == [
        f"stale skill copy: {project}/.agents/skills/demo: leftover.py: run apm install in {project}",
        f"stale skill copy: {project}/.claude/skills/demo: digest_html.py: run apm install in {project}",
    ]


PRUNED_TREES = (
    ".build", "build", "DerivedData", ".swiftpm", "Pods", "Carthage", ".venv", "venv", ".tox", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "target", ".gradle", "dist", ".next", ".nuxt", ".turbo", ".parcel-cache",
    ".pnpm-store", ".npm", ".yarn", ".cargo", ".rustup", "My.app", "My.xcarchive", "My.framework", "My.dSYM", ".local", "site-packages", ".pyenv", ".nvm", ".rbenv",
    ".asdf", ".mise", ".docker", ".orbstack", ".colima", ".android", ".m2", ".cocoapods", ".pub-cache",
)  # fmt: skip


def test_doctor_skips_build_and_venv_trees_but_not_the_real_copy_beside_them(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    lock(repo, "0.25.0", ".agents/skills/demo")
    for d in PRUNED_TREES:
        skill(home / "dev/x" / d / "sub/.claude/skills", "demo", scripts=["post_demo.sh"])
    skill(home / "dev/x/.claude/skills", "demo", scripts=["post_demo.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [f"stale skill copy: {home}/dev/x/.claude/skills/demo: post_demo.sh: {DELETE}"]


def test_doctor_skips_the_app_and_media_folders_only_at_the_top_of_home(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    lock(repo, "0.25.0", ".agents/skills/demo")
    names = ("Applications", "Downloads", "Movies", "Pictures", "Music")
    for d in names:
        skill(home / d / "x/.claude/skills", "demo", scripts=["post_demo.sh"])
        # A project folder of the same name further down is still scanned.
        skill(home / "dev" / d / ".claude/skills", "demo", scripts=["post_demo.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert sorted(result.stdout.splitlines()) == sorted(
        f"stale skill copy: {home}/dev/{d}/.claude/skills/demo: post_demo.sh: {DELETE}" for d in names
    )


def test_doctor_skips_actions_runner_work_folders(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    lock(repo, "0.25.0", ".agents/skills/demo")
    # A runner's job checkout is rewritten by the next job; a real checkout beside it is not.
    skill(home / "actions-runner/r1/_work/repo/repo/.claude/skills", "demo", scripts=["post_demo.sh"])
    skill(home / "actions-runner/repo/.claude/skills", "demo", scripts=["post_demo.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    found = f"{home}/actions-runner/repo/.claude/skills/demo"
    assert result.stdout.splitlines() == [f"stale skill copy: {found}: post_demo.sh: {DELETE}"]


def test_doctor_stops_scanning_below_depth_11(tmp_path):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    lock(repo, "0.25.0", ".agents/skills/demo")
    worktree_skills = "repo/.claude/worktrees/br/.agents/skills"
    # The script is 11 levels below home in the first copy and 12 in the second.
    skill(home / "a/b" / worktree_skills, "demo", scripts=["post_demo.sh"])
    skill(home / "a/b/c" / worktree_skills, "demo", scripts=["post_demo.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    found = f"{home}/a/b/{worktree_skills}/demo"
    assert result.stdout.splitlines() == [f"stale skill copy: {found}: post_demo.sh: {DELETE}"]


@pytest.mark.parametrize("harness", [".claude", ".agents", ".codex", ".claude-knowledge"])
def test_doctor_scans_a_skill_or_script_dir_named_like_a_build_tree(tmp_path, harness):
    repo, home = make_checkout(tmp_path)
    skill(repo / ".agents/skills", "build", scripts=["demo.sh"])
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    skill(home / "dev/x" / harness / "skills", "build", scripts=["post_demo.sh"])
    skill(home / "dev/x" / harness / "skills", "demo", scripts=["demo.sh"])
    nested = home / "dev/x" / harness / "skills/demo/scripts/dist"
    nested.mkdir()
    (nested / "old.sh").write_text("#!/bin/sh\n")

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    found = sorted(line.split(": ")[1:3] for line in result.stdout.splitlines())
    skills = f"{home}/dev/x/{harness}/skills"
    assert found == [[f"{skills}/build", "post_demo.sh"], [f"{skills}/demo", "dist/old.sh"]], result.stdout


def test_doctor_scans_a_home_dir_named_like_a_build_tree(tmp_path):
    repo, _ = make_checkout(tmp_path)
    home = tmp_path / "build"
    skill(repo / ".agents/skills", "demo", scripts=["demo.sh"])
    skill(home / ".claude/skills", "demo", scripts=["post_demo.sh"])

    result = doctor(repo, home, tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"{home}/.claude/skills/demo: post_demo.sh" in result.stdout

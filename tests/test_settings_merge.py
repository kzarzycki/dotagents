import json

import pytest

from test_install_subsets import make_checkout, run_install


def test_install_keeps_host_settings_the_repo_does_not_set(tmp_path):
    repo, home = make_checkout(tmp_path)
    settings = home / ".claude/settings.json"
    assert run_install(repo, home, "--profile", "vps").returncode == 0
    fresh = json.loads(settings.read_text())

    host = json.loads(settings.read_text())
    host["env"]["CLAUDE_CODE_ENABLE_TELEMETRY"] = "0"
    host["permissions"]["additionalDirectories"] = ["/srv/host"]
    host["enabledPlugins"] = {**host["enabledPlugins"], "stale@host-market": False, "ponytail@host-market": True}
    host["extraKnownMarketplaces"]["host-market"] = {"source": {"source": "github", "repo": "x/y"}}
    # Host key order differs from the repo's; it must not show up as a change.
    host = {"model": "opus", **dict(reversed(list(host.items())))}
    host["permissions"]["allow"].insert(0, "Bash(host-only:*)")
    host["autoMode"]["allow"].insert(1, "A host-only auto-mode rule.")
    settings.write_text(json.dumps(host, indent=2) + "\n")

    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 0, result.stdout + result.stderr
    got = json.loads(settings.read_text())
    assert got["model"] == "opus"
    assert got["env"] == fresh["env"] and got["hooks"] == fresh["hooks"]
    assert got["permissions"]["allow"] == ["Bash(host-only:*)"] + fresh["permissions"]["allow"]
    assert got["permissions"]["additionalDirectories"] == ["/srv/host"]
    assert got["autoMode"]["allow"] == [
        fresh["autoMode"]["allow"][0],
        "A host-only auto-mode rule.",
        *fresh["autoMode"]["allow"][1:],
    ]
    assert got["enabledPlugins"] == {**fresh["enabledPlugins"], "ponytail@host-market": True}
    assert got["extraKnownMarketplaces"] == {
        **fresh["extraKnownMarketplaces"],
        "host-market": host["extraKnownMarketplaces"]["host-market"],
    }
    # The printed diff carries only the repo's changes.
    own = result.stdout.split(f"UPDATED {settings}:", 1)[1].split("UPDATED ", 1)[0]  # not the Codex config's diff
    changed = [l for l in own.splitlines() if l.startswith(("+", "-")) and not l.startswith(("+++", "---"))]
    # (Sorted-key diffs also move a trailing comma, hence the comma-insensitive match.)
    changed = [
        l.rstrip(",")
        for l in changed
        if l.rstrip(",") != '-    "self-compact@claude-mods": true'
        and l.rstrip(",") != '+    "self-compact@claude-mods": true'
    ]
    assert sorted(changed) == [
        '+    "CLAUDE_CODE_ENABLE_TELEMETRY": "1"',
        '-    "CLAUDE_CODE_ENABLE_TELEMETRY": "0"',
        '-    "stale@host-market": false',
    ], own

    before = settings.read_bytes()
    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 0 and "UPDATED" not in result.stdout
    assert settings.read_bytes() == before


def _settings_stdout(repo, home):
    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_install_prints_a_sorted_key_diff_only_for_a_real_settings_change(tmp_path):
    repo, home = make_checkout(tmp_path)
    settings = home / ".claude/settings.json"
    _settings_stdout(repo, home)
    header = f"UPDATED {settings}:"

    # An unchanged file prints nothing.
    assert "UPDATED" not in _settings_stdout(repo, home)

    # Reordering keys without changing values prints no diff.
    data = json.loads(settings.read_text())
    settings.write_text(json.dumps(dict(reversed(list(data.items()))), indent=2) + "\n")
    assert header not in _settings_stdout(repo, home)

    # Reordering keys inside a repo-owned object changes the bytes yet prints no diff.
    data = json.loads(settings.read_text())
    data["env"] = dict(reversed(list(data["env"].items())))
    settings.write_text(json.dumps(data, indent=2) + "\n")
    assert header not in _settings_stdout(repo, home)

    # Changing one repo-owned key prints that key's old and new value, headed by its file.
    data = json.loads(settings.read_text())
    key = "CLAUDE_CODE_ENABLE_TELEMETRY"
    old, new = data["env"][key], "switched-off"
    data["env"][key] = new
    settings.write_text(json.dumps(data, indent=2) + "\n")
    out = _settings_stdout(repo, home)
    assert out.count(header) == 1
    diff = out.split(header, 1)[1]
    assert f'-    "{key}": "{new}"' in diff
    assert f'+    "{key}": "{old}"' in diff


def test_the_compact_window_is_a_setting_so_a_launch_flag_can_lower_it(tmp_path):
    # Claude Code ranks CLAUDE_CODE_AUTO_COMPACT_WINDOW above --autocompact, and
    # --autocompact above autoCompactWindow, so the default lives in the setting.
    repo, home = make_checkout(tmp_path)
    settings = home / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"env": {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "330000"}}) + "\n")
    for profile in ("mac", "vps", "remote", "mac,work"):
        result = run_install(repo, home, "--profile", profile)
        assert result.returncode == 0, result.stdout + result.stderr
        got = json.loads(settings.read_text())
        assert got["autoCompactWindow"] == 200000 and "CLAUDE_CODE_AUTO_COMPACT_WINDOW" not in got["env"], profile


def test_unparsable_host_settings_are_left_alone(tmp_path):
    repo, home = make_checkout(tmp_path)
    settings = home / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text("{ not json")
    result = run_install(repo, home, "--profile", "vps")
    assert result.returncode == 1 and "left unchanged" in result.stderr
    assert settings.read_text() == "{ not json"


def test_a_stacked_work_profile_turns_telemetry_off_over_mac(tmp_path):
    repo, home = make_checkout(tmp_path)
    codex = home / ".codex/config.toml"
    codex.parent.mkdir()
    codex.write_text('model = "x"\n')
    assert run_install(repo, home, "--profile", "mac").returncode == 0
    assert "[otel]" in codex.read_text()

    result = run_install(repo, home, "--profile", "mac,work")
    assert result.returncode == 0, result.stdout + result.stderr
    got = json.loads((home / ".claude/settings.json").read_text())
    mac = json.loads((repo / "home/.claude/settings.mac.json").read_text())
    assert got["env"]["CLAUDE_CODE_ENABLE_TELEMETRY"] == "0"
    assert got["theme"] == mac["theme"]  # the mac overlay still applies
    assert "[otel]" not in codex.read_text()
    assert (home / ".dotagents-profile").read_text() == "mac,work\n"


def test_the_work_overlay_writes_omnigents_telemetry_allowlist_and_mac_removes_it(tmp_path):
    repo, home = make_checkout(tmp_path)
    (home / ".omnigent").mkdir()
    allow = home / ".omnigent/telemetry-allowlist.json"

    result = run_install(repo, home, "--profile", "mac,work")
    assert result.returncode == 0, result.stdout + result.stderr
    got = json.loads(allow.read_text())
    shared = json.loads((repo / "home/.claude/settings.shared.json").read_text())
    assert got["managedBy"] == "dotagents"
    assert got["endpoint"] == shared["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"]
    assert "github.com/kzarzycki/agent-skills" in got["repos"]
    assert "dotagents" not in json.loads((home / ".claude/settings.json").read_text())

    assert run_install(repo, home, "--profile", "mac").returncode == 0
    assert not allow.exists()  # a personal host: no allowlist, every project exports

    allow.write_text('{"endpoint": "http://mine", "repos": []}')  # hand-written: not ours
    result = run_install(repo, home, "--profile", "mac,work")
    assert "not managed by dotagents" in result.stderr
    assert json.loads(allow.read_text()) == {"endpoint": "http://mine", "repos": []}


def test_a_hosts_directory_marketplace_wins_and_work_pins_decision_model_to_claude(tmp_path):
    repo, home = make_checkout(tmp_path)
    settings = home / ".claude/settings.json"
    assert run_install(repo, home, "--profile", "mac,work").returncode == 0
    fresh = json.loads(settings.read_text())
    assert fresh["extraKnownMarketplaces"]["claude-mods"] == {
        "source": {"source": "github", "repo": "kzarzycki/claude-mods"},
        "autoUpdate": True,
    }
    assert fresh["pluginConfigs"] == {
        "compact-methods@claude-mods": {
            "options": {"autoMethod": "shake", "protectTokens": 20000, "minSavings": 35000}
        },
        "decision-model@claude-mods": {"options": {"backend": "claude"}},
    }

    host = json.loads(settings.read_text())
    checkout = {"source": {"source": "directory", "path": "/src/claude-mods"}}
    host["extraKnownMarketplaces"]["claude-mods"] = checkout
    host["extraKnownMarketplaces"]["powerpoint-mcp"] = {"source": {"source": "github", "repo": "fork/powerpoint-mcp"}}
    host["pluginConfigs"] = {
        "auto-effort@inline": {"options": {"maxEffort": "high"}},
        "decision-model@claude-mods": {"options": {"backend": "auto", "claudeModel": "sonnet"}},
    }
    settings.write_text(json.dumps(host, indent=2) + "\n")

    result = run_install(repo, home, "--profile", "mac,work")
    assert result.returncode == 0, result.stdout + result.stderr
    got = json.loads(settings.read_text())
    assert got["extraKnownMarketplaces"]["claude-mods"] == checkout
    assert "NOTE: marketplace claude-mods keeps this host's directory source /src/claude-mods" in result.stdout
    # Only a directory source is a development override; any other host source is the repo's again.
    assert got["extraKnownMarketplaces"]["powerpoint-mcp"] == fresh["extraKnownMarketplaces"]["powerpoint-mcp"]
    assert got["pluginConfigs"] == {
        "auto-effort@inline": {"options": {"maxEffort": "high"}},
        "compact-methods@claude-mods": {
            "options": {"autoMethod": "shake", "protectTokens": 20000, "minSavings": 35000}
        },
        "decision-model@claude-mods": {"options": {"backend": "claude", "claudeModel": "sonnet"}},
    }
    assert "NOTE: marketplace" in run_install(repo, home, "--profile", "mac,work", "--dry-run").stdout

    # Removing the host's entry brings the managed source back.
    del got["extraKnownMarketplaces"]["claude-mods"]
    settings.write_text(json.dumps(got, indent=2) + "\n")
    result = run_install(repo, home, "--profile", "mac,work")
    assert "NOTE: marketplace" not in result.stdout
    assert (
        json.loads(settings.read_text())["extraKnownMarketplaces"]["claude-mods"]
        == fresh["extraKnownMarketplaces"]["claude-mods"]
    )


def test_install_drops_orca_hooks_a_host_still_carries(tmp_path):
    # The repo's hooks block replaces the host's wholesale, so entries Orca wrote
    # into a host's settings disappear on the next install.
    repo, home = make_checkout(tmp_path)
    settings = home / ".claude/settings.json"
    assert run_install(repo, home, "--profile", "vps").returncode == 0
    orca = {
        "type": "command",
        "command": 'if [ -x "$HOME/.orca/agent-hooks/claude-hook.sh" ]; then /bin/sh "$HOME/.orca/agent-hooks/claude-hook.sh"; fi',
    }
    host = json.loads(settings.read_text())
    for event in ("PreToolUse", "PostToolUse", "PostToolUseFailure", "PermissionRequest"):
        host["hooks"].setdefault(event, []).append({"matcher": "*", "hooks": [orca]})
    settings.write_text(json.dumps(host, indent=2) + "\n")

    assert run_install(repo, home, "--profile", "vps").returncode == 0
    assert ".orca" not in settings.read_text()


def test_a_personal_install_keeps_code_mode_on_and_a_work_install_keeps_it_off(tmp_path):
    repo, home = make_checkout(tmp_path)
    settings = home / ".claude/settings.json"
    assert run_install(repo, home, "--profile", "mac").returncode == 0
    got = json.loads(settings.read_text())
    assert got["enabledPlugins"]["code-mode@claude-mods"] is True
    assert got["pluginConfigs"]["code-mode@claude-mods"]["options"]["mode"] == "exclusive"
    assert got["permissions"].get("deny", []) == []

    got["enabledPlugins"]["code-mode@claude-mods"] = True  # a host that has it on
    settings.write_text(json.dumps(got, indent=2) + "\n")
    assert run_install(repo, home, "--profile", "mac").returncode == 0
    assert json.loads(settings.read_text())["enabledPlugins"]["code-mode@claude-mods"] is True

    fresh = tmp_path / "work"
    fresh.mkdir()
    assert run_install(repo, fresh, "--profile", "mac,work").returncode == 0
    work = json.loads((fresh / ".claude/settings.json").read_text())
    assert work["enabledPlugins"]["code-mode@claude-mods"] is False
    assert "code-mode@claude-mods" not in work.get("pluginConfigs", {})

    assert run_install(repo, home, "--profile", "mac,work").returncode == 0  # a host that had it on
    switched = json.loads(settings.read_text())
    assert switched["enabledPlugins"]["code-mode@claude-mods"] is False
    assert "code-mode@claude-mods" not in switched.get("pluginConfigs", {})  # the host's saved mode goes too


@pytest.mark.parametrize("profile", ["mac", "vps", "remote", "mac,work"])
def test_every_profile_auto_updates_the_claude_mods_marketplace(tmp_path, profile):
    # Claude Code refreshes a third-party marketplace only with autoUpdate, so without it a host keeps the mods it first installed.
    repo, home = make_checkout(tmp_path)
    assert run_install(repo, home, "--profile", profile).returncode == 0
    got = json.loads((home / ".claude/settings.json").read_text())
    assert {k for k, v in got["extraKnownMarketplaces"].items() if v.get("autoUpdate")} == {"claude-mods"}


@pytest.mark.parametrize("profile", ["mac", "vps", "remote", "mac,work"])
def test_compact_methods_is_enabled_and_preserves_host_plugin_settings(tmp_path, profile):
    repo, home = make_checkout(tmp_path)
    settings = home / ".claude/settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(
        json.dumps(
            {
                "enabledPlugins": {"custom-plugin@host-market": True},
                "pluginConfigs": {
                    "custom-plugin@host-market": {"options": {"customFlag": True}},
                    "compact-methods@claude-mods": {
                        "options": {
                            "autoMethod": "handoff",
                            "handoffMaxTokens": 8000,
                        }
                    },
                },
            },
            indent=2,
        )
        + "\n"
    )

    result = run_install(repo, home, "--profile", profile)
    assert result.returncode == 0, result.stdout + result.stderr
    got = json.loads(settings.read_text())

    assert got["enabledPlugins"]["compact-methods@claude-mods"] is True
    assert got["enabledPlugins"]["self-compact@claude-mods"] is True
    assert got["enabledPlugins"]["custom-plugin@host-market"] is True
    assert got["pluginConfigs"]["custom-plugin@host-market"] == {"options": {"customFlag": True}}
    assert got["pluginConfigs"]["compact-methods@claude-mods"] == {
        "options": {
            "autoMethod": "shake",
            "protectTokens": 20000,
            "minSavings": 35000,
            "handoffMaxTokens": 8000,
        }
    }

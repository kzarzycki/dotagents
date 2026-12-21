"""Guard: no versioned Claude model ID under home/ or bin/.

Defaults use the unversioned aliases (opus, sonnet, haiku, fable): a versioned ID breaks once a harness
drops it from its model list.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
VERSIONED_ID = re.compile(r"claude-(?:opus|sonnet|haiku|fable)-\d+(?:-\d+)?", re.IGNORECASE)

# path -> why that file needs a versioned ID. An entry whose file no longer has one fails the test: remove it.
ALLOWLIST = {
    # the omp harness requires versioned model IDs
    "home/.omp/agent/config.yml",
}


def scan(path, text, allowlist=ALLOWLIST):
    """The versioned Claude model IDs in `text`, as "path:line: id"; none for an allowlisted path."""
    if path in allowlist:
        return []
    return [
        f"{path}:{number}: {match.group()}"
        for number, line in enumerate(text.splitlines(), 1)
        for match in VERSIONED_ID.finditer(line)
    ]


def tracked_texts():
    """{path: text} of every tracked file under home/ and bin/."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "home", "bin"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    texts = {}
    for path in filter(None, listed.split("\0")):
        file = ROOT / path
        # a symlink's own content is its target; a tracked target is listed and scanned by itself
        texts[path] = os.readlink(file) if file.is_symlink() else file.read_text(errors="replace")
    return texts


def test_no_versioned_claude_id_outside_the_allowlist():
    found = [hit for path, text in tracked_texts().items() for hit in scan(path, text)]
    assert not found, "use the unversioned alias, or add the file to ALLOWLIST with its reason:\n" + "\n".join(found)


def test_every_allowlist_entry_is_tracked_and_still_matches():
    texts = tracked_texts()
    stale = [path for path in ALLOWLIST if not scan(path, texts.get(path, ""), allowlist=())]
    assert not stale, f"remove from ALLOWLIST (file gone, untracked or without a versioned ID): {stale}"


@pytest.mark.parametrize(
    "model", ["claude-opus-5-6", "claude-sonnet-5-5", "claude-fable-5-2", "claude-haiku-5", "Claude-Opus-5-6"]
)
def test_scan_reports_a_versioned_id(model):
    assert scan("home/x.yml", f"a: b\nmodel: anthropic/{model}:auto\n") == [f"home/x.yml:2: {model}"]


@pytest.mark.parametrize("text", ["model: opus", "model: sonnet", "model: haiku", "model: fable", "claude-opus"])
def test_scan_passes_an_unversioned_alias(text):
    assert scan("home/x.yml", text) == []


def test_scan_skips_an_allowlisted_path():
    assert scan("home/x.yml", "claude-opus-5-6", allowlist={"home/x.yml"}) == []

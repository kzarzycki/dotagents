"""The setup's loop config, home/.agents/loop.yml: which verifier every machine starts with.

The schema is the pack's (`mise run lint:loop-config`); CI installs the pack only after pytest, so this reads the text
with the standard library.
"""

import re
from pathlib import Path

CONFIG = (Path(__file__).resolve().parent.parent / "home" / ".agents" / "loop.yml").read_text()
CODE = "\n".join(line for line in CONFIG.splitlines() if line.strip() and not line.lstrip().startswith("#"))


def _verifier() -> str:
    return re.search(r"^  verifier:\n((?:    .*\n)+)", CODE + "\n", re.M).group(1)


def test_verifier_is_cloud_first_across_families():
    block = _verifier()
    assert "    cross_family: preferred\n" in block
    assert re.findall(r"harness: (\S+)\n\s+model: (\S+)", block) == [
        ("agy-cloud", "gemini-4-neon-medium"),
        ("claude-cloud", "opus"),
        ("codex", "gpt-6.3-astra"),
        ("agy", "gemini-4-neon-medium"),
        ("claude", "opus"),
    ]


def test_claude_cloud_verifier_names_its_effort():
    # the pack refuses a claude-cloud verifier start that no effort is given for
    assert re.search(r"harness: claude-cloud\n\s+model: opus\n\s+effort: high\n", _verifier())


def test_codex_is_enabled_as_verifier():
    assert "\nharnesses: [claude, agy, codex]\n" in CODE
    assert re.search(r"harness: codex\n\s+model: gpt-6\.3-astra\n", _verifier())

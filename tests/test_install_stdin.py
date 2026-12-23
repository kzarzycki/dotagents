"""Install never reads its stdin, so a terminal or an open pipe cannot hang it (#300)."""

import os
import signal
import subprocess

from test_install_subsets import make_checkout


def test_skill_without_scripts_does_not_wait_on_stdin(tmp_path):
    repo, home = make_checkout(tmp_path)
    (home / ".claude/skills/plain").mkdir(parents=True)
    (home / ".claude/skills/plain/SKILL.md").write_text("---\nname: plain\n---\n")
    # a pipe whose write end stays open: a read from it never sees EOF
    read, write = os.pipe()
    try:
        with (tmp_path / "out").open("w+") as out:
            install = subprocess.Popen(
                ["/bin/bash", str(repo / "bin/dotagents"), "install", "--no-pull", "--only", ".agents"],
                env={**os.environ, "HOME": str(home)},
                stdin=read,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                code = install.wait(timeout=30)
            finally:
                if install.poll() is None:
                    os.killpg(install.pid, signal.SIGKILL)
                    install.wait()
            out.seek(0)
            assert code == 0, out.read()
    finally:
        os.close(read)
        os.close(write)

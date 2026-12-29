#!/bin/sh
f=home/.agents/AGENTS.md
grep -qF 'Run only the privileged command under `osudo`' "$f" &&
    grep -qF 'osudo du -xhd1 /var | sort -hr' "$f" &&
    grep -qF 'Never `osudo bash -c "... | ..."` or `osudo sh -c "... | ..."`' "$f"

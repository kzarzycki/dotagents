#!/bin/sh
f=home/.agents/chief-of-staff.md
test "$(wc -l < "$f")" -le 29 &&
    sed -n '/^## Judgement$/,/^## Coordinating$/p' "$f" | grep -q 'Continuous systemic improvement:'

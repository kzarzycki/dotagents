# Loop facts

The prose the `engineering-loop` skill reads at every step but the gate. The policy is `.gatekeeper.yml`, the
loop's operational config `.agents/loop.yml`, and the ledger of known limitations `docs/ledger.md`.

## Owner

`kzarzycki`

## Proof on a branch

Run from the branch, never against the real `$HOME`:

- Install: `HOME=$(mktemp -d) bin/dotagents install --no-pull`, then check the expected files land at the right `~/`-paths.
- Git hooks: `HOME=$(mktemp -d) bin/dotagents arm-hooks --root <dir>`, then clone or commit through the sandbox template.
- Everything else: `mise run check`.

## Acceptance references

1. The real tools' behaviour (git, bash, zsh, Claude Code, Codex, pre-commit) in a sandbox `HOME`.
2. The tools' own documentation.

## Approvals

Only people approve; `spec.auto: true` in `.gatekeeper.yml` is the owner's standing approval of every spec no risk level
holds. The merge proof is the `check` check that GitHub Actions (`.github/workflows/ci.yml`) runs on
the PR head: `mise run check-fast` (the affected tests and the frozen agent-config check; the full `mise run check` runs nightly), `checks.changed` in `.gatekeeper.yml`, on every PR with no path filter, since a required check a
filter skips never reports. The `high` row of `risk.levels` holds a change to `.gatekeeper.yml`, `.agents/loop.yml` or
`.github/**` (its `paths`), since each changes how every later PR is judged: its spec waits for the owner, and the merge
then runs on the gates. `when: {verifier: true}` on that row lets the verifier decide what else is high risk: a pass on
the head whose `Risk:` line says anything but `low`, or a `risk:high` label, holds the merge for the owner's
`approved:merge`, since the spec was approved without that rating. `risk:critical` always waits for the owner at merge.

## In use

Only the owner and their agents, on their Macs and a Linux VPS, each running
`bin/dotagents install` from a checkout. A finding is judged by what a machine running
install, or an agent shell it configures, hits. The repo is public: nothing on GitHub
names a host, a path or a session. `.gatekeeper.yml` deliberately has no `tracker` section, since its label checks would need
labels this repo doesn't use; this paragraph holds its Never on GitHub rule.

## Worktree

`git worktree add ../dotagents-worktrees/<branch> -b <branch> origin/main`, then in it
`mise trust` and `mise run setup:dev`, which installs the gitignored skills the loop's
tasks call. Remove it with `git worktree remove`.

## Affected tests

`mise run test:affected` (inside `checks.changed`) reads only `git diff` against `GATE_BASE` (else `origin/main`), so it needs no saved state on a fresh clone or in CI, and runs everything when the base can't be diffed, or when the change touches anything but test files and docs: the installer tests read `home/`, `bin/` and `lib/` through paths no name search sees, so the selection only narrows a tests-only or docs-only change. CI runs it on a PR and on push to main (`mise run check-fast`); the nightly workflow runs the full `mise run check`, so a break the selection misses shows up there.

## Verifier checklist

- Run install and `arm-hooks` only in a sandbox `HOME`.

# dotagents

A git repo holding the canonical configuration for any CLI agent the user runs (Claude Code today; Codex, pi, others later). One source of truth, one install command, identical state across every machine.

## Layout

```
dotagents/
├── README.md
├── AGENTS.md           ← meta: instructions for agents working on THIS repo
├── bin/
│   ├── dotagents       ← the install command
│   └── remote-setup.sh ← Claude Code on the web bootstrap (clone/find + install --profile remote)
├── patches/            ← overlay scripts run by SessionStart hooks
│   ├── dev-marketplace/← live-dev plugin linker + tracked marketplace.json
│   ├── pixelrag/       ← per-machine pixelshot binary bootstrap
│   ├── omp/             ← per-machine OMP plugin bootstrap
│   └── remote/          ← Claude Code on the web per-session dotagents pull
└── home/               ← install payload; 1:1 mirror of ~/
    ├── .agents/
    │   ├── AGENTS.md   ← canonical user behavioral spec, including Ponytail
    │   ├── chief-of-staff.md ← coordinator preferences a chief-of-staff home includes
    │   ├── loop.yml    ← the setup's loop config: harness and model per role (see Local overrides)
    │   └── env.sh      ← shell extensions for managed tools (PATH, tool env)
    ├── .claude/
    │   ├── CLAUDE.md            ← in-repo symlink → ../.agents/AGENTS.md
    │   ├── settings.shared.json ← config common to every machine
    │   ├── settings.<profile>.json
    │   ├── statusline.sh
    │   └── commands/
    ├── .codex/
    │   └── AGENTS.md             ← in-repo symlink → ../.agents/AGENTS.md
    ├── .gemini/
    │   ├── GEMINI.md             ← in-repo symlink → ../.agents/AGENTS.md
    │   └── antigravity-cli/settings.shared.json ← keys install sets in agy's settings.json
```

Every direct child of `home/` becomes a `~/`-level entry of the same name. The directory tree IS the manifest — there's no manifest file.

The installed user baseline enables four Claude Code mods globally on a personal host (the `work` overlay turns `code-mode` off) (see claude-mods below) and no other capability plugins. Ponytail is a section of `home/.agents/AGENTS.md`, the shared behavioral spec, not a Claude Code plugin. Capability -- tools, MCP servers, domain knowledge -- stays with the project that needs it. `find-skills`, when present under `~/.agents/skills/`, is an independently installed universal discovery skill; dotagents does not install or update it. Repository skills and MCPs come from each project's APM manifest.

OMP (oh-my-pi) is a first-class payload under `home/.omp/`: its config, rules,
and extensions install with the normal command just like Claude and Codex
payloads. OMP's databases, credentials, caches, plugin registries, and binaries
remain machine-local. Run `patches/omp/bootstrap.sh` after installing OMP to
install the pinned `kzarzycki/pi-automode` fork.

## Repository development agent layer

The repository root is an APM consumer for work on dotagents itself. Run:

```sh
mise run agent-sync
```

The task installs the locked `engineering` capability pack and compiles project configuration for the supported coding agents, currently Claude Code and Codex. Pass `-- --refresh` to resolve a newer compatible release or `-- --frozen` to verify committed state. For each future coding agent, add its target in `apm.yml`, then add its native-output validation and generated-output paths to both frozen checks in `mise.toml`. Root project files stay in this repository; `home/` remains the payload installed under `~/`.

MCPs and project skills belong in `apm.yml`, not user-global agent configuration. `agent-sync` compiles only the dependencies declared by the repository. Codex plugins are user-global in the current Codex release and cannot be disabled reliably by project configuration; keep only genuinely universal plugins installed globally. Package project capabilities for APM, or use an isolated `CODEX_HOME` when a plugin cannot be represented as project files.

## Install

First time on a machine:

```sh
# Clone wherever you want.
git clone <repo-url> /path/of/your/choice
/path/of/your/choice/bin/dotagents install
```

Install links `~/.local/bin/dotagents` to the checkout's `bin/dotagents` (`home/.local/bin/dotagents`), and `env.sh` puts `~/.local/bin` on `PATH`, so from then on `dotagents` runs from any directory.

After pulling updates:

```sh
dotagents install
```

The install command is idempotent. It (1) resolves the machine profile (see Profiles), (2) runs `git pull --ff-only` (skip with `--no-pull`), (3) ensures `~/.dotagents` resolves to the repo, (4) for each top-level entry under `home/`, creates symlinks at `~/<entry>/<item>` pointing back into the repo (also removing skill symlinks left by older dotagents versions); `~/.codex/rules/*.rules` are copies instead, since Codex skips a linked rules file, so a repo change to one reaches Codex at the next install, (5) appends a one-time source line for `~/.agents/env.sh` to existing `~/.bashrc`/`~/.zshrc` — the rc files stay machine-owned, only the snippet is managed; `env.sh` carries shell extensions the managed tools need (PATH and tool-specific environment), not general shell config, (6) generates `~/.claude/settings.json` by deep-merging `settings.shared.json` + the profile overlay, keeping the host's own settings (see Local overrides), (7) refreshes each global skill install the pinned pack also has and provides each tool a skill declares (see Skill requirements and doctor), (8) validates: settings must parse as JSON, no dangling symlinks in managed dotdirs. Existing real files at destinations are left alone and reported as conflicts, unless the host lists them in `~/.config/dotagents/keep-local`, or `$XDG_CONFIG_HOME/dotagents/keep-local` when that variable is set and non-empty (one path per line, relative to `$HOME`, outside the repo): install prints `KEEP (local): <path>` for a listed real file and counts no conflict, while an unlisted one still exits 1; the one exception is a Codex rules copy, which install recognizes by its dotagents header and rewrites. `--dry-run` prints actions without changing anything. Requires `jq`.

To install only selected top-level payloads, pass `--only` once per entry:

```sh
dotagents install --only omp --no-pull
dotagents install --only claude --only codex --no-pull
```

The value names a directory under `home/`, with or without its leading dot.
Subset installs mirror only the selected payload directories. They skip git
pull, repository hooks, and pre-commit setup. Profile/settings generation runs
when `.claude` is selected; shell startup setup runs when `.agents` is selected.
The `~/.dotagents` link is created when `.claude` is selected because Claude
hooks reference it. The default install with no `--only` remains the complete
machine setup.

### OMP plugin bootstrap

```sh
patches/omp/bootstrap.sh
```

This checks for the pinned `kzarzycki/pi-automode` commit and replaces a
different installed source before installing it. OMP owns the generated
package and lock files; they are not symlinked into dotagents.

### Skill requirements and doctor

A skill declares the tools its scripts need in its `SKILL.md` frontmatter, `metadata.requires: "gh>=2.99.0 vhs"` (agent-skills' conventions). The skills read are this checkout's pinned pack (`.agents/skills`, which `dotagents install` installs with `apm install --frozen` whenever `apm.lock.yaml` differs from the lock it last installed, and `mise run setup:dev` installs on a fresh checkout) and the global `~/.claude/skills`, `~/.claude-knowledge/skills`, `~/.agents/skills` and `~/.codex/skills`. A tool is looked up as an agent shell finds it: `~/.local/bin`, the caller's `PATH`, Homebrew's bin dirs (which a scheduler's minimal `PATH` lacks), then mise's shims. Install reports the version of each declared tool it finds. A tool that is missing or too old is upgraded by the installer that already owns it, so each tool keeps one installation owner. A Homebrew copy gets `brew upgrade`. A missing tool, or one mise provides, gets `mise use -g <tool>@latest`, linked into `~/.local/bin` because `env.sh` puts mise's shims after the system dirs. When mise can't provide the tool, such as on a platform its backend has no build for (ttyd's aqua package has none for macOS), it fails without writing its config, and Homebrew installs the tool instead, where the host has Homebrew. Any other copy, such as a system package, is reported as a warning to upgrade it with its own package manager (on Debian or Ubuntu with GitHub's apt repo: `sudo apt-get install --only-upgrade gh`).

`dotagents doctor` makes no changes. It prints one line per finding and exits 1, or prints nothing and exits 0:

- `missing:` or `too old:` for a declared tool, naming the skill that needs it;
- `stale skill copy:` for a skill script, in a skill path an agent loads (any `.claude/skills`, `.claude-knowledge/skills`, `.agents/skills` or `.codex/skills` under `~`), that either drifts from its project's own `apm.lock.yaml` (a `deployed_file_hashes` sha256 mismatch, or a script absent from `deployed_files` when the lock enumerates scripts for that skill dir) or that the pinned pack's skill of that name doesn't have and neither the project's own lock nor a newer/older project pack explains: a project with no `apm.lock.yaml`, the same version as this checkout's without the script in its lock, or a skill its lock doesn't deploy (an old clone's install, a second copy of a skill). Source trees, `apm_modules`, `_vendored` directories, `.trash` directories, `*.bak` backup folders under `.claude/plugins`, caches (any `.cache`, and `.tmp`, where Codex clones its marketplaces in each Codex home), `tmp` directories (where a loop keeps evidence, such as a copy of another repo), `workspaces` and `runs` directories (a spike harness's disposable per-run copies of a repo, which nobody can bring up to date), and `_work` directories (a GitHub Actions self-hosted runner's job checkouts, where no agent session runs and the next job undoes a fix) are no skill path and are not scanned. Gitignored paths are scanned, since a project's installed skill directories are gitignored. A global install (`~/.claude/skills`, `~/.claude-knowledge/skills`, `~/.agents/skills`, `~/.codex/skills`) of a skill the pinned pack has clears with the next install, which replaces it with the pinned copy and prints `REFRESHED:`, moving the old copy to `~/.dotagents-bak/` (its path flattened, as in `.agents_skills_<name>`, so no skill path matches it; the next refresh of that skill replaces it); a link there is left alone, since it follows its target, and a skill the pack doesn't have is never touched. The exception is a skill that another skill's scripts forward to (`orchestrating-agents` runs `omnigent-agents`): install puts the pack's copy beside each forwarder, and moves a link in its place to `~/.dotagents-bak/` when it dangles or leads outside `~/.agents/skills`, so that skill never depends on another repo's files. A link from `~/.claude/skills` into `~/.agents/skills` stays, and when it names that skill there, install repairs the copy in `~/.agents/skills` the same way. A project whose `apm.lock.yaml` deploys that skill at a newer version than this checkout's is ahead, not stale, and is skipped. A directory the account can't read is skipped;
- `pack behind: <project root> (<origin repo>) pack <its version> behind <pinned version>: bump the project's pack` when such copies sit in a project whose `apm.lock.yaml` deploys the skill at an older version than this checkout's. All of that project's flagged skill directories fold into this one line, and it clears with the project's normal pack update. It is not printed when the checkout only lags its remote default branch (`origin/HEAD`, else `origin/main`, as last fetched; doctor makes no network call) and the lock there is current: a detached HEAD, such as a folder kept for launching cloud sessions, is left alone, and a branch gets `stale checkout:` instead. The origin repo is `owner/name` from the project's git origin (`no git origin` without one), so identical lines from several hosts merge into one finding for that project;
- `stale checkout: <project root> (<origin repo>) pack <its version>, <remote branch> already has <version>: pull it` for that lagging branch;
- `no pinned pack:` when the checkout has no `.agents/skills`.

The scheduled hygiene job (Agent hygiene) runs it and passes any finding on.

### Agent hygiene

The gh quota shim (agent-skills' `gh-quota` skill: a logging `gh` wrapper that names who spends the GitHub quota) is installed by `dotagents install` into `~/.local/bin/gh`, from the pinned pack's `gh-quota` skill or, until a release carries it, from `$AGENT_SKILLS_DIR` (default `~/dev/agents/agent-skills`). A host with neither skips it; the installer refuses to replace a real `gh`, and a failure only warns.

Host hygiene (merged worktrees, tool caches, idle environments, dead Omnigent terminals) is the `agent-hygiene` skill of the engineering pack this checkout pins; its `SKILL.md` describes what it clears, keeps and asks about, and how a scheduled round runs it. `dotagents install` installs the pinned pack and links `~/.local/bin/agent-hygiene` to `home/.local/bin/agent-hygiene`, which runs the skill's script, and runs `dotagents install --no-pull` first when a failed or skipped pack install left none, so a host whose pack install failed repairs itself on the next run. The script's self-update fast-forwards this checkout and runs install, so a release that moves the pin reaches every host. `~/.local/bin/disk-hygiene`, the old name, points to the same script until the scheduled tasks no longer use it.

### `~/.dotagents` symlink

Committed files (e.g. `home/.claude/settings.shared.json` hook commands) reference the repo via `$HOME/.dotagents/...`. The install command creates `~/.dotagents` -> the actual clone path on each machine, so the repo can live anywhere while the access path stays canonical. Reliable regardless of shell env state. Cloning the repo directly at `~/.dotagents` (typical on a VPS) also works — install detects it and skips the symlink.

### Profiles (`~/.dotagents-profile`)

Some configuration is machine-class-specific, such as environment variables, local marketplace locations, UI preferences, and remote constraints. To handle this without per-machine repo forks, dotagents uses profiles:

- `home/.claude/settings.shared.json` — config common to every machine.
- `home/.claude/settings.<profile>.json` — per-profile overlay (e.g. `mac`, `vps`, `remote`, `work`). A machine may stack overlays, comma-separated and merged in order: `mac,work` is a Mac that is also a company machine.
- `~/.dotagents-profile` — single line naming the profile for this machine. Per-machine, not committed.

`bin/dotagents install` resolves the profile in this order: `--profile <name>` flag, existing `~/.dotagents-profile`, interactive prompt (TTY only). The resolved value is written to `~/.dotagents-profile` so subsequent runs need no flag. Install deep-merges shared + profile (profile wins per key; nested objects merge, arrays replace — so profiles must not define `hooks`; install warns if one does) and writes the result to `~/.claude/settings.json` — Claude Code's only user-scope settings file (user-level `settings.local.json` is not read by CC). Regenerated on every install, keeping what the host added (see Local overrides), diff printed when it changes. To change managed config: edit the repo files and re-run `dotagents install`, never the generated file. Add new profiles by creating new `home/.claude/settings.<name>.json` files; no install-script change needed.

Between installs Claude Code persists runtime preferences (`/model`, `/effort`, don't-ask-again flags) into the same generated file. They stay machine-local and never dirty the repo. The next `dotagents install` keeps them unless the repo sets the same key, and the printed diff shows only what the repo changed (see Local overrides).

OpenTelemetry export is on for Claude Code and Codex: metrics and logs go over OTLP/HTTP to the homelab APM Collector at `http://cc-experiments.taile39822.ts.net:4318` (tailnet only), tagged `service.namespace=agents`. Prompts, assistant responses and tool details (commands, file paths, tool input, skill names) are logged: `OTEL_LOG_USER_PROMPTS` and `OTEL_LOG_TOOL_DETAILS` for Claude Code, and Codex's `log_user_prompt` and `log_agent_responses`, which install derives from the first. Each is one event per prompt, response or tool call, so storage grows with what is typed and done. Raw API bodies stay off, because every request resends the whole context and they would grow quadratically over a session. Claude Code's tool content stays off: it needs traces and would store every file read in full. Codex sends its tool output capped at its default 2 KB per call, which shows what a shell command read. Traces and the account UUID stay off. The Collector deletes identity and masks secrets in known shapes before storing (trinity `ops/apm`). The `remote` profile turns telemetry off, since the web has no tailnet. The `work` overlay turns it off too, for a company machine whose client work must not reach the homelab. Its `dotagents.telemetryRepos` lists the repos that still export there (`host/owner/repo`); install drops that key from Claude's settings and writes it, with the shared endpoint, to `~/.omnigent/telemetry-allowlist.json` (not `telemetry.json`, which is Omnigent's installation id; marked `managedBy: dotagents`; a hand-written file is left alone, and a profile without the list removes ours). Omnigent reads that file at each session launch and turns Claude Code and Codex telemetry on for a checkout whose `origin` is listed, so every clone and worktree counts and nothing is committed to the repos. Personal hosts have no list, so every project exports as before. The Hindsight bootstrap refuses a profile containing `work`, so a fresh company machine never sends memory to the homelab. That only blocks a fresh setup: the shared Hindsight hooks run whenever `~/.hindsight/coding-agents/` exists (except in a session whose `AGENT_ROLE`, else `OMNIGENT_ROLE` or `OMNI_ROLE`, is `worker`, `verifier` or `cron`), so a machine bootstrapped earlier as `mac` must have `~/.hindsight` removed when it switches to `mac,work`. Settings `env` values are literal, so install appends `host.name=<host>` to `OTEL_RESOURCE_ATTRIBUTES`, where `<host>` is the machine's Omnigent host name (`host.name` in `~/.omnigent/config.yaml`), so the APM joins Omnigent's usage to the harnesses' telemetry, or `$(hostname)` without one. Codex reads OTel only from `~/.codex/config.toml`, so when `~/.codex/` exists and Codex is selected (`--only codex`, or no `--only`) install keeps its own `[otel]` table at the end of that file, built from the merged `OTEL_EXPORTER_OTLP_ENDPOINT`, with `environment` set to the same host (Codex reports `gethostname()` as `host.name` on logs and none on metrics, so the Collector sets `host.name` from `env`), and removes it when telemetry is off. The table it owns is the `[otel]` header, the marker comment right after it and the contiguous keys install writes; tables Codex inserts after those keys (`codex mcp add`) stay the user's. Before each change the previous file is copied to `config.toml.dotagents-bak`. Any other otel table or key, or a key added right after the owned keys, leaves the file alone with a warning.

Codex's workspace-write sandbox refuses writes outside the workspace, so a gate that takes the `~/.apm` lock, the loop's `~/.cache/engineering-loop` locks or the uv or mise caches would ask to leave it, and each ask costs an auto-review model call. So when Codex is selected, install keeps `writable_roots` in `[sandbox_workspace_write]` of `~/.codex/config.toml`: the marker comment and the key after it. It lists whichever of `~/.apm`, `~/.cache/uv`, `~/.cache/engineering-loop` (install creates it), `~/.local/share/mise`, `~/.local/state/mise` and `~/Library/Caches/mise` exist on the host, as absolute paths. The table's other keys stay the user's. A one-line `writable_roots` without the marker is the user's too: install appends the roots it lacks and keeps its entries and order. Any other form (a multi-line array) is left alone with a warning that names the missing roots. `home/.codex/rules/sandbox-reads.rules` allows `ps`, which the sandbox refuses even for a session's own processes.

```sh
# first install on a new machine
dotagents install --profile mac
# subsequent runs pick up profile from ~/.dotagents-profile
dotagents install
```

### Per-directory config homes (`CLAUDE_CONFIG_DIR`)

Orthogonal to machine Profiles above (those overlay one `~/.claude`; this picks *which* config home). `home/.agents/env.sh` exports `CLAUDE_CONFIG_DIR` from the cwd, so every tool that honors it — claude, omnigent, oh-my-pi — shares one config home (plugins, MCP, history, settings) per project group. Under `~/knowledge/*` it points at `~/.claude-knowledge`; everywhere else it's unset, so tools fall back to their own default `~/.claude` — the dev profile. A forgotten group dir, a GUI/Dock launch, and a daemon started without the var therefore all land on dev.

The dev profile *is* `~/.claude` — the tool's own hardcoded fallback — so it needs no var and no setup; that's why a forgotten var lands there. `~/.claude-dev` exists as a symlink onto it, so the name `.claude-dev` is available for explicit references (e.g. a daemon plist) and resolves to the same dev config.

Add a group: one `case` line in `env.sh` plus `mkdir ~/.claude-<group>` (a config home is created lazily; `{}` in `settings.json` is enough to start). The fallback (dev) needs nothing.

Auto-started daemons have no cwd or shell, so pin the var in the launcher instead. launchd:

```xml
<key>EnvironmentVariables</key>
<dict><key>CLAUDE_CONFIG_DIR</key><string>/Users/you/.claude-knowledge</string></dict>
```

Omit it (or point at `~/.claude-dev`) to get dev. Shell coverage is bash/zsh (env.sh is POSIX, same as the rest of the repo).

### Shared agent memory

Hindsight runs once on the VPS. After client bootstrap, Claude Code, Codex, OMP and Omnigent's native Claude/Codex sessions on the Mac and VPS point at the same per-repository bank. The database and OpenAI Codex OAuth extraction stay on the VPS; the Mac installs client hooks only. A Tailscale outage leaves Mac agents usable without memory, not with a divergent local database.

On each workspace machine, install dotagents and run:

```sh
~/.dotagents/patches/hindsight/bootstrap.sh
```

The bootstrap reads `~/.dotagents-profile` (`mac` or `vps`), pins `@vectorize-io/hindsight-coding-agents@0.6.1`, installs its Codex hooks in self-hosted mode, and updates private `~/.hindsight/coding-agent.json` and `~/.omp/agent/.env` without dropping unrelated settings. The hooks inject the tool guide once per session, and nothing when the server's synthesis fails: the bootstrap cuts their raw-observation fallback out of the pinned bundle, since that dump was off topic and every later turn re-read it. The Mac points at the tailnet HTTPS endpoint; the VPS uses its own loopback API even when Tailscale is down. Claude hooks already live in `home/.claude/settings.shared.json`, so running the official Claude installer would duplicate them. Trust the changed Codex hooks once when Codex asks. The bootstrap does nothing in remote Claude Code containers. It never starts a server on the Mac.

OMP's tracked `home/.omp/agent/config.yml` defaults to `http://127.0.0.1:9077`, `coding-agent` with `per-project` scoping, and five-second automatic recall/request deadlines. The bootstrap sets a machine-local `HINDSIGHT_API_URL` override in OMP's private `.env`; on the Mac it selects `https://cc-experiments.taile39822.ts.net:9077`. The coding-agents hooks use `coding-agent-{gitProject}`; both integrations resolve Trinity to `coding-agent-trinity`. OMP's three seeded mental models are disabled until their stale content and failed refreshes are repaired. Claude/Codex automatic hook calls still have host deadlines of 30 seconds at startup/prompt and 60 seconds at stop; an unreachable server can delay a prompt, but must not stop the agent. A failed OMP retain is not a durable offline queue: re-submit important unsaved memories after service returns.

Every LLM call Hindsight makes bills the ChatGPT plan the coding agents use, so the server runs on the same model they do, `gpt-6.1-sol`, and each bank refreshes a mental model at most hourly: `mental_model_min_refresh_interval_seconds` is 3600, set per bank with `PATCH /v1/default/banks/<bank>/config`. At the default of 0 a busy bank refreshed on every retain and drained the plan.

On the VPS only, the private `~/.hindsight/profiles/coding-agent.env` configures the pinned local API:

```sh
HINDSIGHT_API_LLM_PROVIDER=openai-codex
HINDSIGHT_API_LLM_MODEL=gpt-6.1-sol
HINDSIGHT_API_RERANKER_PROVIDER=rrf
HINDSIGHT_API_WORKER_MAX_SLOTS=2
HINDSIGHT_API_WORKER_CONSOLIDATION_RESERVED_SLOTS=1
HINDSIGHT_API_RETAIN_MEMORY_BUDGET_MB=64
HINDSIGHT_API_DB_POOL_MIN_SIZE=2
HINDSIGHT_API_DB_POOL_MAX_SIZE=20
OMP_NUM_THREADS=2
OPENBLAS_NUM_THREADS=2
MKL_NUM_THREADS=2
NUMEXPR_NUM_THREADS=2
HINDSIGHT_API_DATABASE_URL=pg0://hindsight-embed-coding-agent
```

Run `uvx hindsight-api@0.10.1 --host 127.0.0.1 --port 9077` in the foreground under a Linux user systemd service with `EnvironmentFile=%h/.hindsight/profiles/coding-agent.env`. The VPS unit limits the API and its PostgreSQL child together: `MemoryMax=2G`, `MemorySwapMax=0`, `CPUQuota=150%`, `Restart=on-failure`, `RestartSec=10`, `StartLimitIntervalSec=300`, `StartLimitBurst=3`. The RRF reranker avoids loading a second local model; preserve the existing embedding model so stored vectors stay comparable.

The VPS exposes that loopback API through Tailscale **Serve** (not public Funnel): `sudo tailscale serve --bg --https=9077 http://127.0.0.1:9077`. Serve encrypts traffic inside the tailnet. The owner chose tailnet access alone, without a Hindsight API key, to keep existing agent sessions working. The tailnet policy could not be inspected from the VPS, so **every device currently allowed to reach port 9077 can read, change, or delete the memory bank**; restrict the grant to the Mac when policy access is available. If application authentication is added later, stage its key in every running client *before* requiring it on the server; changing the server first rejects in-flight retains. Keep keys, OAuth state, database, and generated hooks machine-local, never in dotagents.

### claude-mods

`settings.shared.json` declares the `claude-mods` marketplace from GitHub (`kzarzycki/claude-mods`), so all eight mods are available on every machine, and enables four on a personal host. It sets `autoUpdate: true` on that marketplace, because Claude Code refreshes a third-party marketplace only when told to, so without it a host keeps the mods it first installed; third-party marketplaces stay manual, since auto-update would pull code nobody reviewed, and `kzarzycki-agent-skills` does too, since `apm.lock.yaml` pins the skill pack:
- `code-mode` gives the model a `repl` tool (the `work` overlay turns it off).
- `self-compact` compacts at task boundaries.
- `compact-methods` adds fast, zero-LLM-call `shake` compaction and `8k`-capped `handoff` (`autoMethod: "shake"`, `protectTokens: 20000`, `minSavings: 35000`).
- `decision-model` judges, for `self-compact`, whether a turn finished a task. Without it, `self-compact` nudges with each prompt above its threshold instead.

`code-mode` is on by default on personal hosts, with its `mode` option set to `exclusive`; the `work` overlay keeps it off. The managed settings add no permission denies: hiding the built-in tools stays host-local (`claude-code-mode`, below). It changes how the model works in every session that loads it. It gives the model a `repl` tool, a JavaScript kernel whose state survives between scripts, and those scripts call Claude's own tools. The kernel runs on `bun` (its `bun` option), which install doesn't provide. Install sets `eval-kernel`, its old name, to off, so a machine that had it turned on stops loading a plugin the marketplace no longer has.

`decision-model` sends the text it judges to openrouter.ai or api.typesafe.ai when `OPENROUTER_API_KEY` or `TYPESAFE_API_KEY` is in Claude's environment, or its `apiKey` option is set; otherwise a Claude model answers under the session's own account. The `work` overlay pins its `backend` option to `claude`, so a work machine never calls those endpoints. `code-mode`, `self-compact` and `compact-methods` call nothing off the machine themselves; a `repl` script is model-written code with Bun's `fetch` and `process`, the same reach as the Bash tool.

`claude-code-mode` starts an Omnigent Claude session in which the model's only tool for shell, file and web work is code-mode's `repl`. It runs `omnigent claude` and denies Bash, Read, Edit, Write, Glob, Grep, NotebookEdit, WebFetch and WebSearch with `--disallowedTools`. That flag binds only the model, so the mod's scripts still call those tools. Omnigent's own shell and file tools (`sys_os_shell`, `sys_os_read`, `sys_os_write`, `sys_os_edit`) are denied too, since with only the built-ins hidden the model falls back to them. It also turns `code-mode` on for that session only and puts the Code Mode guide in the system prompt. `claude-code-mode --install-agent` registers the same setup as the Omnigent agent `code-mode`, so a lead can start a worker or verifier on it. The agent carries its own copy of the installed `code-mode` plugin, made when you run `--install-agent` (never committed), with a stub `skills/` folder in its bundle so Omnigent starts the session with `--plugin-dir`. Enabling the plugin through the agent's `--settings` is not enough: Claude Code lists it as enabled but never runs its mod's `session.start`, so the session gets no `repl` ([#229](https://github.com/kzarzycki/dotagents/issues/229)). The agent's settings leave the marketplace copy off, so there is one `repl`, and the install stops if the installed plugin is missing or incomplete. The agent lists the hidden tools as patterns (`Bash(*)`), because a plain name in an agent's `disallowed_tools` also becomes a server deny policy, and Omnigent's PreToolUse hook would apply it to the mod's calls too. The launcher and `--install-agent` find `bun` with the plugin's own `hooks/find-bun.sh` (`$BUN_INSTALL/bin`, then `PATH`, then `~/.bun/bin`, then `/opt/homebrew/bin`) and stop with one line naming bun's install command when that finds none; a plugin without the script is checked on `PATH` alone. It reads the plugin's folder with `jq` (or `bun`, when `jq` is missing), so `bun` need not be on the launcher's `PATH`. Its prompt is a copy of the installed plugin's guide, so rerun `--install-agent` after code-mode updates. Set `CODE_MODE_DIR` to a `plugins/code-mode` checkout to load it from there.

To develop a mod, point this machine's own `claude-mods` entry in `~/.claude/settings.json` at the checkout (`"source": {"source": "directory", "path": "<checkout>"}`). Install keeps it and prints a note (Local overrides).

### pixelrag bootstrap (per machine)

`settings.shared.json` declares the optional `pixelrag-plugins` marketplace but leaves `pixelbrowse@pixelrag-plugins` disabled globally. A project that enables it also needs the `pixelshot` binary installed once per machine:

```sh
~/.dotagents/patches/pixelrag/bootstrap.sh
```

It runs `uv tool install pixelrag` in an isolated environment. Idempotent; requires `uv`.

`pixelshot`'s default `cdp` backend launches its own headless browser from `$CHROME_PATH`; its bundled auto-download is linux-x64 only, so on macOS `home/.agents/env.sh` points `CHROME_PATH` at an installed Brave/Chrome (open a new shell after install), and on linux-x64 it self-provisions on first run.

### user-global skills bootstrap (per machine)

dotagents does not vendor skills (the install skip-list and a test forbid `home/.claude/skills`); capability stays with its source repo. The few *user-global* skills that should follow you everywhere are installed from their source repos via the `skills` CLI, so `skills update` keeps working. Run once per machine:

```sh
~/.dotagents/patches/skills/bootstrap.sh
```

Installs `herdr` (control the Herdr multiplexer; upstream `herdrdev/herdr`) and `orchestrating-agents` (Herdr vs SendMessage vs tmux decision guide; first-party, `kzarzycki/agent-skills` experimental pack). Idempotent; requires `npx`. Herdr's *config* travels separately: `home/.agents/herdr.toml` is tracked and `env.sh` points `HERDR_CONFIG_PATH` at it, so the prefix/UI settings are identical everywhere while `~/.config/herdr/` runtime stays machine-local. Project skills still come from each project's APM manifest, not here.

### Omnigent (per workspace machine)

Omnigent is a local agent runtime. Its configuration is versioned here as a template, but it runs only on workspace machines (mac/vps) — **not in remote Claude Code sessions** (web / ephemeral containers), which must keep no footprint. There is no plugin, marketplace entry, or SessionStart hook; install it once per workspace machine:

```sh
~/.dotagents/patches/omnigent/bootstrap.sh [--server https://<server>:6767]
```

It (a) installs the `omnigent` CLI from the `mine` branch of the `kzarzycki/omnigent` fork (override with `OMNIGENT_SOURCE`) if it isn't already on PATH (no silent upgrade; move to the branch head with `uv tool install --reinstall "omnigent @ git+https://github.com/kzarzycki/omnigent@mine"`), (b) ensures `~/.omnigent/` (0700) and seeds `~/.omnigent/config.yaml` from `patches/omnigent/config.template.yaml` only if it's missing. omnigent owns the live file — it rewrites the per-machine `host:` block (host_id + hostname) and providers at runtime — so the bootstrap never overwrites an existing config and the file is never symlinked back into the repo. The script no-ops when `CLAUDE_CODE_REMOTE=true`. Idempotent; safe to re-run.

Requirements: `uv` (https://docs.astral.sh/uv/). For the claude/codex/pi harnesses: Python 3.12+, Node.js 22 LTS+ with `npm`, `tmux`, and `bwrap` on Linux (`apt install bubblewrap`) — the script warns about any that are missing rather than failing. After bootstrap, run `omnigent setup` to log in the `claude`/`codex` CLIs and populate credentials. Secrets stay machine-local (OS keychain / `omnigent setup`) and are never committed — the template carries no keys and no host_id.

`--server` also installs the host service (`omnigent host enable`). That command bakes the calling process's `PATH` into the launchd plist or systemd unit, so a run from ssh or a script leaves a host that is online but finds no harness. The script therefore adopts the login shell's `PATH` first (on macOS it adds Homebrew to `~/.zprofile` when missing, since a second macOS user shares `/opt/homebrew` without `brew shellenv`). On every run it checks that the installed service's `PATH` resolves `claude` and `tmux` (plus `bwrap` on Linux) and exits 1 naming what is missing.

It installs no updater. `omnigent-update`, which brings a machine to the head of the fork's `mine`, comes from the owner's chezmoi-managed dotfiles, so every machine runs that one copy. GitHub's signature on the fork's merges is the only trust anchor, so the bootstrap installs no `allowed_signers` either. The fork itself is rebased onto upstream by the `audit-sync` scheduled task on the VPS (see the fork's `.claude/skills/audit-sync`).

The server's deploy belongs to root, so no agent needs the `docker` group, which is root-equivalent. Install it once with `sudo ~/.dotagents/patches/omnigent/server/install.sh`. It moves the compose file and `.env` (they hold the database password and cookie secret) to `/etc/omnigent/` with mode 0600, and installs `/usr/local/sbin/omnigent-deploy` with its oneshot unit. `omnigent-deploy` checks out `mine`'s head in a root-owned checkout, `/srv/omnigent/source`, then builds and restarts the server. It still verifies that head against `/etc/omnigent/allowed_signers`, which `install.sh` no longer writes: dropping that check is root's change, and until it lands a server without the file from an earlier install refuses to deploy. A sudoers line lets the agent user run exactly `sudo systemctl start omnigent-deploy.service`, and nothing else. Agents still write the code on `mine`. They can't touch the compose file, so a change to the code can't mount the host or run privileged.

Manual steps the script cannot do:

- Start `claude` once in a terminal and clear every first-run prompt. Native sessions run the CLI inside tmux and stall on any dialog they cannot answer.
- macOS: the service runs in the user's desktop session (`gui/<uid>`), so that user must stay logged in (switch users, don't log out; log in again after a reboot). CLI logins live in that session's keychain, which is why `claude auth status` over ssh reports logged out while the service works.

### dev marketplace (live local plugins)

`home/.claude/settings.shared.json` declares a `dev` directory marketplace at `~/dev` and wires a SessionStart hook that runs `patches/dev-marketplace/apply.sh`, which:

1. Symlinks `~/dev/.claude-plugin/marketplace.json` to the repo-tracked copy at `patches/dev-marketplace/marketplace.json` — the marketplace definition is versioned here, not a loose machine-local file.
2. For every installed `<name>@dev` plugin with a local `./agents/repo/plugin` source, symlinks its plugin-cache install dir to the working tree under `~/dev` — editing the plugin source plus `/reload-plugins` is enough, no re-copy or push.

To add a plugin: add its `./agents/repo/plugin` entry to `patches/dev-marketplace/marketplace.json`, then enable `<name>@dev` in the consuming project's Claude settings. The hook is a silent no-op on machines without `~/dev` or without the plugin's source repo.

### Remote sessions (Claude Code on the web)

Cloud sessions run in an ephemeral container, so dotagents re-applies the user baseline per container build. Project capabilities remain the repository's responsibility.

**How it fits together.** The harness runs the environment's setup script before Claude Code launches. `bin/remote-setup.sh` runs `dotagents install --profile remote`, writing user-scope settings and hooks. The repository setup installs and compiles its own APM dependencies. The harness keeps git-identity and stop-gate hooks in a separate layer; Claude Code merges hooks across layers.

**The `remote` profile (`settings.remote.json`)** disables local development plugins and sets `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1`. Shared bootstrap hooks stay wired but self-guard to a silent no-op when their infrastructure is absent.

**Delivery — private repos need the harness credential.** A fresh container can clone *public* GitHub repos directly (the default **Trusted** network policy allowlists `github.com`), so public marketplace plugins install with no extra config. A *private* repo can only be cloned with the scoped credential the harness wires for repos **added to the environment** — a plain `git clone` or `raw.githubusercontent` fetch of a private repo fails in the sandbox. So:

- Add **`kzarzycki/dotagents`** to the environment's repositories — the harness checks it out into the workspace, and `remote-setup.sh` finds and installs from that checkout.
- Add any private capability repository referenced by the project's `apm.yml`.

Then paste this into the environment's **Setup script** field (Claude Code on the web → environment settings):

```sh
bash "$(ls -d "$HOME"/*/dotagents/bin/remote-setup.sh /home/*/dotagents/bin/remote-setup.sh 2>/dev/null | head -1)"
```

`remote-setup.sh` is idempotent: it ensures `jq`, finds the dotagents checkout, then runs `dotagents install --profile remote`. The setup script's filesystem is snapshotted and reused, so later sessions start instantly — but it only re-runs when you edit the environment or the snapshot expires (~7 days), never on resume.

**Per-session freshness.** Because the setup step is cached, a SessionStart hook (`patches/remote/refresh.sh`, gated on `$CLAUDE_CODE_REMOTE`) runs `git pull --ff-only` on `~/.dotagents` each session. User instruction and command changes resolve through symlinks; settings changes need a rebuild because Claude Code reads them at launch.

**Configure once.** Environments are reusable across sessions; set this one as the `--remote` default with `/remote-env` in your terminal.

## Local overrides

Machine-class config belongs in the committed profile overlay (`home/.claude/settings.<profile>.json`); `~/.claude/settings.json` is generated from the repo, not a free local file. Truly per-machine state, never committed:

- `~/.dotagents-profile` — single line naming this machine's profile
- Runtime prefs Claude writes into `~/.claude/settings.json` (`/model`, permission prompts, `/plugin`, `/config`) — kept by install under one rule: the repo owns each top-level key it sets, and every other key the host has is kept. Inside five repo keys, which Claude or the host also writes, the repo owns only its own entries:
  - `permissions`: the `allow`, `deny`, `ask` and `additionalDirectories` lists are unions of the repo's and the host's. Dropping a rule from the repo therefore doesn't revoke it on hosts that already have it; revoke it with a `deny` rule, which wins over `allow`.
  - `autoMode`: the `allow`, `soft_deny` and `environment` lists are unions the same way, so a host's own auto-mode rules (a work-only one, say) stay beside the repo's.
  - `enabledPlugins`: a host entry stays while it is `true`; disabled entries the repo doesn't set are dropped.
  - `extraKnownMarketplaces`: host marketplaces stay. On a name the repo also sets, the repo's entry wins, except a host entry with a `directory` source: that one wins, and install prints `NOTE: marketplace <name> keeps this host's directory source`, so a machine can develop a mod from its checkout. Delete the host entry and run install to go back to the repo's source.
  - `pluginConfigs`: plugin options merge per option; the repo's value wins on an option it sets.
- Antigravity's `~/.gemini/antigravity-cli/settings.json`: agy writes runtime state into it (`trustedWorkspaces`), so it is never linked. Install sets the keys of `home/.gemini/antigravity-cli/settings.shared.json` in it and keeps the rest, once agy has written the file. That sets the default model, whose name carries the effort (`Gemini Helium (Medium)`); `agy models` lists the names. Omnigent seeds each Antigravity session's private copy from this file when it creates the session, so sessions made before an install keep the old model.

  A repo-owned key is reset to the repo's value (a host `outputStyle` or `env` change included), and a top-level key the repo stops setting stays on hosts that have it, so set its default in the repo to change it everywhere. An unparsable `settings.json` is left unchanged with a warning. `~/.codex/config.toml` is the host's except the `[otel]` block install owns at its end.
- `~/.agents/loop.local.yml` — this machine's layer over the setup's `~/.agents/loop.yml` (the engineering loop's config, linked from `home/.agents/loop.yml`): a model this machine can't run, and its `host:` block, which says what the machine offers to the loop when it runs without Omnigent. The pack's `loop_config.py show --role <role>` prints which file each value came from. A generic example:

  ```yaml
  host:
    name: build-box               # in place of the hostname
    capabilities: [os:linux]      # what this machine offers: <namespace>:<name>
    placement: auto               # manual: only a run that names this host
    max_load: 8                   # the 1-minute load average ceiling
  ```

  A machine that had its own real `~/.agents/loop.yml` before install linked one gets a conflict for it, and the file stays as it is: move its values into `~/.agents/loop.local.yml`, delete it, and re-run `dotagents install`.
- Files matching `*.local.*`, `.env*` under managed dotdirs — left alone by install

### Secret scanning

The repo ships a `.gitleaks.toml` (default ruleset, `useDefault = true`) so `gitleaks dir .` and `gitleaks git .` confirm no token, key, or credential ever lands in the tree or history — both scan clean today. Secrets belong in the machine-local `.env*` / `*.local.*` files install skips, never in committed config. The one ID-shaped value present, `BRANDFETCH_CLIENT_ID` in `settings.mac.json`, is a public client identifier (sent in client-side logo-API URLs), not a secret.

The scan runs automatically: `.pre-commit-config.yaml` runs fast checks (gitleaks, invalid JSON, which would break `install`'s `jq` merge, dangling in-repo symlinks, YAML/TOML, merge-conflict markers, large files, ruff, shellcheck) on each commit and again on push over the commits being pushed, so a commit made with `--no-verify` still can't leave the machine unchecked. The test suite is not in the hooks: it runs once per head: CI runs `mise run check-fast` (the tests the change touches), and `mise run check` runs the full suite, nightly in CI. `bin/dotagents install` wires the hooks (`pre-commit install`) and moves a clone that still has the old `core.hooksPath=.githooks` over.

### Marketplace overrides

`home/.claude/settings.shared.json` declares shared marketplaces. Prefer `github` sources for portable repos. For shared local marketplaces that are expected to exist on every machine, use `~` paths rather than absolute user paths; Claude resolves `~/...` at runtime.

```json
{
  "extraKnownMarketplaces": {
    "dev": {
      "source": { "source": "directory", "path": "~/dev" }
    }
  }
}
```

Machine-specific marketplaces (e.g. absolute local paths) belong in the profile overlay (`home/.claude/settings.<profile>.json`).

## Adding an agent

1. Create `home/<dotdir>/` (e.g. `home/.codex/`).
2. Populate it with the agent's expected files.
3. For agents that have a per-user behavioral instruction file, make it an in-repo symlink to `../.agents/AGENTS.md`.
4. `dotagents install`.

No script change required.

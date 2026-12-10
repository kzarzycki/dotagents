# Coding standards

## The install script

The install script lives at `bin/dotagents`. It must remain:

- Idempotent — safe to run repeatedly.
- Pure bash, no external deps beyond standard Linux/macOS tools (`git`, `ln`, `mkdir`; `jq` required for settings generation and validation).
- Conservative — never overwrite a real file at a destination; only replace existing symlinks (and the Codex rules copies, which carry the dotagents header). Report conflicts and continue. The one exception is a global skill install the pinned pack also has, which install refreshes so agents never load a skill older than the pin; the old copy is moved to `~/.dotagents-bak/` and kept until that skill's next refresh.

Before committing changes to the install script, sandbox-test it with a fake `$HOME`:

```sh
HOME=/tmp/dotagents-test bin/dotagents install --no-pull
```

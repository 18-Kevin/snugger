# Security policy

Snugger can read personal files, control some laptop functions and call cloud
language models. Please report security problems privately rather than opening a
public issue.

- Use GitHub's private vulnerability reporting:
  <https://github.com/18-Kevin/snugger/security/advisories/new>
- Include the Snugger version, Windows version, reproduction steps and impact.
- Redact API keys, mail passwords, file contents and personal data.
- Best-effort acknowledgement is within 7 days. There is no guaranteed fix date.

The full threat model, local data-flow map and hardening checklist are in
[docs/SECURITY.md](docs/SECURITY.md) and [docs/PRIVACY.md](docs/PRIVACY.md).

No software can be guaranteed completely safe on every machine. Snugger reduces
risk with confirmation prompts, path limits, a read-only mail default, encrypted
local secrets and a cloud-provider kill switch; it is not a substitute for
Windows updates, backups or careful review of what you approve.

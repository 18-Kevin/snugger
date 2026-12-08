# Security

Snugger is a local-first Windows assistant that can read personal files, control
some laptop functions and call cloud language models. This document explains the
security model, the limits, and how to report a problem.

## Supported versions

| Version | Supported |
| --- | --- |
| 1.1.x | Current release line |
| 1.0.x | Best-effort security fixes |
| Older or modified builds | Not supported |

There is no bug bounty. Reports are handled in good faith by a small,
single-maintainer project.

## Reporting a vulnerability

Please do **not** open a public issue for a security problem.

1. Use GitHub's private vulnerability reporting on
   <https://github.com/18-Kevin/snugger> (Security → Report a vulnerability).
2. Include the Snugger version, Windows version, the steps to reproduce, and the
   impact you believe it has.
3. Redact API keys, mail passwords, file contents and personal data from logs.
4. Give the maintainer a reasonable chance to fix the issue before publishing.

Best-effort acknowledgement is within 7 days. There is no guaranteed fix
deadline.

## Security model

### Secrets

- API keys and the mail password are encrypted with **Windows DPAPI** through
  `win32crypt.CryptProtectData` and stored in `config\secrets.dat`.
- DPAPI ties the ciphertext to the Windows user account (and normally the
  machine). Copying `secrets.dat` to another account does not reveal the keys.
- Plaintext exists in memory while a request is made. A process running as the
  same Windows user, or an administrator, can read that memory.
- Environment variables such as `GEMINI_API_KEY` are also accepted as a
  convenience. Environment variables are less protected than DPAPI; use them
  only on a machine you trust.
- Keys are never written to `settings.json`, the SQLite database or the log.
  The settings page shows only a masked hint.

### Actions

- Every tool call passes through `SafetyGate`.
- Reads are limited to Documents, Desktop, Downloads, Pictures, Videos, Music
  and Snugger's data folder, using Windows known-folder paths.
- Writes are limited to `Documents\Snugger` and Snugger's data folder.
- Credential folders, `.env` files and key files are blocked by name and suffix.
- Sending mail is off by default and still asks for confirmation per message.
- Closing windows and power actions are off by default and ask first.
- Opening executables and scripts is off by default.
- **Strict confirmations** can require a visible yes for every tool call,
  including reads and small changes.
- **Allow cloud AI providers** can be switched off; the router then refuses every
  hosted provider and only permits Ollama or a local custom endpoint.
- Tool calls and confirmations are written to the local activity log with
  sensitive argument names redacted.

### Network

Snugger contacts a service only when the feature needs it:

- the selected AI provider (Gemini, OpenAI, Anthropic, OpenRouter, xAI,
  DeepSeek, Mistral, Groq, a local Ollama server, or a custom
  OpenAI-compatible endpoint) for chat and tool selection;
- the mail server for IMAP/SMTP;
- a weather, news or web-search endpoint for those tools;
- the voice-model host when a Piper voice or Whisper model is first downloaded.

There is no Snugger account, telemetry endpoint or analytics SDK. Files are not
uploaded by the Files screen. A cloud model receives the prompt and the tool
results needed to answer; a local Ollama model keeps that content on the laptop.

### Public builds

The public release is either the Windows installer/portable build or the source
zip. Both exclude `config`, `data`, `profiles`, logs, databases, downloaded
voices and virtual environments. Every artifact has a SHA-256 checksum.

- `scripts\build_windows.py` builds the Python-free app with PyInstaller and
  excludes Piper and owner-only packages. It ships LICENSE, COPYRIGHT, NOTICE and
  the Qt LGPL/GPL texts; Qt stays dynamically linked and replaceable.
- `scripts\package_release.py` builds the clean source zip.
- `requirements-lock.txt` pins the shipped runtime. `pip-audit` must report no
  known vulnerabilities before a release, and `scripts\make_sbom.py` records the
  exact component list.
- The installer is not code-signed yet. Check the published checksum before
  running it, and treat a mismatched hash as hostile.

No software can be guaranteed completely safe on every machine. The design
reduces risk through confirmations, path limits, a read-only mail default and a
cloud kill switch; it does not remove the risks listed below.

### Local channel

A second launch talks to the running copy over a local Qt named pipe
(`QLocalServer`/`QLocalSocket`) whose name includes the Windows user and the
profile. It carries only a "show" request and an acknowledgement. The channel is
local to the machine and is not exposed on the network.

## Threats that are out of scope

- A compromised Windows account, administrator malware, a keylogger or a
  malicious accessibility tool.
- Someone with physical access to an unlocked laptop.
- A malicious model provider or a compromised provider account.
- Prompt injection in a web page, email or document that persuades the model to
  request a harmful tool call. Confirmations and path limits reduce the impact;
  they do not make the model trustworthy.
- Supply-chain attacks in Python packages, Qt, model files or the operating
  system.
- Data recovery from deleted files or unencrypted disk images.

## Hardening checklist

- Use a Windows account password and lock the screen when you leave.
- Turn on BitLocker or device encryption.
- Use app passwords for mail, never the main account password.
- Keep the app, Python, Windows and the model runtimes updated.
- Use a local Ollama model for sensitive conversations if you do not want a
  cloud provider to see them.
- Review the activity log after unusual behavior.
- Turn off "Allow sending" and "Allow closing apps" when they are not needed.
- Do not paste API keys or passwords into the chat box. Use Settings.
- Back up `config` and `data` only to a trusted, encrypted location. The
  database is not encrypted at rest.
- If you share the laptop, use a separate Windows account or at least a separate
  Snugger profile. Profiles separate files; they are not a security boundary
  inside one Windows account.

## If a key leaks

1. Revoke the key at the provider immediately.
2. Create a new key and save it in Settings → Intelligence.
3. Remove the old key from any `.env` file, script or shell history.
4. Check the provider's usage dashboard for unexpected activity.
5. If `secrets.dat` or the laptop was exposed, treat every saved secret as
   compromised and rotate it.

## Dependency and distribution notes

- PySide6/Qt is used under the LGPL-3.0. A distributed bundle must keep Qt
  replaceable and include the LGPL notices. See NOTICE.
- Piper TTS and espeak-ng are GPL-3.0-or-later. They are optional and must not be
  bundled into a proprietary public build without GPL compliance. The default
  `requirements.txt` excludes Piper; the owner can install
  `requirements-owner.txt` for personal use.
- Voice and Whisper model files have their own licenses and are downloaded at
  runtime. Review them before redistributing.

This document is a technical description, not legal advice.

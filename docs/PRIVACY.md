# Privacy

Snugger is designed to keep its state on your laptop. This page explains exactly
what stays local, what can leave the machine, and how to turn cloud features off.

## The short version

- There is no Snugger account and no telemetry endpoint.
- Chat history, tasks, events, notes, the local mail cache, activity logs and
  settings are stored in SQLite and JSON files on your laptop.
- API keys and mail passwords are encrypted with **Windows DPAPI** for the
  current Windows account. The plaintext is not written to disk or logs.
- Microphone audio is processed locally by faster-whisper. It is not sent to a
  speech service.
- Files are read locally and shared by making a local copy. Snugger never uploads
  a file on its own.
- A cloud AI provider receives the conversation text and the tool results needed
  for the current answer. You can switch cloud providers off completely.
- Weather, news, web search and page fetching contact the public internet when
  you ask for them.

## What is stored, and where

A source or portable run keeps everything next to `app.py`/`Snugger.exe`. The
installed build keeps user data under `%LOCALAPPDATA%\Snugger`, outside the
program folder, so an upgrade or uninstall never overwrites it:

```
config/settings.json      ordinary settings, no secrets
config/secrets.dat        DPAPI-encrypted keys and passwords
data/snugger.db           tasks, events, notes, chat, mail cache, activity log
data/logs/snugger.log     diagnostics; secrets are redacted
data/logs/crash.log       native crash trace
data/cache/               generated voice audio
data/models/              local Whisper models
```

On an installed build, read that as
`%LOCALAPPDATA%\Snugger\config\...` and `%LOCALAPPDATA%\Snugger\data\...`.
Files you ask Snugger to save or share go to `Documents\Snugger`, which the
uninstaller never removes.

`SNUGGER_HOME` can move `config` and `data` somewhere else. A profile such as
`--profile second` uses `profiles/second/config` and `profiles/second/data`.
Profiles are separate files, not a security boundary inside one Windows account.
Use separate Windows accounts if two people need stronger isolation.

The public release package deliberately excludes `config`, `data`, `profiles`,
`.venv`, logs, databases and downloaded voice models.

## What leaves the laptop

### Cloud AI providers

When cloud AI is on and you send a message, the selected provider receives:

- your message and the recent conversation needed for context;
- the system prompt, including your name, city and saved memory facts;
- the list of tool names and descriptions;
- the result of any tool the model asks to run, when that result is needed for
  the next step.

It does **not** receive your API keys for other providers, your mail password, or
your whole file system. It receives only the text placed in the request. A tool
result can contain an email body, a document excerpt, a file name or a web page,
so review what you ask Snugger to read before sending it to a cloud model.

Turn this off in **Settings → Permissions → Allow cloud AI providers**. With it
off, the router refuses every hosted provider. A local Ollama server or a local
OpenAI-compatible endpoint can still be used. The setting is enforced in
`snugger/llm.py`, not just displayed in the interface.

### Website projects

Each website role receives the written brief and the saved project data it
needs for its own pass. Auto routing can use another permitted provider for
review. Pin a provider in Settings to keep passes on that provider, or choose
private mode with a local endpoint. Website checkpoints are stored in the
active conversation. Deleting the conversation removes its checkpoint.
Selecting Export writes a copy to the path you choose.

### Deep tasks and second opinions

A deep task sends the goal, the written plan and the specialist results each
step needs. Auto routing can use different permitted providers for different
steps, and the independent verifier sees the goal and the actual step results or
failures. Only a research step can read public pages; its report is passed to
later steps as untrusted data. Mission checkpoints and the saved report stay in
the active conversation and are deleted with it. A second opinion is opt-in: it
sends the written question, without conversation history, memory or tools, to
every connected provider so their answers can be compared side by side.

### Mail

Mail is fetched over TLS with a read-only IMAP mailbox and `BODY.PEEK`, so
opening a message in Snugger does not mark it read on the server. The local cache
is stored in SQLite. Sending is off by default. When enabled, every send still
shows a confirmation with the recipient and the full text before SMTP is used.

### Web tools

`web_search`, `fetch_page`, `weather` and `news` make ordinary HTTP requests to
public services. The query or URL is visible to those services. Do not ask
Snugger to fetch private URLs unless you are comfortable with that request
leaving the laptop.

### Voice

Speech-to-text runs locally with faster-whisper. The standard build speaks with
the built-in Windows SAPI voice, which also runs locally. Piper is an optional
owner-only dependency and is not included in the public requirements file.

## Permissions and confirmations

- **Important actions** (the default) asks before sending mail, deleting,
  closing windows, power actions, calls and other risky changes.
- **Every tool action** asks before every tool call, including reads and small
  changes. Choose this in **Settings → Permissions** or in the first-run wizard.
- **Deny** is the safe answer. Denying an action leaves the laptop untouched and
  records the denial in the local activity log.
- File reads are limited to Documents, Desktop, Downloads, Pictures, Videos,
  Music and Snugger's data folder. Writes are limited to `Documents\Snugger` and
  Snugger's data folder. Credential folders and key files are blocked.
- `send_email` is blocked unless **Allow sending** is on. `close_window` is
  blocked unless **Allow closing apps** is on.

## Deleting your data

- **Settings → Privacy and activity → Clear chat history** removes stored chat
  messages.
- **Clear mail cache** removes downloaded mail; the server copy is untouched.
- **Open data folder** shows the SQLite database and logs.
- **Settings → About → Save diagnostics** writes a redacted support zip. It
  contains versions, safe settings, table counts and the log tail, never keys,
  mail, conversations or saved facts. Delete it after sharing.
- To remove everything, quit Snugger and uninstall it. The uninstaller keeps
  `%LOCALAPPDATA%\Snugger` by default and asks once before deleting it;
  `Documents\Snugger` is never removed. For a source or portable run, delete the
  app folder and its `config` and `data` folders. Delete the Desktop shortcut
  separately.
- Removing a provider key in Settings clears the encrypted secret for that
  provider.

## What Snugger does not do

- It does not create an account, phone home, sell data or run advertising.
- It does not upload files as part of sharing.
- It does not read browser cookies, password stores, `.env` files or private key
  files.
- It does not silently send mail. Sending requires both the setting and a
  per-message confirmation.
- It does not claim to be invulnerable. Keep Windows updated, use a separate
  Windows account for another person, and review confirmations.

## Public builds

If you pass Snugger to someone else, give them a published installer, portable
zip or source zip, not your working folder. Builds exclude secrets, databases,
logs, profiles and downloaded voices, and every artifact has a SHA-256 checksum.
See [INSTALL.md](INSTALL.md) and [SECURITY.md](SECURITY.md).

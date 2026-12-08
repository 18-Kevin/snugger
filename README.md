# Snugger

A quiet, local-first desktop assistant for Windows, free for anyone to download
and use.

Snugger sits in the tray, listens for **“Hey Snugger”**, and handles the small
things: tasks, reminders, a local calendar, email, files and photos, apps, volume,
weather and short web lookups. It speaks with a local voice and keeps its state
on the machine. Chat and tool calling can use Gemini, ChatGPT, Claude,
OpenRouter, xAI, DeepSeek, Mistral, Groq, a local Ollama model or a compatible
endpoint — one conversation, several providers, no need to leave the app.

Snugger opens to chat with recent conversations and projects in the sidebar.
Use the composer to attach documents, start research, schedule an event, or
switch between voice and typing. Auto Intelligence opens the provider,
reasoning, and mascot controls.

**Download:** use the latest Windows installer or portable build and follow
[docs/INSTALL.md](docs/INSTALL.md). The installed app needs no Python and speaks
with the built-in Windows voice. See [docs/PRIVACY.md](docs/PRIVACY.md) for
exactly what stays local and [docs/PROVIDERS.md](docs/PROVIDERS.md) for API-key
steps.

---

## What it can do

- **Build a static website** — choose **+ → Build a website** in a saved chat.
  A planner defines the files and acceptance checks, a builder creates the
  site, and a reviewer checks it. Snugger can make one repair and resume from
  a saved stage if interrupted. Inspect files in the artifact editor or
  export the checked site as a ZIP with SHA-256 checksums.
- **Deep tasks** — choose **+ → Deep task (multi-agent)** or type
  “Deep task: [goal]”. A planner splits the goal into up to six dependent
  steps, specialist agents do the work, and an independent verifier checks the
  combined result. One repair pass handles concrete findings. Progress is saved,
  so **Resume deep task** continues after a stop or provider outage. Only a
  research step reads public pages, and every step runs without tools. Step and
  model-call limits are adjustable in Settings.
- **Second opinion** — choose **+ → Ask for a second opinion** to send the same
  written question to every connected provider independently. Answers keep their
  provider labels, failures stay visible, and Snugger does not merge them.
- **Research with sources** — choose **+ → Research with sources** or type
  “Research with sources: [topic]”. Snugger searches the public web and
  returns clickable sources, with separate labels for page excerpts and
  search snippets. This search works without a model account.
- **Editable artifacts** — open a saved reply in the editor or start with
  **+ → New artifact**. Markdown and CSV have local previews. Export source
  files, Word documents, PowerPoint presentations or Excel workbooks. Use
  `---` on its own line to start a new slide when exporting to PowerPoint.
- **Reviewed drafts** — choose **+ → Plan, draft, and review** for a written
  deliverable that benefits from three model passes. Saved conversations
  checkpoint each pass, so **Resume reviewed draft** can finish after a
  cancellation or provider outage. The workflow uses your provider policy.
- **Tasks and reminders** — natural dates such as “tomorrow at 5pm”, “in 40
  minutes”, “next Friday”. Reminders arrive as tray notifications and speech.
- **Calendar** — a local month view with a day agenda. Try “Schedule my
  mathematics class tomorrow” in chat to review an editable draft. Select
  **Save to calendar** to add it to the local calendar.
- **Offline math** — use chat for arithmetic, polynomial calculus, or
  statistics over a comma-separated list. Try “Integrate x^2 from 0 to 3” or
  “Sample variance of 1, 2, 3”. “Plot x^2 from -3 to 3” opens an interactive
  graph with editable bounds and PNG export.
- **Mail** — read-only IMAP with a local cache. Opening a message in Snugger
  does not mark it read on the server. Sending is off by default and every
  message needs a visible confirmation.
- **Files, photos and videos** — a library of recent media from Pictures,
  Videos, Downloads, Desktop and Documents. Open a file, show it in Explorer,
  copy its path, or make a copy in `Documents\Snugger\Shared` to attach to a
  message. Snugger never uploads files itself.
- **Search everything** — `Ctrl+K` opens one palette over pages, actions, tasks,
  calendar events, notes, cached mail, recent files and a web fallback.
- **Multiple AI providers** — Gemini, OpenAI/ChatGPT, Anthropic/Claude,
  OpenRouter, xAI, DeepSeek, Mistral, Groq, Ollama and custom
  OpenAI-compatible endpoints. “Auto” tries every connected provider in order;
  you can pin one in Settings. Keys are encrypted with Windows DPAPI. The model
  picker includes **GPT-6.2 Astra**, and **Test key & fetch models** verifies a
  key without spending chat tokens.
- **Answer depth** — Detailed, Balanced or Concise. Detailed is the default and
  asks for complete answers with steps, code and checks instead of a one-line
  summary.
- **Privacy controls** — switch cloud AI off for local-only chat, or turn on
  strict confirmations so every tool call asks first. Important actions always
  ask.
- **Laptop control** — volume, brightness, media keys, lock, sleep, shutdown,
  opening apps. Power actions and closing programs ask first.
- **Voice** — local speech-to-text with faster-whisper and local speech with
  Piper (owner build) or the built-in Windows voice. Four Piper characters, five
  tone presets including the low Signature default, and adjustable pace.
- **Profiles** — separate `config` and `data` folders for another person, so two
  people can use one install without sharing a database or keys.
- **One running copy** — a second launch asks the first window to come forward
  instead of showing a dead-end error.

## Privacy posture

These are enforced in code, not just promised:

- API keys and passwords are encrypted with **Windows DPAPI** for the current
  Windows account. The plaintext is never written to disk or logs.
- Mail is fetched over TLS with a **read-only mailbox** and `BODY.PEEK`.
- Sending mail, closing windows and power actions show a **confirmation dialog**
  with the exact arguments first. **Deny** leaves the laptop untouched.
- **Strict confirmations** can ask before every tool call, including reads and
  small changes. Choose this in Settings → Permissions or the first-run wizard.
- **Allow cloud AI providers** can be switched off. The router then refuses
  every hosted provider and only uses local Ollama or a local custom endpoint.
- File reads are restricted to Documents, Desktop, Downloads, Pictures, Videos,
  Music and Snugger's data folder. Windows known folders are used, so
  OneDrive-redirected Desktop, Documents and Pictures still work. Credential
  folders, `.env` files and key files are blocked.
- Writes are restricted to `Documents\Snugger` and Snugger's own data folder.
  Sharing copies a file locally; it does not upload it.
- Microphone audio is processed locally. Nothing is sent to a speech service.
- Every tool call and confirmation is written to a local activity log.
- There is no telemetry endpoint and no Snugger account.

Cloud model providers receive the prompt and the tool results needed to answer.
Use **Ollama** or turn cloud AI off for conversations that should stay entirely
on the laptop. The full data-flow map is in [docs/PRIVACY.md](docs/PRIVACY.md).

## Requirements

- Windows 10 or 11, 64-bit
- No Python needed for the installed or portable build
- Python 3.11 or newer (tested on 3.14) only for a source run
- A microphone and speakers for voice; the keyboard works without them
- A model provider or a local Ollama server for general AI replies
- Internet for cloud providers, weather, news and web search; everything else
  runs locally

## Install

The public installer copies the program to
`%LOCALAPPDATA%\Programs\Snugger` and keeps settings and data in
`%LOCALAPPDATA%\Snugger`, outside the program folder. It does not need Python or
an administrator password. The portable zip runs from any folder; start it once
with `Snugger.exe --portable` to keep its data beside the program. Full steps,
checksums, upgrade and uninstall notes are in [docs/INSTALL.md](docs/INSTALL.md).

To run from source instead, for the public build:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

`requirements.txt` excludes **Piper**, so the public build uses the built-in
Windows SAPI voice. Piper is an optional, GPL-3.0 owner-only extra:

```powershell
pip install -r requirements-owner.txt
```

Do not bundle Piper into a proprietary public build. See [NOTICE](NOTICE) before
redistributing any build. The complete public install guide, including checksum
verification and uninstall steps, is [docs/INSTALL.md](docs/INSTALL.md).

Start it:

```powershell
python app.py
```

On first run the welcome wizard asks for your name, a voice, and optionally an
API key. The public build speaks with the built-in Windows voice. The owner build
can download a Piper voice model into `assets\voices`. The first speech
recognition downloads a Whisper model into `data\models`. Both voice paths run
locally.

Create or refresh the Desktop shortcut:

```powershell
python app.py --shortcut
```

The shortcut uses `pythonw.exe`, so no console window appears.

## Providers

Open **Settings → Intelligence**. Choose a preference, then set up one or more
providers:

| Provider | Key | Default endpoint | Example model |
| --- | --- | --- | --- |
| Gemini | aistudio.google.com/apikey | Google API | `gemini-3.5-flash-lite` |
| ChatGPT / OpenAI | platform.openai.com/api-keys | `api.openai.com/v1` | `gpt-6.2-astra` |
| Claude / Anthropic | console.anthropic.com | `api.anthropic.com/v1` | `claude-sonnet-4-20250514` |
| OpenRouter | openrouter.ai/keys | `openrouter.ai/api/v1` | `openai/gpt-6.2-astra` |
| xAI | console.x.ai | `api.x.ai/v1` | `grok-4` |
| DeepSeek | platform.deepseek.com/api_keys | `api.deepseek.com/v1` | `deepseek-chat` |
| Mistral | console.mistral.ai/api-keys | `api.mistral.ai/v1` | `mistral-large-latest` |
| Groq | console.groq.com/keys | `api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| Ollama | usually none | `localhost:11434/v1` | `llama3.2` |
| Custom | optional | your URL | your model |

Notes:

- **A ChatGPT subscription is not an API key.** ChatGPT Plus/Pro pays for the
  ChatGPT app; Snugger needs a separately billed key from
  `platform.openai.com/api-keys`. The same distinction applies to Claude and
  Gemini app plans.
- **GPT-6.2 Astra** is in the OpenAI preset list. Save an OpenAI API key, then
  use **Test key & fetch models** to confirm your account can see it.
- **Auto** tries the preferred provider first, then any other connected provider.
- Model names are editable. Provider catalogues change; if a model returns 404,
  use the fetched model list or enter a current model ID.
- Keys can also come from `GEMINI_API_KEY`, `OPENAI_API_KEY`,
  `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `XAI_API_KEY`,
  `DEEPSEEK_API_KEY`, `MISTRAL_API_KEY`, `GROQ_API_KEY`, `OLLAMA_API_KEY` or
  `CUSTOM_API_KEY`, but DPAPI storage in Settings is safer.
- The status line shows the connected order and whether chat is ready.
- Full steps and troubleshooting: [docs/PROVIDERS.md](docs/PROVIDERS.md).

## Search and files

- Press `Ctrl+K` anywhere in the window, use the sidebar search, or the search
  button in the conversation header.
- Type part of a task, note, mail subject, event, file name or page name.
- `Enter` opens the selected result. Pages, actions and files dispatch directly;
  notes and mail open in a viewer.
- **Files & media** shows counts for photos, videos and files, a filterable
  recent list, image thumbnails, and row actions for open, show in Explorer,
  copy path and share.
- **Share a file** saves a copy under `Documents\Snugger\Shared`, then offers to
  show it, copy its path, or open a mail draft with a note. Existing copies are
  never overwritten.

## Voice and the wake phrase

- Wake phrase: **“Hey Snugger”**.
- The wake detector uses a small local Whisper model and a fuzzy match, so
  “hey snugger”, “hey snuggler” and similar near-misses still work.
- Press **Ctrl+Space** anywhere in Windows to talk without the wake phrase.
- The tray menu also has **Talk now**.
- Voice, tone and pace are in **Settings → Voice**. The first preview may take
  a few seconds while the model downloads.
- Turn the wake phrase off to keep the microphone closed; Ctrl+Space and the
  mic button still work.
- Without Piper, the voice settings still save, but the Windows voice is used.
  Settings → Voice then lists the installed Windows voices instead of Piper
  characters, and tone and pace adjust the Windows voice's rate.

## Email

Use an **app password**, not your normal account password.

- Gmail: Google Account → Security → 2-Step Verification → App passwords.
  IMAP `imap.gmail.com:993`, SMTP `smtp.gmail.com:587`.
- Outlook: `outlook.office365.com:993` and `smtp.office365.com:587` (app
  password or OAuth may be required by the account).

Open **Settings → Email**, fill in the address, app password and servers, then
use **Test connection**. Reading is always available once connected. Sending
requires **Allow sending** plus a confirmation for each message.

## Profiles for another person

The owner keeps the original `config` and `data` folders. Another person on the
same Windows account can get a separate profile:

```powershell
python app.py --profile second
```

That uses `profiles\second\config` and `profiles\second\data`. The first launch
on a new profile runs onboarding again. Profiles are separate files, not a
security boundary inside one Windows account; use separate Windows accounts for
stronger isolation.

To point a shortcut at a profile, add `--profile second` to its arguments.

## Keyboard and tray

| Action | Shortcut |
| --- | --- |
| Search everything | `Ctrl+K` |
| Talk now | `Ctrl+Space` (global) |
| Send message | `Enter` in the chat box |
| New line | `Shift+Enter` |
| Close to tray | The window's close button |

The tray menu can open the window, start listening, toggle the wake phrase, or
quit. Closing the window keeps reminders and the wake phrase running unless
**Keep running in the tray** is turned off.

A second launch of the same profile brings the existing window forward. If the
window does not answer, Snugger offers to try again rather than pretending the
first copy is gone.

## Where things live

```
Snugger/
  app.py                    entry point, single-instance handshake
  snugger/
    assistant.py            conversation loop and tool execution
    config.py               settings + DPAPI secret storage
    diagnostics.py          redacted support bundle
    llm.py                  provider router and adapters
    localsearch.py          pages, tasks, mail, notes, files and actions
    mailbox.py              read-only IMAP, confirmed SMTP
    media.py                recent photo/video/file scan
    profiles.py             per-person folders
    safety.py               permission gate, path limits, activity log
    scheduler.py            reminder and event clock
    single_instance.py      local activation channel
    store.py                SQLite: tasks, events, mail, notes, chat
    timeparse.py            natural-language dates
    tools/                  one module per skill
    ui/                     PySide6 interface, theme, pages, onboarding
    voice/                  microphone, Whisper, Piper, SAPI fallback
  assets/                   app icon and downloaded voices (voices ignored by git)
  config/                   settings and encrypted secrets (ignored by git)
  data/                     database, logs, cache (ignored by git)
  docs/                     install, privacy, providers, ethics, security, maintenance
  packaging/                PyInstaller spec, Inno Setup script, licence texts
  profiles/                 per-person config and data (ignored by git)
  scripts/make_assets.py    regenerates the icon set
  scripts/package_release.py builds the clean source zip and checksum
  scripts/build_windows.py  builds the Python-free app and installer
  scripts/lock_dependencies.py pins the public runtime closure
  scripts/make_sbom.py      writes the CycloneDX component list
  tests/                    unit and offscreen UI tests
```

Provided you do not overwrite it, the original source run keeps writable state
inside the project. An installed build uses `%LOCALAPPDATA%\Snugger`; a source
or portable run keeps `config` and `data` next to the program unless
`SNUGGER_HOME` points somewhere else.

## Tests

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
$env:SNUGGER_NO_HOTKEY = "1"
python -m unittest discover -s tests -v
```

The UI tests use the offscreen Qt platform and do not open the microphone,
register the global hotkey, or touch your real data.

## Troubleshooting

- **No AI answer** — open Settings → Intelligence. The status line should list
  at least one connected provider. A 401 means the key is wrong; a 404 means the
  model name is retired; a 403/quota error means the account cannot use that
  model. Auto mode moves to the next provider; pinning a single provider does
  not.
- **No microphone** — check Windows privacy settings and the input device in
  Settings → Voice. The listener backs off instead of spamming notifications
  when the device disappears.
- **No Piper voice** — install `requirements-owner.txt`, or keep the Windows
  voice. The first preview downloads a model; check the internet connection.
- **A second launch did not appear** — the tray icon may still be running. Use
  the tray menu's **Open** item. If the process is stuck, end it in Task Manager
  and start again.
- **Mail login rejected** — use an app password. Normal passwords are refused
  by Gmail and Outlook for IMAP.
- **Something crashed or looks broken** — open Settings → About → **Save
  diagnostics**, or run `Snugger.exe --diagnostics`. The redacted zip has
  versions, table counts and the recent log, never keys, mail or conversations.
- **Logs** — `data\logs\snugger.log` for a source or portable run,
  `%LOCALAPPDATA%\Snugger\data\logs\snugger.log` when installed.

## License

Snugger is **proprietary software**, free for anyone to download and use for
personal, non-commercial purposes. You may pass complete, unmodified copies to
anyone at no charge. You may not reuse its code, publish a modified build,
incorporate it into another product, or sell it. See [LICENSE](LICENSE),
[COPYRIGHT](COPYRIGHT) and [NOTICE](NOTICE).

The project's promises and limits are described in [docs/PRIVACY.md](docs/PRIVACY.md),
[docs/ETHICS.md](docs/ETHICS.md), [docs/SECURITY.md](docs/SECURITY.md) and
[docs/MAINTENANCE.md](docs/MAINTENANCE.md). Installation is covered in
[docs/INSTALL.md](docs/INSTALL.md).

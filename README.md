# Snugger

A quiet, local-first desktop assistant for one Windows laptop.

Snugger sits in the tray, listens for **“Hey Snugger”**, and handles the small
things: tasks, reminders, a local calendar, email, files and photos, apps, volume,
weather and short web lookups. It speaks with a local voice and keeps its state
on the machine. Chat and tool calling can use Gemini, ChatGPT, Claude,
OpenRouter, a local Ollama model or a compatible endpoint — one conversation,
several providers, no need to leave the app.

The interface is deliberately warm and paper-like: cream surfaces, terracotta
accents, serif headings. It is not a dashboard, and it is not trying to look like
one.

---

## What it can do

- **Tasks and reminders** — natural dates such as “tomorrow at 5pm”, “in 40
  minutes”, “next Friday”. Reminders arrive as tray notifications and speech.
- **Calendar** — a local month view with a day agenda. No account or sync.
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
  OpenRouter, Ollama and custom OpenAI-compatible endpoints. “Auto” tries every
  connected provider in order; you can pin one in Settings. Keys are encrypted
  with Windows DPAPI.
- **Laptop control** — volume, brightness, media keys, lock, sleep, shutdown,
  opening apps. Power actions and closing programs ask first.
- **Voice** — local speech-to-text with faster-whisper and local speech with
  Piper (owner build) or the built-in Windows voice. Four Piper characters, four
  tone presets and adjustable pace.
- **Profiles** — separate `config` and `data` folders for a friend, so two people
  can use one install without sharing a database or keys.
- **One running copy** — a second launch asks the first window to come forward
  instead of showing a dead-end error.

## Privacy posture

These are enforced in code, not just promised:

- API keys and passwords are encrypted with **Windows DPAPI** for the current
  Windows account. The plaintext is never written to disk or logs.
- Mail is fetched over TLS with a **read-only mailbox** and `BODY.PEEK`.
- Sending mail, closing windows and power actions show a **confirmation dialog**
  with the exact arguments first.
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
Use **Ollama** for conversations that should stay entirely on the laptop.

## Requirements

- Windows 10 or 11
- Python 3.11 or newer (tested on 3.14)
- A microphone and speakers for voice; the keyboard works without them
- At least one model provider, or a local Ollama server
- Internet for cloud providers, weather, news and web search; everything else
  runs locally

## Install

From the project folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-owner.txt
```

`requirements-owner.txt` includes **Piper**, the optional GPL-3.0 voice engine
used by the owner's personal build. For a friend-safe install without Piper:

```powershell
pip install -r requirements.txt
```

Without Piper, Snugger automatically uses the built-in Windows SAPI voice. See
[NOTICE](NOTICE) before redistributing any build.

Start it:

```powershell
python app.py
```

On first run the welcome wizard asks for your name, a voice, and optionally an
API key. The first voice preview downloads a Piper voice model (owner build).
The first speech recognition downloads a Whisper model. Both are cached in
`assets\voices` and `data\models`, and both happen locally.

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
| ChatGPT / OpenAI | platform.openai.com/api-keys | `api.openai.com/v1` | `gpt-4.1-mini` |
| Claude / Anthropic | console.anthropic.com | `api.anthropic.com/v1` | `claude-sonnet-4-20250514` |
| OpenRouter | openrouter.ai/keys | `openrouter.ai/api/v1` | `openai/gpt-4.1-mini` |
| Ollama | usually none | `localhost:11434/v1` | `llama3.2` |
| Custom | optional | your URL | your model |

Notes:

- **Auto** tries the preferred provider first, then any other connected provider.
- Model names are editable. Provider catalogues change; if a model returns 404,
  enter a current model ID.
- Keys can also come from `GEMINI_API_KEY`, `OPENAI_API_KEY`,
  `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`, `OLLAMA_API_KEY` or
  `CUSTOM_API_KEY`, but DPAPI storage in Settings is safer.
- The status line shows the connected order and whether chat is ready.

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

## Email

Use an **app password**, not your normal account password.

- Gmail: Google Account → Security → 2-Step Verification → App passwords.
  IMAP `imap.gmail.com:993`, SMTP `smtp.gmail.com:587`.
- Outlook: `outlook.office365.com:993` and `smtp.office365.com:587` (app
  password or OAuth may be required by the account).

Open **Settings → Email**, fill in the address, app password and servers, then
use **Test connection**. Reading is always available once connected. Sending
requires **Allow sending** plus a confirmation for each message.

## Profiles for a friend

The owner keeps the original `config` and `data` folders. A friend gets a
separate profile:

```powershell
python app.py --profile friend
```

That uses `profiles\friend\config` and `profiles\friend\data`. The first launch
on a new profile runs onboarding again. Profiles are separate files, not a
security boundary inside one Windows account; use separate Windows accounts for
stronger isolation.

To point a shortcut at a profile, add `--profile friend` to its arguments.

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
  docs/                     ethics, security and maintenance notes
  profiles/                 per-person config and data (ignored by git)
  scripts/make_assets.py    regenerates the icon set
  tests/                    unit and offscreen UI tests
```

Writable state stays inside the project by default. Set `SNUGGER_HOME` to put
`config` and `data` somewhere else.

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
- **Logs** — `data\logs\snugger.log` (or the profile's `data\logs`).

## License

Snugger is **proprietary software**, free for personal use but not open source.
You may install it and share an unmodified copy with a friend for personal use.
You may not reuse its code, ship a modified build, or sell it. See
[LICENSE](LICENSE), [COPYRIGHT](COPYRIGHT) and [NOTICE](NOTICE).

The project's promises and limits are described in [docs/ETHICS.md](docs/ETHICS.md),
[docs/SECURITY.md](docs/SECURITY.md) and [docs/MAINTENANCE.md](docs/MAINTENANCE.md).

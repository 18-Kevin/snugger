# Snugger

A quiet desktop assistant for one Windows laptop.

Snugger sits in the tray, listens for **“Hey Snugger”**, and handles the small
things: tasks, reminders, a local calendar, email, apps, files, volume, weather
and short web lookups. It speaks with a local voice and keeps its state on the
machine. Gemini is used for language and tool selection, not for storage.

The interface is deliberately warm and paper-like: cream surfaces, terracotta
accents, serif headings. It is not a dashboard, and it is not trying to look
like one.

---

## What it can do

- **Tasks and reminders** — natural dates such as “tomorrow at 5pm”, “in 40
  minutes”, “next Friday”. Reminders arrive as tray notifications and speech.
- **Calendar** — a local month view with a day agenda. No account or sync.
- **Mail** — read-only IMAP with a local cache. Opening a message in Snugger
  does not mark it read on the server. Sending is off by default and every
  message needs a visible confirmation.
- **Laptop control** — volume, brightness, media keys, lock, sleep, shutdown,
  opening apps and folders, window focus, screenshots, system report.
- **Files** — search and read documents inside the usual user folders; write
  notes only into `Documents\Snugger` or Snugger's own data folder.
- **Web** — weather, news headlines, page summaries and web search.
- **Memory** — small facts you ask it to remember, stored in SQLite.
- **Voice** — local speech-to-text with faster-whisper and local speech with
  Piper. Four voice characters, four tone presets, adjustable pace.

## Privacy posture

These are enforced in code, not just promised:

- API keys and passwords are encrypted with **Windows DPAPI** for the current
  Windows account. The plaintext is never written to disk or logs.
- Mail is fetched over TLS with a **read-only mailbox** and `BODY.PEEK`.
- Sending mail, closing windows and power actions show a **confirmation
  dialog** with the exact arguments first.
- File reads are restricted to Documents, Desktop, Downloads, Pictures,
  Videos, Music and Snugger's data folder. Windows known folders are used, so
  OneDrive-redirected Desktop, Documents and Pictures still work. Credential
  folders, `.env` files and key files are blocked.
- Microphone audio is processed locally. Nothing is sent to a speech service.
- Every tool call and confirmation is written to a local activity log.

## Requirements

- Windows 10 or 11
- Python 3.11 or newer (tested on 3.14)
- A microphone and speakers
- A Gemini API key for conversation and tool calling
  ([aistudio.google.com/apikey](https://aistudio.google.com/apikey))
- Internet for Gemini, weather, news and web search; everything else is local

## Install

From the project folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Start it:

```powershell
python app.py
```

On first run the welcome wizard asks for your name, a voice, and (optionally)
a Gemini key. The first voice preview downloads a Piper voice model. The first
speech recognition downloads a Whisper model. Both are cached in
`assets\voices` and `data\models`, and both happen locally.

Create or refresh the Desktop shortcut:

```powershell
python app.py --shortcut
```

The shortcut uses `pythonw.exe`, so no console window appears.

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

## Email

Use an **app password**, not your normal account password.

- Gmail: Google Account → Security → 2-Step Verification → App passwords.
  IMAP `imap.gmail.com:993`, SMTP `smtp.gmail.com:587`.
- Outlook: `outlook.office365.com:993` and `smtp.office365.com:587` (app
  password or OAuth may be required by the account).

Open **Settings → Email**, fill in the address, app password and servers, then
use **Test connection**. Reading is always available once connected. Sending
requires **Allow sending** plus a confirmation for each message.

## Keyboard and tray

| Action | Shortcut |
| --- | --- |
| Talk now | `Ctrl+Space` (global) |
| Send message | `Enter` in the chat box |
| New line | `Shift+Enter` |
| Close to tray | The window's close button |

The tray menu can open the window, start listening, toggle the wake phrase, or
quit. Closing the window keeps reminders and the wake phrase running unless
**Keep running in the tray** is turned off.

## Where things live

```
Snugger/
  app.py                  entry point
  snugger/
    assistant.py          conversation loop and tool execution
    config.py             settings + DPAPI secret storage
    llm.py                Gemini client and model fallback
    mailbox.py            read-only IMAP, confirmed SMTP
    safety.py             permission gate, path limits, activity log
    scheduler.py          reminder and event clock
    store.py              SQLite: tasks, events, mail, notes, memory, chat
    timeparse.py          natural-language dates
    tools/                one module per skill
    ui/                   PyQt6 interface, theme, pages, onboarding
    voice/                microphone, Whisper, Piper, wake detection
  assets/                 app icon and downloaded voices (voices ignored by git)
  config/                 settings and encrypted secrets (ignored by git)
  data/                   database, logs, cache (ignored by git)
  scripts/make_assets.py  regenerates the icon set
  tests/                  unit and offscreen UI tests
```

Writable state stays inside the project by default. Set `SNUGGER_HOME` to put
`config` and `data` somewhere else.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The UI test runs with the offscreen Qt platform and does not open the
microphone, register the global hotkey, or touch your real data.

## Troubleshooting

- **No Gemini answer** — check the key in Settings → Intelligence and the
  model. The app starts with a fast Flash-Lite model and falls back across a
  few Flash models. A retired model returns a 404; a busy one returns a 503.
  Requests time out after ten seconds so the app can move on instead of
  hanging.
- **No microphone** — check Windows privacy settings and the input device in
  Settings → Voice. The listener backs off instead of spamming notifications
  when the device disappears.
- **No voice** — the first preview downloads a model. Check the internet
  connection, then try **Preview voice** again. If Piper fails, the Windows
  SAPI voice is used as a fallback.
- **Mail login rejected** — use an app password. Normal passwords are refused
  by Gmail and Outlook for IMAP.
- **Logs** — `data\logs\snugger.log`.

## License

MIT. See [LICENSE](LICENSE).

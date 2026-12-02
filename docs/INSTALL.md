# Install Snugger

Snugger runs on Windows 10 or 11. The public build uses only the packages in
`requirements.txt`; it does **not** include Piper, so speech uses the built-in
Windows voice.

## What you need

- Windows 10 or 11, 64-bit
- Python 3.11 or newer (tested on 3.14)
- About 1 GB free for Python packages and local speech models
- A microphone and speakers for voice; the keyboard works without them
- Internet for the first package install, and for any cloud AI provider
- At least one AI provider, or a local Ollama server

## Install from a release zip

1. Download `Snugger-<version>-source.zip` and its `.sha256` file.
2. Check the download in PowerShell:

   ```powershell
   Get-FileHash .\Snugger-1.0.0-source.zip -Algorithm SHA256
   ```

   The value must match the `.sha256` file. If it does not, delete the zip and
   download it again.

3. Extract the zip to a folder you control, for example
   `C:\Users\YourName\Apps\Snugger`.
4. Open PowerShell in that folder.
5. Create a virtual environment and install the dependencies:

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

   If PowerShell blocks the activation script, run
   `Set-ExecutionPolicy -Scope Process Bypass` for this window only, then try
   again. You can also skip activation and use
   `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.

6. Start Snugger:

   ```powershell
   .\.venv\Scripts\python.exe app.py
   ```

7. The first-run wizard asks for your name, voice, and optionally an API key.
   The first speech-recognition use downloads a Whisper model into
   `data\models`; this happens locally.

8. Optional: create a Desktop shortcut that starts without a console window:

   ```powershell
   .\.venv\Scripts\python.exe app.py --shortcut
   ```

## Voice

The public build uses **Windows SAPI**, which is already installed with Windows.
Choose a voice in **Settings → Voice**. If no suitable voice is installed, add
one in Windows Settings → Time & language → Speech.

Piper is an optional owner-only extra because `piper-tts` is GPL-3.0-or-later.
Do not add it to a proprietary public build unless you are prepared to comply
with the GPL. The app automatically falls back to SAPI when Piper is absent.

## Add an AI provider

Open **Settings → Intelligence**, choose a provider, paste an API key, save, and
press **Test key & fetch models**. See [PROVIDERS.md](PROVIDERS.md) for exact
links and the difference between an app subscription and an API key.

If you want everything local, install Ollama and use the **Local model**
provider. Turn off **Allow cloud AI providers** in Settings → Permissions.

## First-run privacy choices

- **Allow cloud AI providers** — on by default so a saved key works. Turn it off
  for local-only chat.
- **Ask before every tool action** — off by default. Important actions still ask.
  Turn it on if you want a confirmation before every tool call.
- **Start with Windows** — optional.
- **Keep running in the tray** — on by default so reminders still arrive.

Every confirmation has **Deny** and **Allow**. Deny leaves the laptop untouched.

## Update

1. Quit Snugger from the tray.
2. Back up `config` and `data` if you want to keep tasks, mail cache and settings.
3. Replace the program files with the new release, keeping your `config` and
   `data` folders.
4. Run `pip install -r requirements.txt` again in the virtual environment.
5. Start Snugger and check Settings → Intelligence.

Do not copy `config` or `data` from someone else's machine. The DPAPI secrets are
tied to the Windows account that created them.

## Uninstall

1. Quit Snugger from the tray.
2. Delete the app folder, including `.venv`, `config` and `data`.
3. Delete the Desktop shortcut if you created one.
4. Remove the startup entry in Windows Settings → Apps → Startup if it is still
   listed.

There is no uninstaller service and no leftover account.

## Public distribution

Build a clean zip with:

```powershell
python scripts\package_release.py
```

The script includes source, docs, requirements and icons, and excludes `.venv`,
`config`, `data`, `profiles`, logs, databases, downloaded voices and secrets. It
writes `dist\Snugger-<version>-source.zip` and a SHA-256 file. Share the zip and
checksum, not your working folder.

## Troubleshooting

- **`python` not found** — install Python from python.org and enable "Add Python
  to PATH", or use the `py -3` launcher.
- **PySide6 will not install** — make sure you are on 64-bit Windows and a
  supported Python version. Upgrade pip first.
- **No sound** — check the output device in Settings → Voice and the Windows
  volume mixer.
- **No microphone** — check Windows privacy settings and the input device.
- **No AI answer** — check the provider status line and run the key test. A 401
  means the key is wrong; a 404 means the model ID is retired.
- **Logs** — `data\logs\snugger.log` (or the profile's data folder).

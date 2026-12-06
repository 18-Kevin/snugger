# Install Snugger

Snugger runs on Windows 10 or 11. The public build uses only the packages in
`requirements.txt`; it does **not** include Piper, so speech uses the built-in
Windows voice.

## What you need

- Windows 10 or 11, 64-bit
- About 1 GB free for the program and local speech models
- A microphone and speakers for voice; the keyboard works without them
- Internet for any cloud AI provider, or a local Ollama server
- Python 3.11 or newer (tested on 3.14) only if you run from source

## Install the Windows app

The public build needs no Python. Choose either the installer or the portable
folder.

### Installer

1. Download `Snugger-<version>-installer.exe` and its `.sha256` file.
2. Check the download in PowerShell:

   ```powershell
   Get-FileHash .\Snugger-1.1.0-installer.exe -Algorithm SHA256
   ```

   The value must match the `.sha256` file. If it does not, delete the file and
   download it again.
3. Run the installer. It installs for the current Windows account only and does
   not ask for an administrator password.
4. Start Snugger from the Start menu or the optional Desktop shortcut. The
   first-run wizard asks for your name, voice, and optionally an API key.

The program goes to `%LOCALAPPDATA%\Programs\Snugger`. Settings and data go to
`%LOCALAPPDATA%\Snugger`, outside the program folder, so upgrading and
uninstalling do not touch them accidentally. Files you ask Snugger to save go to
`Documents\Snugger`.

### Portable folder

1. Download `Snugger-<version>-windows-x64.zip` and its `.sha256` file, and
   check the hash as above.
2. Extract it to a folder you control.
3. Run `Snugger.exe` from the extracted folder with its `_internal` directory
   beside it.
4. To keep settings and data beside the program, launch with
   `Snugger.exe --portable` each time, or use a shortcut created with
   `Snugger.exe --portable --shortcut`. Named profiles keep their own
   subfolders under `profiles`.

## Run from source

Use this if you want to read or change the code. Every data folder stays inside
the project, which is convenient for development.

1. Download `Snugger-<version>-source.zip` and its `.sha256` file.
2. Check the download in PowerShell:

   ```powershell
   Get-FileHash .\Snugger-1.1.0-source.zip -Algorithm SHA256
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
one in Windows Settings → Time & language → Speech, then restart Snugger.
Pace controls the speaking speed. Tone also changes pitch on voices that
support it.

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

- **Installed build:** quit Snugger from the tray, then run the new installer.
  It replaces the program files and keeps your settings, keys, tasks,
  conversations and cached mail. No Python packages are involved.
- **Portable build:** quit Snugger and extract the update to a new folder. If
  you used `--portable`, copy your `config`, `data` and `profiles` folders
  to the new folder, then launch there with `--portable`.
- **Source build:** quit Snugger, replace the program files with the new release,
  keep your `config` and `data` folders, run
  `pip install -r requirements.txt` again, and check Settings → Intelligence.

Back up `config` and `data` first if the release notes mention a migration. Do
not copy `config` or `data` from someone else's machine. The DPAPI secrets are
tied to the Windows account that created them.

For a first move from source to the installer, quit both copies. On the same
Windows account, back up the source `config`, `data` and `profiles`
directories and copy them into `%LOCALAPPDATA%\Snugger` before the first
installed launch. If the destination already contains data, keep both
versions instead of replacing the destination.

## Uninstall

- **Installed build:** use Windows Settings → Apps → Snugger → Uninstall. It
  keeps `%LOCALAPPDATA%\Snugger` by default and asks once if you also want to
  remove settings, keys and local data. `Documents\Snugger` is never removed.
  The Desktop shortcut is removed with the program.
- **Portable or source build:** quit Snugger, delete the program folder, delete
  the Desktop shortcut if you created one, and remove the startup entry in
  Windows Settings → Apps → Startup if it is still listed.

There is no uninstaller service, no telemetry and no leftover account.

## Diagnostics

If something goes wrong, open **Settings → About** and press **Save
diagnostics**. Snugger writes a zip with versions, safe settings, table counts
and the recent log. Keys, passwords, mail bodies, conversations and saved facts
are never included, and paths, e-mail addresses and credential-shaped text are
redacted. Review the file before sharing it.

From a terminal you can write the same bundle without opening the window:

```powershell
.\Snugger.exe --diagnostics
.\Snugger.exe --diagnostics C:\Users\You\Desktop\snugger-bundle.zip
```

`Snugger.exe --version` prints the version. Logs live in
`%LOCALAPPDATA%\Snugger\data\logs`, or `data\logs` for a source or portable run.

## Public distribution

Build a clean source zip with:

```powershell
python scripts\package_release.py
```

The script includes source, docs, requirements and icons, and excludes `.venv`,
`config`, `data`, `profiles`, logs, databases, downloaded voices and secrets. It
writes `dist\Snugger-<version>-source.zip` and a SHA-256 file.

For the Python-free Windows build:

```powershell
python -m pip install -r requirements-lock.txt pyinstaller==6.22.3
python scripts\build_windows.py                 # folder + portable zip
python scripts\build_windows.py --installer     # also needs Inno Setup 6.3+
```

Run the executable and installer smoke tests using the same Windows account:

```powershell
python scripts\verify_windows.py --version 1.1.0 --portable dist\Snugger\Snugger.exe --installer dist\Snugger-1.1.0-installer.exe
```

The build excludes Piper and owner-only packages, ships LICENSE, COPYRIGHT,
NOTICE, the Qt LGPL/GPL texts and the human docs, and writes SHA-256 files for
every artifact. See `docs/MAINTENANCE.md` for the full release checklist. Share
the artifact and checksum, not your working folder.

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

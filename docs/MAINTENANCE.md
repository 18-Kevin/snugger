# Maintenance

This is the practical guide for keeping Snugger healthy.

## Shape of the project

```
Snugger/
  app.py                     entry point, single-instance handshake, Qt startup
  snugger/
    assistant.py             conversation loop and tool execution
    config.py                settings + DPAPI secret storage
    llm.py                   provider router and adapters
    localsearch.py           one index for pages, tasks, mail, notes and files
    mailbox.py               read-only IMAP, confirmed SMTP
    media.py                 recent photo/video/file scan
    paths.py                 profile-aware folders
    profiles.py              per-person profile helpers
    safety.py                permission gate, path limits, activity log
    scheduler.py             reminder and event clock
    single_instance.py       local activation channel
    store.py                 SQLite schema and queries
    timeparse.py             natural-language dates
    tools/                   one module per skill
    ui/                      PySide6 interface, theme, pages, onboarding
    voice/                   microphone, Whisper, Piper, SAPI fallback
  assets/                    app icon; downloaded voices are ignored by git
  config/                    settings and encrypted secrets (ignored by git)
  data/                      database, logs, cache (ignored by git)
  docs/                      install, privacy, providers, ethics, security, maintenance
  profiles/                  per-person config and data (ignored by git)
  scripts/make_assets.py     regenerates the icon set
  scripts/package_release.py builds the clean public zip and checksum
  tests/                     unit and offscreen UI tests
```

## Environment

Use the project virtual environment:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-owner.txt   # owner build, includes Piper
# or
pip install -r requirements.txt         # public build, no GPL Piper
```

`requirements-owner.txt` adds `piper-tts`. Without it, Snugger uses the Windows
SAPI voice automatically. Do not add Piper to a distributed proprietary build
without reading NOTICE and `docs/SECURITY.md`.

## Run, compile and test

```powershell
python app.py
python app.py --profile second
python -m compileall -q app.py snugger tests scripts
$env:QT_QPA_PLATFORM = "offscreen"
$env:SNUGGER_NO_HOTKEY = "1"
python -m unittest discover -s tests -v
```

The UI tests use a shared `QApplication` in `tests/qtapp.py`; keep using it when
adding test modules. A crash in an offscreen test usually means a widget wrapper
was collected while Qt still owned the underlying C++ object, not a failure of
the feature under test.

## Adding a provider

1. Add the label, default model, base URL, secret name and environment name to
   the dictionaries at the top of `snugger/llm.py`.
2. Implement an adapter with `complete(history, tools, model)` returning
   `LLMResult`.
3. Add it to `LLMClient.generate` and the provider order.
4. Update `PROVIDER_ORDER`, `MODEL_SETTINGS`, `BASE_SETTINGS` and
   `MODEL_PRESETS` in `snugger/ui/pages/settings.py` and `snugger/llm.py`.
5. Test both a normal answer and a tool call. Check that a 401/404 produces a
   useful error and that fallback continues to the next provider.

Adapters must not log prompts, keys or tool arguments that contain secrets.

## Adding a tool

1. Create or edit a module under `snugger/tools/`.
2. Decorate the function with `@tool(...)`, including a JSON schema, risk level,
   category and action label.
3. Use `resolve_read_path` and `resolve_write_path` for every path.
4. Return a short, human sentence. Raise or return an error rather than leaking a
   traceback.
5. Register the module in `snugger/tools/__init__.py`.
6. Add the tool to `snugger/localsearch.py` only if it should be discoverable
   from search.
7. Add a unit test for the happy path and for the blocked path.

Confirmations are decided in `SafetyGate`, not inside the tool. A tool that
claims `Risk.ASK` will get the confirmation dialog automatically.

## Adding a page

1. Build a `QWidget` page in `snugger/ui/pages/`.
2. Add it to `PAGES` and the `self.pages` dictionary in `snugger/window.py`.
3. Use `scroll_page()` for long pages; it sets a minimum-size constraint so
   form controls cannot be squeezed during the first layout pass.
4. Add `refresh()` if the page shows dynamic data and call it from
   `MainWindow.refresh`.
5. Add a `SearchEngine` entry if the page is a place people should reach from
   Ctrl+K.
6. Update the UI smoke test page count and page set.

## Search

`SearchEngine` searches actions, pages, tasks, events, notes, cached mail and a
cached recent-file list. Keep the index local and synchronous. Do not crawl the
disk on every keystroke: `FilesPage` refreshes the file cache in a worker and
calls `SearchEngine.set_files`.

## Profiles and paths

- The owner uses the original `config/` and `data/`.
- `python app.py --profile second` uses `profiles/second/config` and
  `profiles/second/data`.
- `SNUGGER_HOME` relocates the writable folders for the current profile.
- `SNUGGER_PROFILE` is read before `snugger.paths` freezes the paths. Keep the
  `--profile` parsing in `app.py` ahead of every `snugger` import.
- `profiles/`, `config/`, `data/` and `assets/voices/` are gitignored. Never
  commit a real database, key, mail password or downloaded model.

## Data and recovery

- Database: `data\snugger.db` (or `profiles\<name>\data\snugger.db`).
- Settings: `config\settings.json`; secrets: `config\secrets.dat`.
- Logs: `data\logs\snugger.log`.
- To reset the app, quit it, move `config` and `data` aside, and start again.
  Onboarding will run.
- Schema changes belong in `Store._migrate` (or the equivalent schema setup) and
  must be additive. Test with an existing database, not only a fresh one.
- The database is not encrypted. Back it up only to a trusted, encrypted place.

## Voice

- Piper is optional and GPL-3.0-or-later; it is imported lazily.
- When Piper is absent, the SAPI fallback is used and the app stays functional.
- The first whisper/Piper model download needs internet. Models are cached under
  `data\models` and `assets\voices`; neither is in git.
- Never make the wake detector open the microphone when both the wake phrase and
  the manual button are off.

## Release checklist

1. Confirm the working tree is clean and the version in `snugger/__init__.py` is
   bumped.
2. `python -m compileall -q app.py snugger tests scripts` passes.
3. Full test suite passes with the offscreen platform.
4. Launch the real window; check Home, Conversation, Tasks, Inbox, Calendar,
   Files & media and Settings.
5. Check Ctrl+K, Ctrl+Space, tray menu, autostart and the second-launch handshake.
6. Confirm first-run onboarding on a clean profile.
7. Test one provider with a real key; test fallback with the preferred provider
   unavailable.
8. Verify no secret, database, profile or downloaded model is staged for commit.
9. Update README, NOTICE, `docs/PRIVACY.md`, `docs/PROVIDERS.md` and
   `docs/SECURITY.md` for new dependencies or permissions.
10. Build the clean public zip with `python scripts\package_release.py`. Confirm
    the manifest has no `config`, `data`, `profiles`, `.venv`, logs, databases,
    downloaded voices or live-looking credentials.
11. For a public build: use `requirements.txt` (no Piper), keep Qt dynamically
    linked, include LICENSE, COPYRIGHT and NOTICE, and test on a clean Windows
    account.
12. Tag the release and publish only after the checks above.

## Versioning

Snugger uses a simple `MAJOR.MINOR.PATCH` version in `snugger/__init__.py`.
Breaking profile/database changes need a minor or major bump and a migration
note. UI-only fixes can use a patch bump.

## Known constraints

- PySide6/Qt is LGPL-3.0; a packaged proprietary build must keep Qt replaceable
  and ship the LGPL notices. This is a distribution obligation, not an optional
  courtesy.
- Piper is GPL-3.0-or-later and is excluded from the public requirements.
- Cloud model names change. Keep fallbacks and make the error message point to
  Settings.
- Mail providers increasingly require app passwords or OAuth. Snugger documents
  app passwords; OAuth is not implemented.
- Windows-only integrations are guarded, but the test suite is the source of
  truth.

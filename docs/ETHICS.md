# Ethics

Snugger is a small, personal assistant. It is built around a simple idea: the
person at the keyboard stays in charge. This document describes the promises the
project tries to keep, and the places where those promises have limits.

## Principles

### The person comes first

Snugger exists to reduce friction, not to make decisions for someone. It asks
before doing anything that is hard to undo, and it explains what it is about to
do in plain language.

### Local by default

Tasks, notes, calendar entries, mail cache, conversation history and settings
stay on the laptop. Microphone audio is processed locally. The wake phrase is
detected on the device. There is no analytics service, no telemetry endpoint and
no hidden upload of files.

### Clear boundaries

Snugger reads only from the usual personal folders and its own data folder. It
writes only inside `Documents\Snugger` and its own data folder. Credential
stores, `.env` files, private keys and browser password databases are blocked.
It never sends mail without a fresh confirmation showing the recipient and the
text.

### Honesty about AI

A language model can be wrong, can misunderstand a request and can invent a
detail. Snugger tries to show which provider answered and to keep tool calls
visible in the activity log. It is not a doctor, lawyer, accountant or emergency
service. Important decisions need a human check.

### Consent is not a one-time setting

Permissions are visible in Settings, and dangerous actions ask again. Turning on
"allow sending" does not remove the per-message confirmation. Closing windows
and power actions behave the same way. Strict mode can require a confirmation for
every tool call. Cloud providers can be switched off entirely for local-only
chat, and the switch is enforced by the router rather than only displayed.

### Sharing is copying, not uploading

The Files screen can copy a path, save a copy, show a file in Explorer or open a
mail draft with a note. Snugger never uploads a file to a server of its own. If
you attach a file to a message yourself, the mail provider's terms apply.

### Another person's data belongs to them

Profiles keep each person's config, database, logs and notes in a separate
folder. The owner should not browse another person's profile, and a public
download should never include someone else's `config`, `data` or `profiles`
folder. Profiles are separate files, not a security boundary inside one Windows
account; use separate Windows accounts for stronger isolation.

### Accessibility and calm

The interface avoids flashing, dark patterns and pressure. Text is readable,
controls have labels and tooltips, and voice output can be turned off. The app
should be usable without a microphone.

## What Snugger will not do

- It will not secretly listen, record or transcribe when the wake phrase and
  microphone button are both off.
- It will not upload personal files to a Snugger server.
- It will not read browser passwords, Windows credential stores or private keys.
- It will not send email, close programs or shut down the laptop without a
  confirmation.
- It will not train a model on the user's conversations.
- It will not pretend an answer came from a human.

## Limits

- Cloud providers receive the prompt and tool results needed to answer. Their
  privacy terms apply; a local model avoids that transfer.
- Prompt injection is possible when a web page or document contains hostile
  instructions. Tool confirmations and folder limits reduce the damage but do
  not remove the risk.
- The database is not encrypted at rest. Windows account security and disk
  encryption are the main protections.
- The project is maintained by one person. It has not been through an
  independent security audit.

## Reporting an ethical concern

If a feature feels manipulative, invasive or unsafe, open a private security
advisory or contact the maintainer through GitHub
<https://github.com/18-Kevin>. Good-faith reports are welcome.

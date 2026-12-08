# Changelog

## 1.1.6-dev

- Added **Deep task:** multi-agent missions. A planner creates a small
  dependency-aware plan, specialist agents run bounded steps in order or two at
  a time, an independent verifier checks the combined result, and one repair
  pass handles concrete findings. Only a research step may read public pages,
  and it passes them on as untrusted content.
- Mission checkpoints, provider outages, completed steps, verification and the
  final answer are saved in SQLite schema version 7. **Resume deep task**
  continues an interrupted run without repeating finished work, and a saved
  report lists every step and finding. Step and model-call budgets are
  adjustable in Settings.
- Added direct support for xAI, DeepSeek, Mistral and Groq alongside the
  existing providers, with network-policy and model-catalogue coverage.
- Added **Second opinion:** to ask every configured provider the same question
  independently. Answers keep their provider and model labels, failures remain
  visible, and no agreement is invented.
- Added a low, unhurried **Signature** speech tone as the default style. This is
  a local voice preset, not a clone of the private reference recording.
- Expanded the regression suite to cover mission planning, dependencies,
  parallel agents, resume, repair, research failure, cascade deletion, provider
  routing, comparison and the second-opinion entry point.

## 1.1.5-dev

- Added a saved-chat website workflow with separate planning, building and
  review passes. Auto routing can assign review to another configured provider.
- Added local verification of a site's structure, bundled references, and
  planned text and section checks. The workflow repairs once when a check or
  reviewer finds an issue.
- Added editor access to website files and a verified ZIP export with checksums.

## 1.1.4-dev

- Added a direct web research report with clickable sources, page excerpts
  and clearly labeled search snippets. Research follows network permissions
  and takes no model call.
- Fixed document indexing when Windows uses different names for the same
  path, including the short names used by some temporary directories.

## 1.1.3-dev

- Added offline polynomial expansion, differentiation and exact integration.
- Added mean, median, sample and population variance and standard deviation
  for written number lists.
- Added an interactive polynomial graph with editable bounds and PNG export.

## 1.1.2-dev

- Added a local, conversation-scoped artifact editor. Markdown and CSV have
  previews. Exports include raw source, DOCX, PPTX, and XLSX. Spreadsheet
  exports preserve formula-shaped inputs as literal text.
- Added a reviewed-draft workflow with planning, drafting, and review passes.
  Each completed pass is saved in the conversation and can be resumed after a
  provider error or an interruption. Auto can prefer reasoning-capable models
  for planning and review. The workflow uses the existing provider policy.
- Added custom text for voice previews using the selected local speech engine.
- Enabled Windows build and verification CI on the development branch.

## 1.1.1-dev

- Rebuilt the desktop interface around chat, recent conversations and projects.
- Added optional mascot, offline arithmetic and inline calendar drafts.
- Isolated unsent chat drafts and attachments by conversation.

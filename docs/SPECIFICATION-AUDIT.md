# Snugger master specification audit

This audit uses the 33 sections recovered from the OpenCode conversation export and the reconstructed 1.1 development tree. The export preserved source edits and test logs. The original Git objects, Windows build artifacts, and private voice reference pack were absent. The recovered checkpoints therefore have new commit IDs.

| Section | Current implementation and open work |
| --- | --- |
| 1. Product vision | Windows desktop assistant with local state, a tray UI, and optional hosted models. Reliable completion of arbitrary multi-stage projects is still open. |
| 2. Inspect the project | Recovered the OpenCode sources over the verified public 1.0 baseline. The release and regression checks are recorded in the status document. Native laptop performance remains unmeasured. |
| 3. Architecture | Validated tool arguments, provider/network policy, cancellation, a local audit log, conversation storage, and optimistic SQLite job checkpoints are implemented. Crash-resumable job state covers deep tasks and website projects; wider background job types remain open. |
| 4. Central intelligence | Chat can plan and call permitted tools within a turn. Deep tasks add persistent planning, dependent specialist work, bounded verification and one repair, with resumption after interruption. Arbitrary long-running autonomous work remains open. |
| 5. Multi-agent architecture | Up to six specialist agent roles can run a dependency-aware mission, with at most two independent steps in parallel. Agents have no tools or shell; only a research step may use the bounded public-web reader. A general workspace or agent plugin system remains open. |
| 6. Model routing | Provider choice, per-provider model settings, streaming, opt-in fallback, and direct xAI, DeepSeek, Mistral and Groq endpoints are implemented. Second opinion asks every configured provider independently and keeps each label and failure visible. Capability-based task assignment still needs more work. |
| 7. Chat and quality | Saved and temporary chats, answer depth, reasoning options, streaming, stop, regeneration, safe Markdown, and context budgets are present. Answer quality varies by provider. |
| 8. Integrated search | Local search and online lookup are present. Research can collect and label up to three public source excerpts. A deep-task research step can feed those sources to a specialist. Credibility evaluation, broader source limits, and editable reports are open. |
| 9. Computer interaction | Permission-gated Windows actions, local files, and confirmed screenshots are supported. Approved-tab and accessibility-based interaction are open. |
| 10. Proactive context | Tasks, calendar, conversations, and local reminders supply context. Consent-scoped active-window or tab context is open. |
| 11. Software development | Code and file guidance are available through chat, and a deep task can assign a bounded engineering step with honest testing instructions. A scoped coding workspace, controlled execution, test integration, and verified project resumption remain open. |
| 12. Creative studio | Chat drafts text and can inspect supported documents. Editable presentation and asset generation are open. |
| 13. Learning | General tutoring is available through chat. Learning plans with tracked lessons and exercises are open. |
| 14. Multimodal intelligence | Local speech and document extraction are supported. File analysis depends on the format and OCR setup. Image conversation, richer multimodal input, and vision-assisted computer actions are open. |
| 15. Memory | Local facts, saved conversations, summaries, and memory controls are implemented. Semantic retrieval and more granular retention settings are open. |
| 16. Workspaces | Separate profiles and named conversations with project context are implemented. Deep-task checkpoints are stored per conversation. Workspace-scoped files and a general persistent project board remain open. |
| 17. Productivity | Tasks, calendar, files, notes, read-only mail, mail drafts, and local search are implemented. Live mail integration and real files should be checked on the target PC. |
| 18. Signature voice | SAPI and optional Piper are working paths in the source. A low, unhurried "Signature" tone preset is now the default speech style. The private reference archive was located on the owner's desktop but was not opened, uploaded or used, so cloning and approving an original licensed signature voice remain open. |
| 19. Voice Studio | Voice selection, previews, pace, tone, microphone, and device controls are available. Original voice design, private reference management, and a versioned voice-pack format are open. |
| 20. Voice conversation | Local transcription, wake detection, push-to-talk, stop, and a bounded follow-up loop are implemented. Natural interruption and real room/audio latency require hardware checks. |
| 21. Routines | A persistent daily or weekday briefing runs in the active profile, with local counts, pause, removal, manual preview, and an activity record. Additional triggers and user-defined actions are open. |
| 22. Permissions | Strict confirmation, sensitive-action gates, network modes, local data, and audit history are present. Long-running deep-task jobs are resumable, but revocable, narrowly scoped permissions for background work remain open. |
| 23. Security and privacy | Public page fetches verify the destination at every hop. The app has restricted file roots, Windows DPAPI, safe rendering, and redacted diagnostics. The release checks cover known dependency advisories. |
| 24. Interface | Themes, searchable Settings, Activity, accessible field names, onboarding, keyboard shortcuts, and floating assistance are implemented. Wider accessibility and hardware coverage remain open. |
| 25. Laptop compatibility | The app can use local Windows speech, and heavier model assets are optional. CPU, memory, accessibility, and sound performance still need a clean Windows laptop matrix. |
| 26. Distribution | PyInstaller and Inno Setup recipes, portable profiles, pinned runtime dependencies, checksum packaging, and executable smoke checks are present. Signing and native Windows acceptance are separate release gates. |
| 27. Extensibility | The tool registry, model adapters, and voice interfaces provide extension points. A supported plugin API and its permission model are open. |
| 28. Quality assurance | Regression coverage spans routing, storage, UI, speech controls, fetching, scheduling, deep tasks, cross-provider comparison, and packaging. The status document separates automated evidence from live and hardware checks. |
| 29. Acceptance scenarios | Provider fallback, task and calendar persistence, offline gating, mock research, second opinions, mission interruption and repair, and executable checks have repeatable coverage. Custom voice, sustained multi-project workspaces, and full creative workflows are open. |
| 30. Priorities and roadmap | An approved signature voice, distribution verification, and narrowly scoped project workspaces are the immediate priorities. See the plan and current status. |
| 31. Workflow | Reconstructed source and new work have separate Git checkpoints. The status document records tested behavior and unresolved dependencies. |
| 32. Non-negotiable requirements | Private data stays out of packaging, impactful actions retain explicit permissions, and build evidence is recorded separately. Live provider use requires the owner's credentials and the chosen provider settings. |
| 33. Final experience | 1.1 is a concrete desktop assistant with deep-task coordination, cross-provider comparison, improved retrieval, distribution, and routine support. The full multimodal personal agent remains a development objective. |

## Chat-first development checkpoint

The desktop now opens in chat with a minimal sidebar, searchable projects,
composer tools, provider and reasoning controls, and an optional mascot.
The calculator answers basic arithmetic without a provider. Simple scheduling
requests open a date and time form in the conversation and save to the local
calendar on explicit confirmation. Project instructions are stored with the
conversation, and unsent text and attachments follow their own conversation
while the application is open.

Deep tasks now coordinate bounded specialist agents, checkpoint every completed
step, verify the combined result and repair concrete findings once. Direct xAI,
DeepSeek, Mistral and Groq endpoints and a side-by-side second opinion are
available. A scoped coding workspace with controlled execution, broader agent
tools, capability-based routing, and an approved signature voice remain open.
The Windows audio paths need real-device testing. See
[development status](V1.1-STATUS.md) for verification and handoff details.

## Reviewed drafting and editable artifacts

Snugger can plan, draft and review a written deliverable using up to three
model passes. The request and completed passes are checkpointed per saved
conversation. A temporary chat keeps them in memory. These passes use a
tool-free context containing the request and prior passes. They can review
written work without claiming an external check took place.

The artifact panel supports local editing and previews for Markdown and CSV.
It exports editable Word, PowerPoint and Excel files alongside plain text and
code source. Large-window split view and compact-window editing are available.
Automated workspace execution, arbitrary job graphs, live document editing with
external applications, and visual chart authoring remain open.

## Offline math

The chat calculator now expands, differentiates, and integrates polynomials
in one variable with exact rational arithmetic. Descriptive statistics
support explicit lists of numbers and separate sample and population
definitions. Polynomial graphing runs locally with editable bounds and
PNG export. General symbolic algebra, non-polynomial calculus, statistics
over attached datasets, and equations rendered as typeset math remain open.

## Website projects

The planner defines a file manifest and testable acceptance checks. The
builder generates the files, and a separate reviewer checks the result. Auto
routing can choose a different connected provider for review. Local structural
or acceptance failures go back to the builder before model review. A run can
make one repair, and saved checkpoints allow continuation after interruption.

The first project format is a standalone static website. Users can inspect
individual files in the editor and export the accepted bundle with checksums.
Runtime browser tests, repository-aware projects, website-specific parallel
specialist work, and general execution environments remain open.

## Deep tasks and second opinions

**+ → Deep task (multi-agent)** plans one goal as up to six dependency-aware
steps. The planner, specialists, verifier and final editor run without tool
declarations. A research specialist may use the existing public-web reader, and
its report is passed onward as untrusted content. Independent ready steps run
two at a time. The verifier sees the plan and actual results, can report at most
six concrete issues, and triggers one repair pass that also reruns dependent
steps. The final answer names unresolved findings instead of presenting them as
fixed.

Mission state is stored in SQLite schema version 7 with an optimistic revision.
Every completed step, feedback, repair count, verification result and final
answer is saved. A provider error or stop pauses the job; **Resume deep task**
continues from the saved checkpoint without rerunning completed steps. A saved
Markdown report lists the final answer, each step's status and the verification
findings. Deleting the conversation removes its jobs and artifacts.

Budgets are per run: six tasks and 24 model calls by default, with a hard cap of
ten tasks and 40 calls, and both are adjustable in Settings. The engine cannot
run code, browse arbitrary pages, send mail or change the computer. **Second
opinion:** asks every configured provider the same written question with no
tools or history, and presents each labelled answer; failures and cancellation
stay visible and no consensus is invented.

The new paths are covered by mocked tests, including dependency order, parallel
execution, interruption and resume, cycle rejection, verification and repair,
failed research honesty, artifact creation, cascade deletion, provider
cancellation and the two-provider requirement. Live collaboration across hosted
providers, long autonomous projects, and agent access to scoped project tools
remain open and were not claimed as tested.

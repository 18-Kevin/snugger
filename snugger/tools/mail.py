"""Mail tools: read, summarize, draft, and send only with permission."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from ..mailbox import MailError, fetch_inbox, send_message
from ..mailtasks import extract_task_candidates
from ..paths import DRAFT_DIR
from ..safety import Risk, SafetyError, resolve_read_path
from ..timeparse import human_when
from .base import ToolContext, ToolError, tool


def _describe_email(args: dict) -> str:
    """The full outgoing message, never a shortened preview."""
    to = str(args.get("to", "")).strip() or "(no recipient)"
    subject = str(args.get("subject", "")).strip() or "(no subject)"
    body = str(args.get("body", ""))
    attachments = [
        str(item) for item in (args.get("attachments") or []) if str(item).strip()
    ]
    lines = [
        f"To: {to}",
        f"Subject: {subject}",
        "Attachments: " + (", ".join(attachments) if attachments else "none"),
        "",
        "Message:",
        body,
        "",
        "This sends immediately. It cannot be unsent.",
    ]
    return "\n".join(lines)


def _format(messages) -> str:
    if not messages:
        return "The inbox is empty."
    lines = []
    for message in messages:
        when = human_when(message.received_at)
        lines.append(
            f"• {message.subject}\n  From {message.sender} · {when}\n  {message.snippet}"
        )
    return "\n\n".join(lines)


@tool(
    "check_email",
    "Read the latest messages from the configured inbox. This is read-only and "
    "does not mark anything as read.",
    {
        "type": "object",
        "properties": {
            "limit": {"type": "integer", "description": "How many messages, default 8."},
            "unread_only": {"type": "boolean"},
        },
        "required": [],
    },
    category="mail",
    untrusted_output=True,
)
def check_email(args: dict, ctx: ToolContext) -> str:
    limit = max(1, min(20, int(args.get("limit", 8) or 8)))
    try:
        messages = fetch_inbox(
            ctx.config, limit=limit, unread_only=bool(args.get("unread_only", False))
        )
    except MailError as exc:
        return str(exc)
    for message in messages:
        ctx.store.upsert_mail(
            str(ctx.config.get("email_folder", "INBOX")),
            message.uid,
            message.sender,
            message.subject,
            message.received_at,
            message.snippet,
            message.body[:12000],
            attachments=message.attachments,
        )
    ctx.refresh("mail")
    if not messages:
        return "No messages matched that."
    return f"Latest {len(messages)} message(s):\n\n" + _format(messages)


@tool(
    "summarize_inbox",
    "Read the latest messages in full so they can be summarized. Use this when the "
    "person asks what is important in their inbox.",
    {
        "type": "object",
        "properties": {"limit": {"type": "integer"}},
        "required": [],
    },
    category="mail",
    untrusted_output=True,
)
def summarize_inbox(args: dict, ctx: ToolContext) -> str:
    limit = max(1, min(10, int(args.get("limit", 6) or 6)))
    try:
        messages = fetch_inbox(ctx.config, limit=limit)
    except MailError as exc:
        return str(exc)
    for message in messages:
        ctx.store.upsert_mail(
            str(ctx.config.get("email_folder", "INBOX")),
            message.uid,
            message.sender,
            message.subject,
            message.received_at,
            message.snippet,
            message.body[:12000],
            attachments=message.attachments,
        )
    ctx.refresh("mail")
    if not messages:
        return "The inbox is empty."
    blocks = []
    for message in messages:
        body = message.body[:3500]
        blocks.append(
            f"From: {message.sender}\nSubject: {message.subject}\n"
            f"Received: {message.received_at}\n\n{body}"
        )
    return "\n\n---\n\n".join(blocks)


@tool(
    "search_email",
    "Search the locally cached email by sender, subject or body. Read-only.",
    {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer"},
        },
        "required": ["query"],
    },
    category="mail",
    untrusted_output=True,
)
def search_email(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "What should I look for in the cached mail?"
    limit = max(1, min(30, int(args.get("limit", 10) or 10)))
    rows = ctx.store.search_mail(query, limit)
    if not rows:
        return (
            f"No cached mail matches {query!r}. Use check_email first to fetch the "
            "latest messages, then search again."
        )
    return "\n\n".join(
        f"• #{row['id']} {row.get('subject') or '(no subject)'}\n"
        f"  From {row.get('sender') or 'unknown'} · "
        f"{human_when(row.get('received_at'))}\n  {row.get('snippet') or ''}"
        for row in rows
    )


@tool(
    "read_email",
    "Read one cached email in full, including attachment names, by its number or "
    "words from the subject or sender.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    category="mail",
    untrusted_output=True,
)
def read_email(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which email should I read?"
    if query.lstrip("#").isdigit() and ctx.store.get_mail(int(query.lstrip("#"))):
        row = ctx.store.get_mail(int(query.lstrip("#")))
    else:
        rows = ctx.store.search_mail(query, 5)
        if len(rows) > 1:
            listing = "\n".join(
                f"#{row['id']} {row.get('subject') or '(no subject)'} — "
                f"{row.get('sender') or ''}"
                for row in rows
            )
            return f"Which one?\n{listing}"
        row = rows[0] if rows else None
    if not row:
        return f"No cached email matches {query!r}. Check the inbox first."
    attachments = ctx.store.mail_attachments(int(row["id"]))
    names = ", ".join(
        f"{item.get('filename')} ({int(item.get('size', 0) or 0) // 1024} KB)"
        for item in attachments
    )
    return (
        f"From: {row.get('sender') or 'unknown'}\n"
        f"Subject: {row.get('subject') or '(no subject)'}\n"
        f"Received: {row.get('received_at') or ''}\n"
        f"Attachments: {names or 'none'}\n\n"
        f"{row.get('body') or row.get('snippet') or ''}"
    )


@tool(
    "read_email_thread",
    "Read every cached message in an email thread, oldest first, by a subject or "
    "sender phrase. Read-only.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
        "required": ["query"],
    },
    category="mail",
    untrusted_output=True,
)
def read_email_thread(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which conversation should I read?"
    matches = ctx.store.search_mail(query, 20)
    if not matches:
        return f"No cached email matches {query!r}."
    key = ctx.store.mail_thread_key(str(matches[0].get("subject") or ""))
    rows = ctx.store.thread_messages(key)
    limit = max(1, min(20, int(args.get("limit", 10) or 10)))
    blocks = []
    for row in rows[-limit:]:
        blocks.append(
            f"From: {row.get('sender') or 'unknown'}\n"
            f"Subject: {row.get('subject') or '(no subject)'}\n"
            f"Received: {row.get('received_at') or ''}\n\n"
            f"{str(row.get('body') or row.get('snippet') or '')[:5000]}"
        )
    return "\n\n---\n\n".join(blocks)


@tool(
    "find_email_tasks",
    "Suggest possible tasks or deadlines from one cached email. This only lists "
    "suggestions; it never creates tasks or changes mail.",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
    category="mail",
    untrusted_output=True,
)
def find_email_tasks(args: dict, ctx: ToolContext) -> str:
    query = str(args.get("query", "")).strip()
    if not query:
        return "Which email should I look through for tasks?"
    if query.lstrip("#").isdigit():
        row = ctx.store.get_mail(int(query.lstrip("#")))
    else:
        matches = ctx.store.search_mail(query, 5)
        row = matches[0] if len(matches) == 1 else None
        if len(matches) > 1:
            listing = "\n".join(
                f"#{item['id']} {item.get('subject') or '(no subject)'}"
                for item in matches
            )
            return f"Which one?\n{listing}"
    if not row:
        return f"No cached email matches {query!r}."
    suggestions = extract_task_candidates(
        subject=str(row.get("subject") or ""),
        body=str(row.get("body") or row.get("snippet") or ""),
    )
    if not suggestions:
        return "No clear action lines were found. The message may just be information."
    return (
        f"Possible tasks from “{row.get('subject') or '(no subject)'}”:\n\n"
        + "\n".join(f"• {item}" for item in suggestions)
        + "\n\nThese are suggestions only. Nothing was added."
    )


@tool(
    "draft_email",
    "Write an email draft and save it locally. This never sends anything.",
    {
        "type": "object",
        "properties": {
            "to": {"type": "string"},
            "subject": {"type": "string"},
            "body": {"type": "string"},
        },
        "required": ["to", "subject", "body"],
    },
    category="mail",
    repeatable=False,
)
def draft_email(args: dict, ctx: ToolContext) -> str:
    to = str(args.get("to", "")).strip()
    subject = str(args.get("subject", "")).strip() or "(no subject)"
    body = str(args.get("body", "")).strip()
    if not to:
        return "Who is the draft for?"
    draft_id = ctx.store.add_draft(to, subject, body)
    safe = re.sub(r'[<>:"/\\|?*]+', "-", subject)[:60].strip() or "draft"
    stamp = datetime.now().strftime("%Y-%m-%d %H-%M")
    path = DRAFT_DIR / f"{stamp} {safe}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"To: {to}\nSubject: {subject}\n\n{body}\n", encoding="utf-8")
    return f"Draft #{draft_id} saved to {path}. Nothing was sent."


@tool(
    "send_email",
    "Send an email. This requires the person's explicit confirmation and the "
    "email permission switched on in Settings.",
    {
        "type": "object",
        "properties": {
            "to": {"type": "string"},
            "subject": {"type": "string"},
            "body": {"type": "string"},
            "attachments": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Optional full paths to files in an allowed folder.",
            },
        },
        "required": ["to", "subject", "body"],
    },
    risk=Risk.ASK,
    category="mail",
    action_label="send this email",
    confirm_detail=_describe_email,
    repeatable=False,
)
def send_email(args: dict, ctx: ToolContext) -> str:
    attachments: list[str] = []
    for raw in args.get("attachments") or []:
        text = str(raw or "").strip()
        if not text:
            continue
        try:
            path = resolve_read_path(text)
        except SafetyError as exc:
            raise ToolError(f"I cannot attach {text}: {exc}") from exc
        if not path.exists() or not path.is_file():
            raise ToolError(f"The attachment does not exist: {path}")
        attachments.append(str(path))
    try:
        return send_message(
            ctx.config,
            str(args.get("to", "")),
            str(args.get("subject", "")),
            str(args.get("body", "")),
            attachments=attachments,
        )
    except MailError as exc:
        raise ToolError(str(exc)) from exc


@tool(
    "list_drafts",
    "List saved email drafts.",
    {"type": "object", "properties": {}, "required": []},
    category="mail",
)
def list_drafts(args: dict, ctx: ToolContext) -> str:
    drafts = ctx.store.list_drafts()
    if not drafts:
        return "No drafts saved."
    return "\n".join(
        f"• #{d['id']} To {d['recipient']} — {d['subject']} ({d['created_at'][:10]})"
        for d in drafts
    )

"""Mail tools: read, summarize, draft, and send only with permission."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from ..mailbox import MailError, fetch_inbox, send_message
from ..paths import DRAFT_DIR
from ..safety import Risk
from ..timeparse import human_when
from .base import ToolContext, tool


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
        },
        "required": ["to", "subject", "body"],
    },
    risk=Risk.ASK,
    category="mail",
    action_label="send this email",
)
def send_email(args: dict, ctx: ToolContext) -> str:
    try:
        return send_message(
            ctx.config,
            str(args.get("to", "")),
            str(args.get("subject", "")),
            str(args.get("body", "")),
        )
    except MailError as exc:
        return str(exc)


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

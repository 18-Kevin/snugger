"""Read-only IMAP and explicit SMTP for the mail tools.

Reading uses BODY.PEEK and a read-only mailbox, so opening Snugger does not
change the read state on the server. Nothing is uploaded; the only network
traffic is the IMAP/SMTP connection to the provider the person configured.
"""

from __future__ import annotations

import email
import imaplib
import mimetypes
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass, field
from datetime import datetime
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from .network import NetworkPolicyError, check_online_feature


class MailError(RuntimeError):
    pass


@dataclass
class MailMessage:
    uid: str
    sender: str
    subject: str
    received_at: str
    snippet: str
    body: str
    attachments: list[dict[str, Any]] = field(default_factory=list)


def _attachment_parts(
    message: email.message.Message,
) -> list[tuple[str, str, bytes]]:
    rows: list[tuple[str, str, bytes]] = []
    for part in message.walk():
        disposition = str(part.get("Content-Disposition") or "")
        filename = _decode(part.get_filename())
        if not filename and "attachment" not in disposition.lower():
            continue
        if not filename:
            filename = "attachment"
        payload = part.get_payload(decode=True)
        rows.append(
            (
                filename,
                part.get_content_type(),
                payload if isinstance(payload, bytes) else b"",
            )
        )
    return rows


def _attachments(message: email.message.Message) -> list[dict[str, Any]]:
    return [
        {
            "filename": filename,
            "content_type": content_type,
            "size": len(payload),
        }
        for filename, content_type, payload in _attachment_parts(message)
    ]


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return str(value)


def _plain_text(message: email.message.Message) -> str:
    plain: list[str] = []
    html: list[str] = []
    if message.is_multipart():
        for part in message.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition") or "")
            if "attachment" in disposition.lower():
                continue
            if content_type not in {"text/plain", "text/html"}:
                continue
            payload = part.get_payload(decode=True)
            if not isinstance(payload, bytes):
                continue
            charset = part.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset, errors="replace")
            except LookupError:
                text = payload.decode("utf-8", errors="replace")
            (plain if content_type == "text/plain" else html).append(text)
    else:
        payload = message.get_payload(decode=True)
        if isinstance(payload, bytes):
            charset = message.get_content_charset() or "utf-8"
            text = payload.decode(charset, errors="replace")
            (html if message.get_content_type() == "text/html" else plain).append(text)

    text = "\n".join(plain).strip()
    if not text and html:
        try:
            from bs4 import BeautifulSoup

            text = BeautifulSoup("\n".join(html), "html.parser").get_text("\n")
        except Exception:
            text = re.sub(r"<[^>]+>", " ", "\n".join(html))
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_date(value: str | None) -> str:
    if not value:
        return datetime.now().replace(microsecond=0).isoformat()
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed.replace(microsecond=0).isoformat()
    except Exception:
        return datetime.now().replace(microsecond=0).isoformat()


def _credentials(config: Any) -> tuple[str, str, str, int, str]:
    address = str(config.get("email_address", "")).strip()
    password = config.secret("email_password").strip()
    host = str(config.get("email_host", "imap.gmail.com")).strip()
    port = int(config.get("email_port", 993) or 993)
    folder = str(config.get("email_folder", "INBOX") or "INBOX")
    if not address or not password:
        raise MailError(
            "Mail is not connected yet. Add your address and app password in "
            "Settings → Email."
        )
    return address, password, host, port, folder


def fetch_inbox(config: Any, limit: int = 8, unread_only: bool = False) -> list[MailMessage]:
    try:
        check_online_feature(config, "Mail")
    except NetworkPolicyError as exc:
        raise MailError(str(exc)) from exc
    address, password, host, port, folder = _credentials(config)
    limit = max(1, min(20, int(limit)))
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL(
            host, port, timeout=25, ssl_context=ssl.create_default_context()
        )
        client.login(address, password)
        status, _ = client.select(f'"{folder}"', readonly=True)
        if status != "OK":
            raise MailError(f"I could not open the {folder} folder.")
        status, data = client.search(None, "UNSEEN" if unread_only else "ALL")
        if status != "OK" or not data or not data[0]:
            return []
        uids = data[0].split()[-limit:]
        messages: list[MailMessage] = []
        for uid in reversed(uids):
            status, parts = client.fetch(uid, "(BODY.PEEK[])")
            if status != "OK":
                continue
            raw = None
            for item in parts:
                if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                    raw = item[1]
                    break
            if not raw:
                continue
            message = email.message_from_bytes(raw)
            body = _plain_text(message)
            snippet = " ".join(body.split())[:240]
            messages.append(
                MailMessage(
                    uid=uid.decode("ascii", errors="ignore"),
                    sender=_decode(message.get("From")),
                    subject=_decode(message.get("Subject")) or "(no subject)",
                    received_at=_parse_date(message.get("Date")),
                    snippet=snippet,
                    body=body,
                    attachments=_attachments(message),
                )
            )
        return messages
    except imaplib.IMAP4.error as exc:
        text = str(exc).lower()
        if "auth" in text or "login" in text or "invalid credentials" in text:
            raise MailError(
                "The mail server rejected the login. Gmail and Outlook need an "
                "app password, not your normal account password. Check Settings → Email."
            ) from exc
        raise MailError(f"The mail server said: {exc}") from exc
    except (socket.gaierror, TimeoutError, OSError, ssl.SSLError) as exc:
        raise MailError(f"Could not reach the mail server: {exc}") from exc
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass


def fetch_attachment(
    config: Any,
    uid: str,
    index: int,
    folder: str | None = None,
) -> tuple[str, str, bytes]:
    """Download one attachment on demand, never as part of a normal check."""
    try:
        check_online_feature(config, "Mail")
    except NetworkPolicyError as exc:
        raise MailError(str(exc)) from exc
    address, password, host, port, default_folder = _credentials(config)
    folder = folder or default_folder
    client: imaplib.IMAP4_SSL | None = None
    try:
        client = imaplib.IMAP4_SSL(
            host, port, timeout=25, ssl_context=ssl.create_default_context()
        )
        client.login(address, password)
        status, _ = client.select(f'"{folder}"', readonly=True)
        if status != "OK":
            raise MailError(f"I could not open the {folder} folder.")
        status, parts = client.fetch(str(uid).encode("ascii"), "(BODY.PEEK[])")
        if status != "OK":
            raise MailError("That message could not be read from the server.")
        raw = None
        for item in parts:
            if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                raw = item[1]
                break
        if not raw:
            raise MailError("That message could not be read from the server.")
        message = email.message_from_bytes(raw)
        attachments = _attachment_parts(message)
        if not 0 <= int(index) < len(attachments):
            raise MailError("That attachment is no longer on the message.")
        filename, content_type, payload = attachments[int(index)]
        return filename, content_type, payload
    except imaplib.IMAP4.error as exc:
        raise MailError(f"The mail server said: {exc}") from exc
    except (socket.gaierror, TimeoutError, OSError, ssl.SSLError) as exc:
        raise MailError(f"Could not reach the mail server: {exc}") from exc
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass


def test_connection(config: Any) -> tuple[bool, str]:
    try:
        messages = fetch_inbox(config, limit=1)
    except MailError as exc:
        return False, str(exc)
    except Exception as exc:
        return False, f"Unexpected mail error: {exc}"
    if messages:
        return True, f"Connected. Latest message: {messages[0].subject}"
    return True, "Connected. The inbox is empty."


def send_message(
    config: Any,
    to: str,
    subject: str,
    body: str,
    attachments: list[str] | None = None,
) -> str:
    try:
        check_online_feature(config, "Mail")
    except NetworkPolicyError as exc:
        raise MailError(str(exc)) from exc
    address = str(config.get("email_address", "")).strip()
    password = (
        config.secret("smtp_password").strip()
        or config.secret("email_password").strip()
    )
    if not address or not password:
        raise MailError(
            "Sending needs your mail address and app password in Settings → Email."
        )
    recipient = [part.strip() for part in re.split(r"[,;]", to) if part.strip()]
    if not recipient:
        raise MailError("There is no recipient address.")
    message = EmailMessage()
    message["From"] = address
    message["To"] = ", ".join(recipient)
    message["Subject"] = subject.strip() or "(no subject)"
    message.set_content(body)

    total_attachment_bytes = 0
    for raw_path in attachments or []:
        path = Path(raw_path)
        if not path.exists() or not path.is_file():
            raise MailError(f"The attachment does not exist: {path}")
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise MailError(f"Could not read the attachment {path.name}: {exc}") from exc
        total_attachment_bytes += size
        if total_attachment_bytes > 20 * 1024 * 1024:
            raise MailError(
                "The attachments are larger than 20 MB. Send fewer or smaller files."
            )
        guessed = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        maintype, _, subtype = guessed.partition("/")
        if not subtype:
            maintype, subtype = "application", "octet-stream"
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise MailError(f"Could not read the attachment {path.name}: {exc}") from exc
        message.add_attachment(
            data,
            maintype=maintype,
            subtype=subtype,
            filename=path.name,
        )

    host = str(config.get("smtp_host", "smtp.gmail.com")).strip()
    port = int(config.get("smtp_port", 587) or 587)
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=30, context=ssl.create_default_context()) as smtp:
                smtp.login(address, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=30) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
                smtp.login(address, password)
                smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError(
            "The outgoing server rejected the login. Use an app password in "
            "Settings → Email."
        ) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"The message did not send: {exc}") from exc
    return f"Sent to {', '.join(recipient)}."

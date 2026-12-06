"""Optional phone call through Twilio. Off until the person adds credentials."""

from __future__ import annotations

from datetime import datetime
from xml.sax.saxutils import escape

import requests

from ..network import NetworkPolicyError, check_online_feature
from ..safety import Risk
from .base import ToolContext, ToolError, tool


@tool(
    "call_me",
    "Call the person's phone with a short spoken message. Requires Twilio settings "
    "in Settings → Phone. Always confirms first.",
    {
        "type": "object",
        "properties": {
            "message": {
                "type": "string",
                "description": "What Snugger should say when the call connects.",
            }
        },
        "required": [],
    },
    risk=Risk.ASK,
    category="phone",
    action_label="place a phone call",
    repeatable=False,
)
def call_me(args: dict, ctx: ToolContext) -> str:
    try:
        check_online_feature(ctx.config, "Phone calls")
    except NetworkPolicyError as exc:
        raise ToolError(str(exc)) from exc
    sid = ctx.config.secret("twilio_account_sid")
    token = ctx.config.secret("twilio_auth_token")
    from_number = ctx.config.secret("twilio_number")
    to_number = ctx.config.secret("phone_number")
    if not all((sid, token, from_number, to_number)):
        return (
            "Phone calls need Twilio. Add the account SID, auth token, Twilio "
            "number and your phone number in Settings → Phone."
        )
    message = str(args.get("message", "")).strip()
    if not message:
        now = datetime.now().strftime("%I:%M %p").lstrip("0")
        message = f"This is Snugger calling at {now}. Everything on your laptop is in order."
    twiml = f"<Response><Say voice=\"Polly.Joanna\">{escape(message)}</Say></Response>"
    try:
        response = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
            auth=(sid, token),
            data={
                "To": to_number,
                "From": from_number,
                "Twiml": twiml,
            },
            timeout=30,
        )
        if response.status_code >= 400:
            try:
                detail = response.json().get("message", response.text[:200])
            except Exception:
                detail = response.text[:200]
            raise ToolError(f"Twilio refused the call: {detail}")
        return f"Calling {to_number} now."
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(f"The call did not go through: {exc}") from exc

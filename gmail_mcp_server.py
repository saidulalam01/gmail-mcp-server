"""Gmail MCP Server.

Provides tools to search, read, label, archive, draft, and send emails
via the Gmail API, exposed as MCP tools for any compatible client.
"""

import base64
import glob as _glob
import json
import os
import sys
from email.mime.text import MIMEText

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from mcp.server.fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

TOKEN_FILE = os.path.join(PROJECT_DIR, "token.json")

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.labels",
]


def _find_credentials_file() -> str:
    """Locate the OAuth client secret JSON file.

    Priority:
      1. GMAIL_CREDENTIALS_FILE environment variable
      2. Any client_secret_*.json file in the project directory
    """
    env_path = os.getenv("GMAIL_CREDENTIALS_FILE")
    if env_path:
        return env_path
    matches = _glob.glob(os.path.join(PROJECT_DIR, "client_secret_*.json"))
    if matches:
        return matches[0]
    raise FileNotFoundError(
        "No OAuth credentials found. Either set GMAIL_CREDENTIALS_FILE or place "
        "a client_secret_*.json file in the project directory. "
        "See README.md Step 4 for setup instructions."
    )


# ---------------------------------------------------------------------------
# OAuth helpers
# ---------------------------------------------------------------------------

_service = None


def get_gmail_service():
    """Authenticate and return a Gmail API service instance."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            credentials_file = _find_credentials_file()
            flow = InstalledAppFlow.from_client_secrets_file(credentials_file, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def _get_service():
    """Lazy singleton for the Gmail service."""
    global _service
    if _service is None:
        _service = get_gmail_service()
    return _service


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _get_header(headers: list, name: str) -> str:
    """Extract a header value from a Gmail message headers list."""
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _parse_body(payload: dict) -> str:
    """Recursively extract text/plain (preferred) or text/html from MIME parts."""
    mime_type = payload.get("mimeType", "")

    # Simple single-part message
    if mime_type == "text/plain" and "body" in payload and payload["body"].get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode(
            "utf-8", errors="replace"
        )

    # Multipart — recurse into parts
    parts = payload.get("parts", [])
    plain_text = ""
    html_text = ""
    for part in parts:
        part_mime = part.get("mimeType", "")
        if part_mime == "text/plain" and part.get("body", {}).get("data"):
            plain_text += base64.urlsafe_b64decode(part["body"]["data"]).decode(
                "utf-8", errors="replace"
            )
        elif part_mime == "text/html" and part.get("body", {}).get("data"):
            html_text += base64.urlsafe_b64decode(part["body"]["data"]).decode(
                "utf-8", errors="replace"
            )
        elif part_mime.startswith("multipart/"):
            nested = _parse_body(part)
            if nested:
                plain_text += nested

    return plain_text if plain_text else html_text


def _build_mime(
    to: str,
    subject: str,
    body_text: str,
    cc: str = "",
    bcc: str = "",
    in_reply_to: str = "",
    references: str = "",
) -> str:
    """Build a MIME message and return base64url-encoded raw string."""
    msg = MIMEText(body_text)
    msg["to"] = to
    msg["subject"] = subject
    if cc:
        msg["cc"] = cc
    if bcc:
        msg["bcc"] = bcc
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = references or in_reply_to
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------

mcp_server = FastMCP("Gmail")


# ---- Search & Read --------------------------------------------------------


@mcp_server.tool()
def search_emails(query: str, max_results: int = 10) -> str:
    """Search emails using Gmail query syntax.

    Examples: 'from:user@example.com', 'subject:meeting', 'is:unread',
    'newer_than:2d', 'has:attachment'.
    Returns id, subject, from, date, and snippet for each match.
    """
    try:
        service = _get_service()
        resp = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=max_results)
            .execute()
        )
        messages = resp.get("messages", [])
        if not messages:
            return "No emails found matching the query."

        results = []
        for m in messages:
            msg = (
                service.users()
                .messages()
                .get(
                    userId="me",
                    id=m["id"],
                    format="metadata",
                    metadataHeaders=["Subject", "From", "Date"],
                )
                .execute()
            )
            headers = msg.get("payload", {}).get("headers", [])
            results.append(
                {
                    "id": m["id"],
                    "thread_id": msg.get("threadId", ""),
                    "subject": _get_header(headers, "Subject"),
                    "from": _get_header(headers, "From"),
                    "date": _get_header(headers, "Date"),
                    "snippet": msg.get("snippet", ""),
                    "labels": msg.get("labelIds", []),
                }
            )
        return json.dumps(results, indent=2)
    except Exception as e:
        return f"Error searching emails: {e}"


@mcp_server.tool()
def read_email(message_id: str) -> str:
    """Read the full content of an email by its message ID.

    Returns subject, from, to, date, body text, and labels.
    """
    try:
        service = _get_service()
        msg = (
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
        headers = msg.get("payload", {}).get("headers", [])
        body = _parse_body(msg.get("payload", {}))
        # Truncate very long bodies
        if len(body) > 50000:
            body = (
                body[:50000]
                + "\n\n... [truncated — email body exceeded 50,000 characters]"
            )
        return json.dumps(
            {
                "id": msg["id"],
                "thread_id": msg.get("threadId", ""),
                "subject": _get_header(headers, "Subject"),
                "from": _get_header(headers, "From"),
                "to": _get_header(headers, "To"),
                "cc": _get_header(headers, "Cc"),
                "date": _get_header(headers, "Date"),
                "labels": msg.get("labelIds", []),
                "body": body,
            },
            indent=2,
        )
    except Exception as e:
        return f"Error reading email: {e}"


# ---- Labels ---------------------------------------------------------------


@mcp_server.tool()
def list_labels() -> str:
    """List all Gmail labels with their IDs, names, and types."""
    try:
        service = _get_service()
        resp = service.users().labels().list(userId="me").execute()
        labels = resp.get("labels", [])
        results = [
            {"id": l["id"], "name": l["name"], "type": l.get("type", "")}
            for l in labels
        ]
        return json.dumps(results, indent=2)
    except Exception as e:
        return f"Error listing labels: {e}"


@mcp_server.tool()
def create_label(name: str) -> str:
    """Create a new Gmail label. Returns the created label's ID and name."""
    try:
        service = _get_service()
        label = (
            service.users()
            .labels()
            .create(
                userId="me",
                body={
                    "name": name,
                    "labelListVisibility": "labelShow",
                    "messageListVisibility": "show",
                },
            )
            .execute()
        )
        return json.dumps({"id": label["id"], "name": label["name"]}, indent=2)
    except Exception as e:
        return f"Error creating label: {e}"


@mcp_server.tool()
def apply_label(message_id: str, label_id: str) -> str:
    """Apply a label to an email. Use list_labels to find label IDs."""
    try:
        service = _get_service()
        service.users().messages().modify(
            userId="me", id=message_id, body={"addLabelIds": [label_id]}
        ).execute()
        return f"Label '{label_id}' applied to message '{message_id}'."
    except Exception as e:
        return f"Error applying label: {e}"


@mcp_server.tool()
def remove_label(message_id: str, label_id: str) -> str:
    """Remove a label from an email."""
    try:
        service = _get_service()
        service.users().messages().modify(
            userId="me", id=message_id, body={"removeLabelIds": [label_id]}
        ).execute()
        return f"Label '{label_id}' removed from message '{message_id}'."
    except Exception as e:
        return f"Error removing label: {e}"


# ---- Archive & Move -------------------------------------------------------


@mcp_server.tool()
def archive_email(message_id: str) -> str:
    """Archive an email by removing the INBOX label."""
    try:
        service = _get_service()
        service.users().messages().modify(
            userId="me", id=message_id, body={"removeLabelIds": ["INBOX"]}
        ).execute()
        return f"Email '{message_id}' archived."
    except Exception as e:
        return f"Error archiving email: {e}"


@mcp_server.tool()
def move_email(
    message_id: str,
    add_label_ids: list[str] | None = None,
    remove_label_ids: list[str] | None = None,
) -> str:
    """Move an email by adding/removing labels.

    Common label IDs: INBOX, SPAM, TRASH, STARRED, IMPORTANT.
    Use list_labels to find custom label IDs.
    """
    try:
        service = _get_service()
        body = {}
        if add_label_ids:
            body["addLabelIds"] = add_label_ids
        if remove_label_ids:
            body["removeLabelIds"] = remove_label_ids
        service.users().messages().modify(
            userId="me", id=message_id, body=body
        ).execute()
        return f"Email '{message_id}' moved. Added: {add_label_ids or []}, Removed: {remove_label_ids or []}."
    except Exception as e:
        return f"Error moving email: {e}"


# ---- Read/Unread ----------------------------------------------------------


@mcp_server.tool()
def mark_as_read(message_id: str) -> str:
    """Mark an email as read by removing the UNREAD label."""
    try:
        service = _get_service()
        service.users().messages().modify(
            userId="me", id=message_id, body={"removeLabelIds": ["UNREAD"]}
        ).execute()
        return f"Email '{message_id}' marked as read."
    except Exception as e:
        return f"Error marking as read: {e}"


@mcp_server.tool()
def mark_as_unread(message_id: str) -> str:
    """Mark an email as unread by adding the UNREAD label."""
    try:
        service = _get_service()
        service.users().messages().modify(
            userId="me", id=message_id, body={"addLabelIds": ["UNREAD"]}
        ).execute()
        return f"Email '{message_id}' marked as unread."
    except Exception as e:
        return f"Error marking as unread: {e}"


# ---- Drafts & Send --------------------------------------------------------


@mcp_server.tool()
def draft_reply(message_id: str, body_text: str) -> str:
    """Create a draft reply to an email. Preserves threading.

    Returns the draft ID.
    """
    try:
        service = _get_service()
        original = (
            service.users()
            .messages()
            .get(
                userId="me",
                id=message_id,
                format="metadata",
                metadataHeaders=["Subject", "From", "To", "Message-ID"],
            )
            .execute()
        )
        headers = original.get("payload", {}).get("headers", [])
        subject = _get_header(headers, "Subject")
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        reply_to = _get_header(headers, "From")
        original_msg_id = _get_header(headers, "Message-ID")
        thread_id = original.get("threadId", "")

        raw = _build_mime(
            to=reply_to,
            subject=subject,
            body_text=body_text,
            in_reply_to=original_msg_id,
            references=original_msg_id,
        )
        draft = (
            service.users()
            .drafts()
            .create(
                userId="me",
                body={"message": {"raw": raw, "threadId": thread_id}},
            )
            .execute()
        )
        return json.dumps(
            {
                "draft_id": draft["id"],
                "thread_id": thread_id,
                "to": reply_to,
                "subject": subject,
            },
            indent=2,
        )
    except Exception as e:
        return f"Error creating draft reply: {e}"


@mcp_server.tool()
def send_email(
    to: str, subject: str, body_text: str, cc: str = "", bcc: str = ""
) -> str:
    """Compose and send a new email. Returns the sent message ID."""
    try:
        service = _get_service()
        raw = _build_mime(to=to, subject=subject, body_text=body_text, cc=cc, bcc=bcc)
        sent = (
            service.users()
            .messages()
            .send(userId="me", body={"raw": raw})
            .execute()
        )
        return json.dumps(
            {
                "message_id": sent["id"],
                "thread_id": sent.get("threadId", ""),
                "to": to,
                "subject": subject,
            },
            indent=2,
        )
    except Exception as e:
        return f"Error sending email: {e}"


@mcp_server.tool()
def send_draft(draft_id: str) -> str:
    """Send an existing draft by its draft ID."""
    try:
        service = _get_service()
        sent = (
            service.users()
            .drafts()
            .send(userId="me", body={"id": draft_id})
            .execute()
        )
        return json.dumps(
            {"message_id": sent["id"], "thread_id": sent.get("threadId", "")},
            indent=2,
        )
    except Exception as e:
        return f"Error sending draft: {e}"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if "--auth" in sys.argv:
        service = get_gmail_service()
        profile = service.users().getProfile(userId="me").execute()
        print(f"Authenticated as: {profile['emailAddress']}")
        print(f"Token saved to: {TOKEN_FILE}")
    else:
        mcp_server.run()

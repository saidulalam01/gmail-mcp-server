"""Tests for internal helper functions.

These tests verify the pure logic (MIME building, header extraction, body parsing)
without hitting the Gmail API.
"""

import base64
import json
from email import message_from_bytes

import pytest

# Import helpers from the server module
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gmail_mcp_server import _get_header, _parse_body, _build_mime


# ---------------------------------------------------------------------------
# _get_header
# ---------------------------------------------------------------------------


class TestGetHeader:
    def test_finds_header_case_insensitive(self):
        headers = [
            {"name": "Subject", "value": "Hello World"},
            {"name": "From", "value": "alice@example.com"},
        ]
        assert _get_header(headers, "subject") == "Hello World"
        assert _get_header(headers, "SUBJECT") == "Hello World"
        assert _get_header(headers, "Subject") == "Hello World"

    def test_returns_empty_string_when_missing(self):
        headers = [{"name": "Subject", "value": "Test"}]
        assert _get_header(headers, "From") == ""

    def test_empty_headers_list(self):
        assert _get_header([], "Subject") == ""

    def test_first_match_wins(self):
        headers = [
            {"name": "Subject", "value": "First"},
            {"name": "Subject", "value": "Second"},
        ]
        assert _get_header(headers, "Subject") == "First"


# ---------------------------------------------------------------------------
# _parse_body
# ---------------------------------------------------------------------------


class TestParseBody:
    def test_plain_text_body(self):
        text = "Hello, this is a test email."
        encoded = base64.urlsafe_b64encode(text.encode()).decode()
        payload = {"mimeType": "text/plain", "body": {"data": encoded}}
        assert _parse_body(payload) == text

    def test_multipart_prefers_plain(self):
        plain = "Plain text version"
        html = "<p>HTML version</p>"
        payload = {
            "mimeType": "multipart/alternative",
            "parts": [
                {
                    "mimeType": "text/plain",
                    "body": {
                        "data": base64.urlsafe_b64encode(plain.encode()).decode()
                    },
                },
                {
                    "mimeType": "text/html",
                    "body": {
                        "data": base64.urlsafe_b64encode(html.encode()).decode()
                    },
                },
            ],
        }
        assert _parse_body(payload) == plain

    def test_html_fallback_when_no_plain(self):
        html = "<p>Only HTML</p>"
        payload = {
            "mimeType": "multipart/alternative",
            "parts": [
                {
                    "mimeType": "text/html",
                    "body": {
                        "data": base64.urlsafe_b64encode(html.encode()).decode()
                    },
                },
            ],
        }
        assert _parse_body(payload) == html

    def test_empty_payload(self):
        assert _parse_body({}) == ""

    def test_nested_multipart(self):
        text = "Nested plain text"
        payload = {
            "mimeType": "multipart/mixed",
            "parts": [
                {
                    "mimeType": "multipart/alternative",
                    "parts": [
                        {
                            "mimeType": "text/plain",
                            "body": {
                                "data": base64.urlsafe_b64encode(
                                    text.encode()
                                ).decode()
                            },
                        },
                    ],
                },
            ],
        }
        assert _parse_body(payload) == text

    def test_body_without_data(self):
        payload = {"mimeType": "text/plain", "body": {}}
        assert _parse_body(payload) == ""


# ---------------------------------------------------------------------------
# _build_mime
# ---------------------------------------------------------------------------


class TestBuildMime:
    def _decode_raw(self, raw: str) -> dict:
        """Decode a base64url raw message back into a case-insensitive headers dict and body."""
        msg_bytes = base64.urlsafe_b64decode(raw)
        msg = message_from_bytes(msg_bytes)
        # Normalize header keys to lowercase for reliable assertions
        headers = {k.lower(): v for k, v in msg.items()}
        return headers, msg.get_payload()

    def test_basic_email(self):
        raw = _build_mime(
            to="bob@example.com",
            subject="Test Subject",
            body_text="Hello Bob",
        )
        headers, body = self._decode_raw(raw)
        assert headers["to"] == "bob@example.com"
        assert headers["subject"] == "Test Subject"
        assert "Hello Bob" in body

    def test_cc_and_bcc(self):
        raw = _build_mime(
            to="bob@example.com",
            subject="Test",
            body_text="Hi",
            cc="carol@example.com",
            bcc="dave@example.com",
        )
        headers, _ = self._decode_raw(raw)
        assert headers["cc"] == "carol@example.com"
        assert headers["bcc"] == "dave@example.com"

    def test_no_cc_bcc_when_empty(self):
        raw = _build_mime(to="bob@example.com", subject="Test", body_text="Hi")
        headers, _ = self._decode_raw(raw)
        assert "cc" not in headers
        assert "bcc" not in headers

    def test_reply_headers(self):
        raw = _build_mime(
            to="bob@example.com",
            subject="Re: Original",
            body_text="Thanks",
            in_reply_to="<msg123@mail.gmail.com>",
            references="<msg123@mail.gmail.com>",
        )
        headers, _ = self._decode_raw(raw)
        assert headers["in-reply-to"] == "<msg123@mail.gmail.com>"
        assert headers["references"] == "<msg123@mail.gmail.com>"

    def test_reply_references_defaults_to_in_reply_to(self):
        raw = _build_mime(
            to="bob@example.com",
            subject="Re: Test",
            body_text="Ok",
            in_reply_to="<abc@mail.gmail.com>",
        )
        headers, _ = self._decode_raw(raw)
        assert headers["references"] == "<abc@mail.gmail.com>"

    def test_unicode_body(self):
        raw = _build_mime(
            to="bob@example.com",
            subject="Unicode",
            body_text="Hello! Emoji test",
        )
        # Should not raise
        headers, _ = self._decode_raw(raw)
        assert headers["subject"] == "Unicode"

    def test_returns_string(self):
        raw = _build_mime(to="a@b.com", subject="s", body_text="b")
        assert isinstance(raw, str)
        # Should be valid base64url
        base64.urlsafe_b64decode(raw)


# ---------------------------------------------------------------------------
# _find_credentials_file
# ---------------------------------------------------------------------------


class TestFindCredentialsFile:
    def test_raises_when_no_credentials(self, tmp_path, monkeypatch):
        from gmail_mcp_server import _find_credentials_file

        monkeypatch.delenv("GMAIL_CREDENTIALS_FILE", raising=False)
        import gmail_mcp_server

        monkeypatch.setattr(gmail_mcp_server, "PROJECT_DIR", str(tmp_path))
        with pytest.raises(FileNotFoundError, match="No OAuth credentials found"):
            _find_credentials_file()

    def test_env_var_takes_priority(self, tmp_path, monkeypatch):
        from gmail_mcp_server import _find_credentials_file

        env_path = str(tmp_path / "custom_creds.json")
        monkeypatch.setenv("GMAIL_CREDENTIALS_FILE", env_path)
        assert _find_credentials_file() == env_path

    def test_auto_detects_client_secret(self, tmp_path, monkeypatch):
        from gmail_mcp_server import _find_credentials_file
        import gmail_mcp_server

        monkeypatch.delenv("GMAIL_CREDENTIALS_FILE", raising=False)
        monkeypatch.setattr(gmail_mcp_server, "PROJECT_DIR", str(tmp_path))
        cred_file = tmp_path / "client_secret_12345.apps.googleusercontent.com.json"
        cred_file.write_text("{}")
        assert _find_credentials_file() == str(cred_file)

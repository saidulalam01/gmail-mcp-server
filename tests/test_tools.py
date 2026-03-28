"""Tests for MCP tool functions.

These tests mock the Gmail API service to verify tool behavior
without requiring real credentials or network access.
"""

import json
from unittest.mock import MagicMock, patch

import pytest

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gmail_mcp_server import (
    search_emails,
    read_email,
    list_labels,
    create_label,
    apply_label,
    remove_label,
    archive_email,
    move_email,
    mark_as_read,
    mark_as_unread,
    send_email,
    send_draft,
)


@pytest.fixture(autouse=True)
def mock_gmail_service():
    """Mock the Gmail API service for all tests."""
    mock_service = MagicMock()
    with patch("gmail_mcp_server._get_service", return_value=mock_service):
        yield mock_service


# ---------------------------------------------------------------------------
# search_emails
# ---------------------------------------------------------------------------


class TestSearchEmails:
    def test_returns_results(self, mock_gmail_service):
        mock_gmail_service.users().messages().list().execute.return_value = {
            "messages": [{"id": "msg1"}]
        }
        mock_gmail_service.users().messages().get().execute.return_value = {
            "id": "msg1",
            "threadId": "thread1",
            "snippet": "Hello there",
            "labelIds": ["INBOX"],
            "payload": {
                "headers": [
                    {"name": "Subject", "value": "Test Email"},
                    {"name": "From", "value": "alice@example.com"},
                    {"name": "Date", "value": "Mon, 1 Jan 2024 10:00:00 +0000"},
                ]
            },
        }
        result = search_emails("is:unread", max_results=5)
        parsed = json.loads(result)
        assert len(parsed) == 1
        assert parsed[0]["id"] == "msg1"
        assert parsed[0]["subject"] == "Test Email"
        assert parsed[0]["from"] == "alice@example.com"

    def test_no_results(self, mock_gmail_service):
        mock_gmail_service.users().messages().list().execute.return_value = {
            "messages": []
        }
        result = search_emails("nonexistent")
        assert "No emails found" in result

    def test_handles_api_error(self, mock_gmail_service):
        mock_gmail_service.users().messages().list().execute.side_effect = Exception(
            "API error"
        )
        result = search_emails("test")
        assert "Error" in result


# ---------------------------------------------------------------------------
# read_email
# ---------------------------------------------------------------------------


class TestReadEmail:
    def test_reads_email(self, mock_gmail_service):
        import base64

        body_text = "This is the email body"
        encoded_body = base64.urlsafe_b64encode(body_text.encode()).decode()

        mock_gmail_service.users().messages().get().execute.return_value = {
            "id": "msg1",
            "threadId": "thread1",
            "labelIds": ["INBOX", "UNREAD"],
            "payload": {
                "mimeType": "text/plain",
                "headers": [
                    {"name": "Subject", "value": "Test"},
                    {"name": "From", "value": "alice@example.com"},
                    {"name": "To", "value": "bob@example.com"},
                    {"name": "Cc", "value": ""},
                    {"name": "Date", "value": "Mon, 1 Jan 2024 10:00:00 +0000"},
                ],
                "body": {"data": encoded_body},
            },
        }
        result = read_email("msg1")
        parsed = json.loads(result)
        assert parsed["subject"] == "Test"
        assert parsed["body"] == body_text
        assert "INBOX" in parsed["labels"]

    def test_handles_error(self, mock_gmail_service):
        mock_gmail_service.users().messages().get().execute.side_effect = Exception(
            "Not found"
        )
        result = read_email("bad_id")
        assert "Error" in result


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------


class TestLabels:
    def test_list_labels(self, mock_gmail_service):
        mock_gmail_service.users().labels().list().execute.return_value = {
            "labels": [
                {"id": "INBOX", "name": "INBOX", "type": "system"},
                {"id": "Label_1", "name": "Work", "type": "user"},
            ]
        }
        result = list_labels()
        parsed = json.loads(result)
        assert len(parsed) == 2
        assert parsed[1]["name"] == "Work"

    def test_create_label(self, mock_gmail_service):
        mock_gmail_service.users().labels().create().execute.return_value = {
            "id": "Label_2",
            "name": "NewLabel",
        }
        result = create_label("NewLabel")
        parsed = json.loads(result)
        assert parsed["name"] == "NewLabel"

    def test_apply_label(self, mock_gmail_service):
        mock_gmail_service.users().messages().modify().execute.return_value = {}
        result = apply_label("msg1", "Label_1")
        assert "applied" in result

    def test_remove_label(self, mock_gmail_service):
        mock_gmail_service.users().messages().modify().execute.return_value = {}
        result = remove_label("msg1", "Label_1")
        assert "removed" in result


# ---------------------------------------------------------------------------
# Organize
# ---------------------------------------------------------------------------


class TestOrganize:
    def test_archive_email(self, mock_gmail_service):
        mock_gmail_service.users().messages().modify().execute.return_value = {}
        result = archive_email("msg1")
        assert "archived" in result

    def test_move_email(self, mock_gmail_service):
        mock_gmail_service.users().messages().modify().execute.return_value = {}
        result = move_email("msg1", add_label_ids=["STARRED"], remove_label_ids=["INBOX"])
        assert "moved" in result.lower() or "Moved" in result

    def test_mark_as_read(self, mock_gmail_service):
        mock_gmail_service.users().messages().modify().execute.return_value = {}
        result = mark_as_read("msg1")
        assert "read" in result

    def test_mark_as_unread(self, mock_gmail_service):
        mock_gmail_service.users().messages().modify().execute.return_value = {}
        result = mark_as_unread("msg1")
        assert "unread" in result


# ---------------------------------------------------------------------------
# Send
# ---------------------------------------------------------------------------


class TestSend:
    def test_send_email(self, mock_gmail_service):
        mock_gmail_service.users().messages().send().execute.return_value = {
            "id": "sent1",
            "threadId": "thread1",
        }
        result = send_email("bob@example.com", "Hi", "Hello Bob")
        parsed = json.loads(result)
        assert parsed["message_id"] == "sent1"
        assert parsed["to"] == "bob@example.com"

    def test_send_draft(self, mock_gmail_service):
        mock_gmail_service.users().drafts().send().execute.return_value = {
            "id": "sent2",
            "threadId": "thread2",
        }
        result = send_draft("draft1")
        parsed = json.loads(result)
        assert parsed["message_id"] == "sent2"

    def test_send_handles_error(self, mock_gmail_service):
        mock_gmail_service.users().messages().send().execute.side_effect = Exception(
            "Send failed"
        )
        result = send_email("bob@example.com", "Hi", "Hello")
        assert "Error" in result

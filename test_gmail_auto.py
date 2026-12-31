import os
import tempfile
import unittest
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from gmail_auto import Config, GmailClient, MailSummary, RunResult, decode_header_value


class FakeIMAP:
    def __init__(self):
        self.fetched = []
        self.criteria = None

    def select(self, mailbox, readonly=False):
        self.mailbox = mailbox
        self.readonly = readonly
        return "OK", [b"9"]

    def uid(self, command, *args):
        if command == "search":
            self.criteria = args
            return "OK", [b"1 2"]
        uid = args[0]
        self.fetched.append(uid)
        messages = {
            b"1": b"Date: Mon, 02 Nov 2026 10:00:00 +0000\r\nFrom: first@example.com\r\nSubject: First\r\n\r\n",
            b"2": b"Date: Tue, 03 Nov 2026 10:00:00 +0000\r\nFrom: second@example.com\r\nSubject: Second\r\n\r\n",
        }
        return "OK", [(b"header", messages[uid])]


class GmailAutomationTests(unittest.TestCase):
    def setUp(self):
        self.config = Config("student@gmail.com", "abcdefghijklmnop")
        self.result = RunResult(started_at="2026-11-13T00:00:00+00:00", mode="test")

    def test_config_reads_and_normalizes_application_password(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(
                '{"user":"student@gmail.com","app_password":"abcd efgh ijkl mnop"}',
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=True):
                config = Config.load(path)
        self.assertEqual(config.app_password, "abcdefghijklmnop")

    def test_read_fetches_newest_headers_read_only_and_applies_filters(self):
        client = GmailClient(self.config, self.result)
        client.imap = FakeIMAP()

        messages = client.read(
            limit=1, unseen=True, since=date(2026, 11, 1),
            subject="hello", mailbox="INBOX",
        )

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].subject, "Second")
        self.assertTrue(client.imap.readonly)
        self.assertEqual(client.imap.fetched, [b"2"])
        self.assertIn("UNSEEN", client.imap.criteria)
        self.assertIn("01-Nov-2026", client.imap.criteria)
        self.assertIn('"hello"', client.imap.criteria)

    def test_smtp_send_uses_ssl_and_records_message(self):
        client = GmailClient(self.config, self.result)
        with patch("gmail_auto.smtplib.SMTP_SSL") as smtp_ssl:
            smtp_ssl.return_value.__enter__.return_value = smtp_ssl.return_value
            client.send("student@gmail.com", "Test subject", "Test body")

        smtp_ssl.assert_called_once()
        self.assertEqual(smtp_ssl.call_args.args[:2], ("smtp.gmail.com", 465))
        sent_message = smtp_ssl.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.assertIsInstance(sent_message, EmailMessage)
        self.assertEqual(sent_message["Subject"], "Test subject")
        self.assertEqual(self.result.sent[0]["to"], "student@gmail.com")

    def test_encoded_header_decodes(self):
        self.assertEqual(decode_header_value("=?utf-8?b?5rWL6K+V?="), "测试")

    def test_sent_mail_verification_requires_exact_sender_and_avoids_duplicate_logs(self):
        client = GmailClient(self.config, self.result)
        client.imap = FakeIMAP()
        sent_message = MailSummary(
            date="2026-11-13 10:00:00",
            sender="Student <student@gmail.com>",
            subject="Self test",
        )
        with patch.object(client, "read", return_value=[sent_message]) as read:
            self.assertTrue(client.verify_sent("Self test", timeout=0))
        read.assert_called_once_with(limit=20, subject="Self test", record_result=False)
        self.assertEqual(self.result.mails, [])


if __name__ == "__main__":
    unittest.main()

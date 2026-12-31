# Gmail assignment invalid-password test

- Date: 2026-11-14
- Test: one character in the app password was changed in memory only
- Result: IMAP rejected the invalid credentials as expected
- Error type: `imaplib.IMAP4.error`
- Invalid credential: not saved or displayed
- Follow-up: valid local credentials passed the IMAP and SMTP connection test

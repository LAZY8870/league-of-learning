"""Gmail IMAP/SMTP utility for the Gmail automation assignment."""

from __future__ import annotations

import argparse
import email
import imaplib
import json
import os
import smtplib
import socket
import ssl
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, parseaddr, parsedate_to_datetime
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
IMAP_HOST, IMAP_PORT = "imap.gmail.com", 993
SMTP_HOST, SMTP_PORT = "smtp.gmail.com", 465


class GmailError(Exception):
    """An expected configuration or Gmail operation error."""


@dataclass(frozen=True)
class Config:
    user: str
    app_password: str
    sender_name: str = ""

    @classmethod
    def load(cls, config_path: Path) -> Config:
        values: dict[str, Any] = {}
        if config_path.is_file():
            try:
                values = json.loads(config_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GmailError(f"設定檔無法讀取或不是有效 JSON：{config_path.name}") from exc
            if not isinstance(values, dict):
                raise GmailError(f"設定檔格式錯誤：{config_path.name} 預期為 JSON 物件。")

        user = os.getenv("GMAIL_USER", str(values.get("user", ""))).strip()
        password = os.getenv("GMAIL_APP_PASSWORD", str(values.get("app_password", "")))
        password = password.replace(" ", "").strip()
        sender_name = os.getenv("GMAIL_SENDER_NAME", str(values.get("sender_name", ""))).strip()
        if not user or not password:
            raise GmailError(
                "缺少 Gmail 帳號或應用程式密碼；請設定 GMAIL_USER / "
                "GMAIL_APP_PASSWORD，或建立 config.json。"
            )
        if len(password) != 16:
            raise GmailError("應用程式密碼必須為 16 個字元（不含空格）。")
        if "@" not in user:
            raise GmailError("Gmail 帳號格式不正確。")
        return cls(user, password, sender_name)


@dataclass
class MailSummary:
    date: str
    sender: str
    subject: str


@dataclass
class RunResult:
    started_at: str
    mode: str
    account: str = ""
    finished_at: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    mails: list[MailSummary] = field(default_factory=list)
    sent: list[dict[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def step(self, name: str, ok: bool | None, detail: str, seconds: float = 0.0) -> None:
        self.steps.append({
            "name": name,
            "ok": ok,
            "detail": detail,
            "seconds": round(seconds, 2),
        })
        outcome = "成功" if ok is True else "失敗" if ok is False else "略過"
        print(f"[{outcome}] {name}：{detail}（{seconds:.2f} 秒）")
        if ok is False:
            self.errors.append(f"{name}：{detail}")


def decode_header_value(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except (LookupError, UnicodeError, ValueError):
        return value


def format_mail_date(value: str | None) -> str:
    if not value:
        return ""
    try:
        parsed = parsedate_to_datetime(value)
        return parsed.astimezone().strftime("%Y-%m-%d %H:%M:%S") if parsed else value
    except (OverflowError, TypeError, ValueError):
        return value


def imap_error_detail(exc: Exception) -> str:
    if isinstance(exc, imaplib.IMAP4.error):
        response = exc.args[0] if exc.args else "伺服器拒絕操作"
        return f"IMAP 伺服器回覆：{response}"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "連線逾時，請檢查網路後重試"
    if isinstance(exc, ssl.SSLError):
        return "TLS 安全連線失敗，請檢查網路或系統憑證"
    if isinstance(exc, OSError):
        return f"網路連線失敗：{exc}"
    return f"{type(exc).__name__}：{exc}"


class GmailClient:
    def __init__(self, config: Config, result: RunResult, timeout: float = 20):
        self.config = config
        self.result = result
        self.timeout = timeout
        self.imap: imaplib.IMAP4_SSL | None = None

    def connect_imap(self) -> None:
        started = time.perf_counter()
        try:
            self.imap = imaplib.IMAP4_SSL(
                IMAP_HOST,
                IMAP_PORT,
                ssl_context=ssl.create_default_context(),
                timeout=self.timeout,
            )
            self.imap.login(self.config.user, self.config.app_password)
            self.result.step(
                "IMAP 登入",
                True,
                f"已連線至 {IMAP_HOST}:{IMAP_PORT}（SSL）",
                time.perf_counter() - started,
            )
        except (OSError, ssl.SSLError, imaplib.IMAP4.error) as exc:
            self.imap = None
            detail = imap_error_detail(exc)
            self.result.step("IMAP 登入", False, detail, time.perf_counter() - started)
            raise GmailError(detail) from exc

    def read(
        self,
        limit: int,
        unseen: bool = False,
        since: date | None = None,
        subject: str | None = None,
        mailbox: str = "INBOX",
        record_result: bool = True,
    ) -> list[MailSummary]:
        if self.imap is None:
            raise GmailError("IMAP 尚未登入。")
        if limit < 1:
            raise GmailError("讀取封數必須大於 0。")

        started = time.perf_counter()
        status, data = self.imap.select(mailbox, readonly=True)
        if status != "OK":
            raise GmailError(f"無法開啟信箱：{mailbox}")
        total = int(data[0]) if data and data[0].isdigit() else 0

        criteria = ["UNSEEN" if unseen else "ALL"]
        if since:
            criteria.extend(["SINCE", since.strftime("%d-%b-%Y")])
        if subject:
            safe_subject = subject.replace("\\", "\\\\").replace('"', '\\"')
            criteria.extend(["SUBJECT", f'"{safe_subject}"'])
        status, search_data = self.imap.uid("search", None, *criteria)
        if status != "OK":
            raise GmailError("IMAP 搜尋信件失敗。")

        uids = search_data[0].split() if search_data and search_data[0] else []
        summaries: list[MailSummary] = []
        for uid in reversed(uids[-limit:]):
            status, fetched = self.imap.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (DATE FROM SUBJECT)])")
            if status != "OK" or not fetched or not isinstance(fetched[0], tuple):
                continue
            message = email.message_from_bytes(fetched[0][1])
            summaries.append(MailSummary(
                date=format_mail_date(message.get("Date")),
                sender=decode_header_value(message.get("From")),
                subject=decode_header_value(message.get("Subject")),
            ))

        if record_result:
            self.result.mails.extend(summaries)
            self.result.step(
                "IMAP 讀取",
                True,
                f"{mailbox} 共 {total} 封；符合條件 {len(uids)} 封；讀取最新 {len(summaries)} 封",
                time.perf_counter() - started,
            )
        return summaries

    def send(self, recipient: str, subject: str, body: str) -> None:
        if not recipient.strip() or not subject.strip():
            raise GmailError("收件者與主旨不可空白。")
        addresses = [address for _, address in getaddresses([recipient])]
        if not addresses or any("@" not in address for address in addresses):
            raise GmailError("收件者電子郵件地址格式不正確。")
        message = EmailMessage()
        message["From"] = (
            formataddr((self.config.sender_name, self.config.user))
            if self.config.sender_name
            else self.config.user
        )
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        started = time.perf_counter()
        try:
            with smtplib.SMTP_SSL(
                SMTP_HOST,
                SMTP_PORT,
                context=ssl.create_default_context(),
                timeout=self.timeout,
            ) as smtp:
                smtp.login(self.config.user, self.config.app_password)
                smtp.send_message(message)
        except smtplib.SMTPAuthenticationError as exc:
            detail = f"SMTP 認證失敗（伺服器代碼 {exc.smtp_code}）；請確認應用程式密碼"
            self.result.step("SMTP 寄送", False, detail, time.perf_counter() - started)
            raise GmailError(detail) from exc
        except (OSError, ssl.SSLError, smtplib.SMTPException, ValueError) as exc:
            detail = imap_error_detail(exc)
            self.result.step("SMTP 寄送", False, detail, time.perf_counter() - started)
            raise GmailError(detail) from exc

        sent_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.result.sent.append({"time": sent_at, "to": recipient, "subject": subject})
        self.result.step(
            "SMTP 寄送",
            True,
            f"已寄送至 {recipient}，主旨「{subject}」",
            time.perf_counter() - started,
        )

    def verify_sent(self, subject: str, timeout: float = 30) -> bool:
        if self.imap is None:
            self.connect_imap()
        deadline = time.monotonic() + timeout
        while True:
            messages = self.read(limit=20, subject=subject, record_result=False)
            if any(
                mail.subject == subject
                and parseaddr(mail.sender)[1].lower() == self.config.user.lower()
                for mail in messages
            ):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(3, remaining))

    def close(self) -> None:
        if self.imap is not None:
            try:
                self.imap.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
            finally:
                self.imap = None


def result_markdown(result: RunResult) -> str:
    lines = [
        f"# 執行紀錄：{result.mode}",
        "",
        f"- 開始時間：{result.started_at}",
        f"- 結束時間：{result.finished_at}",
        f"- 帳號：{result.account}",
        f"- Python：{sys.version.split()[0]}",
        f"- IMAP：{IMAP_HOST}:{IMAP_PORT}（SSL）",
        f"- SMTP：{SMTP_HOST}:{SMTP_PORT}（SSL）",
        "",
        "| 步驟 | 結果 | 說明 | 耗時（秒）|",
        "|---|---|---|---:|",
    ]
    for step in result.steps:
        detail = str(step["detail"]).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {step['name']} | "
            f"{'成功' if step['ok'] is True else '失敗' if step['ok'] is False else '略過'} "
            f"| {detail} | {step['seconds']:.2f} |"
        )
    if result.mails:
        lines.extend(["", "| # | 日期 | 寄件者 | 主旨 |", "|---:|---|---|---|"])
        for index, mail in enumerate(result.mails, 1):
            fields = (mail.date, mail.sender, mail.subject)
            lines.append(f"| {index} | " + " | ".join(
                value.replace("|", "\\|").replace("\n", " ") for value in fields
            ) + " |")
    if result.sent:
        lines.extend(["", "| 寄送時間 | 收件者 | 主旨 |", "|---|---|---|"])
        for message in result.sent:
            subject = message["subject"].replace("|", "\\|")
            lines.append(
                f"| {message['time']} | {message['to']} | "
                f"{subject} |"
            )
    if result.errors:
        lines.extend(["", "## 錯誤", ""])
        lines.extend(f"- {error}" for error in result.errors)
    return "\n".join(lines) + "\n"


def save_result(result: RunResult) -> Path:
    output_dir = BASE_DIR / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    markdown_path = output_dir / f"run_{stamp}.md"
    markdown_path.write_text(result_markdown(result), encoding="utf-8")
    json_path = output_dir / f"run_{stamp}.json"
    json_path.write_text(
        json.dumps(asdict(result), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return markdown_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="使用 Gmail 應用程式密碼自動讀信與寄信")
    parser.add_argument("--config", type=Path, default=BASE_DIR / "config.json",
                        help="設定檔路徑（預設 config.json）")
    subparsers = parser.add_subparsers(dest="mode", required=True)

    read_parser = subparsers.add_parser("read", help="讀取收件匣最新信件")
    read_parser.add_argument("--limit", type=int, default=10)
    read_parser.add_argument("--unseen", action="store_true", help="只讀未讀信")
    read_parser.add_argument("--since", type=date.fromisoformat, help="只讀指定日期後的信件（YYYY-MM-DD）")
    read_parser.add_argument("--subject", help="只讀主旨包含關鍵字的信件")
    read_parser.add_argument("--mailbox", default="INBOX")

    send_parser = subparsers.add_parser("send", help="寄信並在本帳號收件匣驗證")
    send_parser.add_argument("--to", required=True, help="收件者")
    send_parser.add_argument("--subject", required=True, help="信件主旨")
    send_parser.add_argument("--body", default="", help="信件內文")
    send_parser.add_argument("--no-verify", action="store_true", help="略過寄送後驗證")

    subparsers.add_parser("selftest", help="寄信給自己並驗證收到")
    return parser


def run(args: argparse.Namespace, result: RunResult, client: GmailClient) -> None:
    if args.mode == "read":
        client.connect_imap()
        for index, mail in enumerate(
            client.read(args.limit, args.unseen, args.since, args.subject, args.mailbox), 1
        ):
            print(f"{index}. {mail.date} | {mail.sender} | {mail.subject}")
        return

    if args.mode == "selftest":
        recipient = client.config.user
        subject = f"[Gmail 自我測試] {datetime.now().astimezone():%Y-%m-%d %H:%M:%S}"
        body = "這是 Gmail 自動讀寫程式的測試信。"
        verify = True
    else:
        recipient, subject, body = args.to, args.subject, args.body
        verify = not args.no_verify and recipient.lower() == client.config.user.lower()

    client.send(recipient, subject, body)
    if not verify:
        detail = "收件者不是本帳號或已指定略過；無法自動讀取對方信箱驗證"
        result.step("寄送後驗證", None, detail)
        print(f"[提示] {detail}")
        return

    started = time.perf_counter()
    try:
        verified = client.verify_sent(subject)
    except GmailError:
        result.step("寄送後驗證", False, "寄信成功，但無法登入 IMAP 驗證收件匣")
        raise
    result.step(
        "寄送後驗證",
        verified,
        f"{'已' if verified else '未'}在收件匣找到寄出的信件「{subject}」",
        time.perf_counter() - started,
    )
    if not verified:
        raise GmailError("寄信後未能在時限內於收件匣找到該信。")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    result = RunResult(started_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                       mode=args.mode)
    client: GmailClient | None = None
    exit_code = 0
    try:
        config = Config.load(args.config)
        result.account = config.user
        client = GmailClient(config, result)
        run(args, result, client)
    except GmailError as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        if not result.errors:
            result.errors.append(str(exc))
        exit_code = 1
    except (OSError, ssl.SSLError, imaplib.IMAP4.error, smtplib.SMTPException) as exc:
        detail = imap_error_detail(exc)
        print(f"錯誤：{detail}", file=sys.stderr)
        result.errors.append(detail)
        exit_code = 1
    finally:
        if client:
            client.close()
        result.finished_at = datetime.now().astimezone().isoformat(timespec="seconds")
        try:
            path = save_result(result)
            print(f"執行紀錄已存至：{path}")
        except OSError as exc:
            print(f"錯誤：無法儲存執行紀錄：{exc}", file=sys.stderr)
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

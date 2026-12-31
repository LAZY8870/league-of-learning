# Gmail 自動讀寫程式

使用 Python 標準函式庫透過 Gmail IMAP/SMTP SSL 讀取及寄送郵件。

## 設定

1. 在 Google 帳戶開啟兩步驟驗證，建立 16 字元應用程式密碼。
2. 複製 `config.example.json` 為 `config.json`，填入 Gmail 帳號和應用程式密碼；或設定 `GMAIL_USER`、`GMAIL_APP_PASSWORD` 環境變數。可選擇設定 `GMAIL_SENDER_NAME`。
3. `config.json`、`.env` 與 `results/` 已加入 `.gitignore`。切勿分享帳號密碼或含個資的執行紀錄。

## 執行

```powershell
python gmail_auto.py selftest
python gmail_auto.py read --limit 5
python gmail_auto.py read --limit 10 --unseen --since 2026-10-01 --subject 報名
python gmail_auto.py send --to 同學@gmail.com --subject "測試" --body "你好"
```

`selftest` 會寄信給設定的帳號，並在收件匣輪詢確認寄出的郵件。`send` 寄給本帳號時預設執行相同驗證；寄給其他收件者時，程式無權登入對方信箱，會清楚提示無法自動確認對方是否收到。每次執行均會在 `results/` 儲存 Markdown 與 JSON 紀錄。

## 作業報告

依 `gmail_report.md` 補上實際成功執行的紀錄與截圖。程式無法代替使用者操作 Google 帳戶、取得密碼或製作真實收件端截圖，請勿以範例內容冒充實測結果。

# League of Learning

League of Learning 是一個以「遊戲化專注學習」為核心的整合專案，包含 Discord 戰鬥式學習 Bot、Gmail 自動讀寫、QR Code 網頁工具，以及海大餐廳線上候位系統。

## 作品網址

- GitHub repo：<https://github.com/LAZY8870/league-of-learning>
- GitHub Pages 首頁：<https://lazy8870.github.io/league-of-learning/>
- Gmail 網頁示範：<https://lazy8870.github.io/league-of-learning/gmail-web/>
- QR Code 網頁：<https://lazy8870.github.io/league-of-learning/gmail-web/qrcode/>
- 候位顧客頁：<https://lazy8870.github.io/league-of-learning/gmail-web/waitlist/>
- 候位員工頁：<https://lazy8870.github.io/league-of-learning/gmail-web/waitlist/staff.html>

## 專案內容

- `League of Learning.py`：Discord Bot，透過專注農兵、題目對決、戰績與 LP 更新學習。
- `database.py`：SQLite 戰績與排名資料庫。
- `questions.json`：題庫，包含章節、題目、答案與死亡回放解析。
- `gmail_auto.py`：Gmail IMAP/SMTP 自動讀取、寄送與 selftest。
- `gmail-web/`：Gmail 靜態網頁、QR Code 工具與候位系統前端。
- `gmail-web/qrcode/qr_web.py`：QR 產生、解碼、容錯比較、區網伺服器。
- `gmail-web/waitlist/Code.gs`：Google Apps Script 候位後端與 FIFO Queue。

## 執行方式

### Discord Bot

```powershell
python -m pip install -r requirements.txt
copy .env.example .env
python "League of Learning.py"
```

`.env` 需包含 Discord `Token`。Bot 會使用專案目錄中的 `questions.json`，戰績會寫入專案目錄的 `league_data.db`。若要在其他電腦執行，請先建立 Discord Application/Bot 並邀請 Bot 到伺服器。

### Gmail 自動讀寫

```powershell
python gmail_auto.py selftest
python gmail_auto.py read --limit 5
python gmail_auto.py send --to someone@gmail.com --subject "測試" --body "你好"
```

複製 `config.example.json` 為 `config.json`，填入 Gmail 帳號與 16 字元應用程式密碼；或設定 `GMAIL_USER`、`GMAIL_APP_PASSWORD`。請勿提交密碼。

### QR Code 工具

```powershell
python gmail-web/qrcode/qr_web.py make --url https://www.google.com --out qr_google.png
python gmail-web/qrcode/qr_web.py decode qr_google.png
python gmail-web/qrcode/qr_web.py compare --url https://www.google.com
python gmail-web/qrcode/qr_web.py serve --name "你的姓名" --student-id "你的學號" --port 8000
```

### 靜態網頁

直接開啟 `gmail-web/index.html`、`gmail-web/qrcode/index.html` 或 `gmail-web/waitlist/index.html`。候位正式模式需依 `gmail-web/waitlist/README.md` 部署 Apps Script，並將 `app.js` 的 `API_URL` 換成自己的 `/exec` 網址。

## 資料結構與選擇理由

- **字典（dict）**：題庫與單局 `game_state` 使用鍵值對，能以 `question`、`answer`、`level_name` 等欄位直接取值；題目也可用 ID 及狀態名稱快速定位。
- **列表（list）**：`questions` 題庫和 `wrong_questions` 錯題紀錄需保持順序並可追加，列表適合隨機抽題、逐筆回放及錯題報告。
- **JSON**：題庫屬於可讀、可編輯的設定資料，JSON 方便人工修改、Python 直接載入，也可在網頁端共享。
- **SQLite 關聯表**：`matches` 保存每局戰績，`user_ranks` 保存每位玩家 LP；這是結構化、可查詢、可累計的資料，SQLite 不需額外伺服器，適合單機或小型 Discord Bot。
- **Queue（FIFO）**：候位系統的核心是先到先服務，Apps Script 自行實作 Queue；新客加入尾端、入座或取消從前方／指定位置處理，符合候位公平性。
- **localStorage**：候位靜態示範模式需在同一瀏覽器保存資料，localStorage 無需後端即可快速示範；正式模式則改用 Apps Script。
- **dataclass / list[dict]**：Gmail 工具用 dataclass 表達設定、郵件摘要與執行結果，使用型別清楚的資料物件，並以 list 保存逐步執行紀錄。
- **JSON execution log**：Gmail 每次執行輸出 JSON/Markdown，方便審計寄信、讀信與 selftest 步驟，也可由程式再解析。

## 心得與問題解決

初期最大問題是程式在自己的電腦能跑，但其他電腦因為硬編碼絕對路徑而找不到 `questions.json` 或 `league_data.db`。已改為以 `__file__` 取得專案目錄，讓資料檔相對於程式位置。

Gmail 作業也遇到應用程式密碼格式、SSL 連線及寄出後自動確認的問題。解法是先驗證 16 字元密碼、使用 IMAP/SMTP SSL、在 selftest 中寄信後輪詢收件匣；寄給其他收件者時則明確提示無法自動確認對方是否收到，避免把「送出成功」說成「對方已收到」。

QR 工具要兼顧瀏覽器與 Python，還要處理中文標籤字型。瀏覽器版使用 qrcodejs/jsQR；Python 版使用 qrcode、Pillow、OpenCV，並優先使用 Windows 微軟正黑體。GitHub Pages 是靜態託管，無法取得來源 IP，因此正式實測仍需本機 `serve`，不能用網站瀏覽數替代。

候位系統的難點是多人同時取號及公平 Queue。正式後端使用 Apps Script Script Lock 保護併發，並以 Script Properties 保存 Queue；前端示範模式則用 localStorage。開發時也區分「示範通知」與「真正寄信」，避免將按鈕更新狀態誤當成 MailApp 已寄出。

## 截圖／示範

目前 repo 內已有 QR 示範圖、候位 QR 圖、報告與部分執行結果；正式操作截圖與手機實測仍需本人依實際畫面補上。請勿把示範資料、localStorage 狀態或自製結果說成真正實測。

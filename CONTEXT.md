# 光點華山整週 .ics 行事曆訂閱
目標：把 https://www.spot-hs.org.tw/movie/schedule.html 所有已公布日期與場次（整週，不只今天）做成可訂閱行事曆。Pei 的 iPhone 常駐低耗電，原 Scriptable 小工具不會跨日更新。

## 解析規則
- UTF-8 巢狀 table。左欄為 1廳、右欄為 2廳（橫幅 alt="一廳場次表"、"二廳場次表"）。文件中先出現 1廳全部日期，再出現 2廳全部日期。依外層欄位或日期重新開始判斷廳別。
- 每個日期、每廳是最內層 <table ... id="20261227">，id 即完整日期 YYYYMMDD，可處理跨年。
- 第一列第一格為日期（12/27<br>(日)，rowspan）。每列找符合 ^\d{1,2}:\d{2}$ 的格子，後面依序是：片名（中文<br>英文原名）、片長（分鐘數字）、字幕、分級。
- 原始 HTML 包含過去日期（瀏覽器 JS 才隱藏），全部收錄。只有公告的日期（如 12/26 特別活動）及空白列不要當成場次。
- 片名取第一行中文，保留 + QA、海報場等；無中文用原片名。英文原名、片長、字幕、分級放入 DESCRIPTION。
- 2026-12-27 查核：12/24–12/31 共 79 場；12/27 共 12 場，如 1廳 10:30 泡泡糖女孩（99分）、2廳 10:20 神隱少女（124分）。

## 需求
1. 用無外部依賴的 Python 3 寫 update.py，抓取全部日期與兩廳場次。
2. 產出標準 RFC 5545 docs/spot-huashan.ics，含 VERSION:2.0、PRODID、CALSCALE:GREGORIAN、
   X-WR-CALNAME:光點華山場次、X-WR-TIMEZONE:Asia/Taipei、REFRESH-INTERVAL;VALUE=DURATION:PT6H，可加 X-PUBLISHED-TTL:PT6H。
   加入 Asia/Taipei 的 VTIMEZONE（+0800），事件用 DTSTART;TZID=Asia/Taipei 與 DTEND;TZID=Asia/Taipei，並有 UID、DTSTAMP（UTC）。
   有片長用片長；沒有則預設 120 分鐘並在 DESCRIPTION 標註。SUMMARY 如「神隱少女（2廳）」。LOCATION:光點華山電影館。
   UID 依日期＋時間＋廳別＋片名做穩定雜湊。建議 TRANSP:TRANSPARENT。
   CRLF、每行最多 75 octets（不切斷 UTF-8 字元）、正確跳脫 TEXT 的反斜線、分號、逗號、換行。
   抓取失敗或 0 場時以非零結束並保留原檔。內容未變時不要因 DTSTAMP 重寫檔案。
3. .github/workflows/update-ics.yml：cron UTC "30 0 * * *" 與 "30 10 * * *"（台北 08:30、18:30），支援 workflow_dispatch，permissions contents: write，使用 GITHUB_TOKEN，有變更才 commit & push 到 main，加 concurrency。
4. docs/index.html：極簡繁體中文手機友善頁面，說明 iPhone/Mac 訂閱方式，顯示並一鍵複製 https://9froom.github.io/spot-huashan-ics/spot-huashan.ics（含複製備援），提供 webcal://9froom.github.io/spot-huashan-ics/spot-huashan.ics 按鈕。加 docs/.nojekyll、簡短 README.md、.gitignore。
5. 實際執行並驗證，回報日期範圍與場次數。

## 限制
只在本專案目錄工作。不要建立 GitHub repo、不要 push、不要改系統設定。不得修改 ~/.gemini/antigravity-cli/settings.json 或開啟 useG1Credits。此 repo 將公開，不得放入任何秘密或個人資料。

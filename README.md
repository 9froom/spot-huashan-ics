# 光點華山場次行事曆（spot-huashan-ics）

自動抓取[光點華山電影館場次表](https://www.spot-hs.org.tw/movie/schedule.html)所有已公布日期與 1、2 廳場次，產生標準 RFC 5545 `.ics` 行事曆供 iPhone、Mac 及其他行事曆軟體訂閱。

## 訂閱方式

- 訂閱說明頁：https://9froom.github.io/spot-huashan-ics/
- HTTPS 訂閱網址：`https://9froom.github.io/spot-huashan-ics/spot-huashan.ics`
- Webcal 一鍵訂閱：`webcal://9froom.github.io/spot-huashan-ics/spot-huashan.ics`

## 自動更新

透過 GitHub Actions 於台北時間每日 `08:30` 與 `18:30`（UTC `00:30`、`10:30`）自動執行 `update.py`，僅在場次內容有變動時提交更新。

## 本機執行

僅使用 Python 3 標準函式庫，不需安裝任何外部套件：

```bash
python3 update.py
```

執行後會產生或更新 `docs/spot-huashan.ics`。若抓取失敗或解析結果為 0 場，程式會以非零狀態碼結束並保留原有檔案。

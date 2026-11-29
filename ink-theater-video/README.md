# 水墨劇場課文動畫（ink-theater-video）

把一課文言文做成「宣紙底＋手繪小人演出＋逐字亮起字幕＋古箏配樂＋台灣女聲旁白」的 MP4。
每課只寫一份腳本 `lessons/<id>.json`，畫面、時間軸、聲音都由程式產生。

## 一次做一課

```bash
export INK_WORK=/tmp/ink-theater-work      # 工作資料夾（不進 git）
python3 tools/ink-theater-video/build.py voice  wuliu   # Edge 旁白（曉臻），有快取
python3 tools/ink-theater-video/build.py html   wuliu   # 排時間軸、合成旁白＋配樂
python3 tools/ink-theater-video/build.py stills wuliu   # 每句截圖，一定要親眼看過
python3 tools/ink-theater-video/build.py render wuliu   # 輸出到腳本的 out（課程資料夾 video/）
```

需要：`pip install edge-tts fonttools numpy`、ffmpeg、`fonts-noto-cjk`（思源宋體）；
第一次 `html` 會在工作資料夾自動 `npm i gsap hyperframes`，並下載 OpenMontage 的小人動作資料。

## 腳本格式（lessons/*.json）

| 段落 type | 用途 | 主要欄位 |
|---|---|---|
| `title` | 片頭 | `title`、`author`、`src`、`seal`（印章 2 或 4 字） |
| `text` | 原文卡，旁白唸原文、字逐字由淡轉深 | `head`、`tag`（右上直書）、`poem: true`（詩詞一句一行） |
| `story` | 小人演出 | `props`（道具）、`chars`（角色）、每句的 `act`、`say`、`card`、`shake` |
| `words` | 字音小卡 | `items: [{w, zy, m}]`，第一句是開場白，之後一句對一張卡 |
| `end` | 結尾 | `big`、`small`、`seal` |

每一句 `lines[]`：
- `cap` 字幕（原字）；`tts` 給語音唸的字（破音字換同音字，**一字換一字**，build 會檢查字數）
- `key` 要變朱紅的關鍵詞
- `act` 小人動作：`{"角色id": [{"clip": "walk", "dur": 2, "dx": 300}, {"pose": "bow", "dur": 99}]}`
  - `clip`：CMU 動作捕捉 walk／run／climb／march／shuffle／jump／kick／sit／wave／dance_spin／dance_glide／twist
  - `pose`：自訂姿勢 stand／squat／bow（作揖）／point／pointL／read／drink／think／cheer／sad／kneel／sitfloor／sitplay／sitread／sitdrink／ride／shout／lookup／give／lie
  - `hold`：手上的東西 scroll／book／cup／jar／bowl／fan／sword／whip／brush／flag／lantern／mirror／qin／horse／boat／basket／tablet／bundle／stick／gourd
  - `dur: 99` 做到下一個動作；`at: 0.5` 唸到一半才開始；`dx` 邊做邊移動
- `say` 說話泡泡（≤12 字）；`card` 左上小卡 `{big, zy, note}`
- 角色 `look`：kid／scholar／official／king／woman／general／hermit／old／beard／hat／servant／blush（可用空白組合），`robe: 1` 穿長袍，`robeColor: "red"`，`flip: 1` 面向左

道具 `props[].k`：mountain、hills、ground、tree、willow、bamboo、pine、grass、rock、river、boat、hut、house、palace、citywall、gate、fence、wall、sun、moon、stars、cloud、pond、lotus、chrys、peony、flower、table、deskbook、jar、lamp、candle、qin、mirror、bed、horse、bird、birds、crow、fish、rabbit、flag、drum、bridge、pagoda、loom、tent、snow、rain。
可加 `text`（下方文字）、`line`（第幾句才出現）、`hideLine`、`moves: [{line, dx, dy, dur}]`。

## 規矩

- 課文以老師講義為準；講義沒有原文時，用兩個來源核對，並列出異文請老師確認。
- 字音以教育部《國語辭典簡編本》為準（講義的注音優先）。破音字用同音字給語音唸，**請老師用耳朵確認**。
- 每張截圖都要看：字幕一行不溢出、小人不擋字、泡泡尾巴指對人。
- 鞭打、殺戮等畫面不畫出來，用旁白交代。
- 片尾註記：旁白微軟 Edge 語音；小人動作 CMU 動作捕捉資料庫，經 OpenMontage 轉檔（AGPLv3）。上課自用沒問題，公開上傳前請老師留意授權。

## 接手說明（給新的分頁／新的 Claude）

對話太長會讓 Claude 漏東西，所以接手時先讀這一份，不用靠上一段對話。

### 環境

- **一定要用「guwen-site」雲端環境。** 它的網路允許清單有 `speech.platform.bing.com`，Edge 曉臻旁白才連得上。
- 「Default」環境的允許清單是空的，旁白會連不到。要用的話，在環境設定的 Allowed domains 加上 `speech.platform.bing.com`，並讓 Allow package managers 維持打勾。
- Gemini 男聲要連 Google 的語音服務，目前兩個環境都沒開放，也需要金鑰。
- 老師的克隆聲音（VoxCPM2）只能在老師的 Mac 上產生，Mac 要開著、連著線上。
- 雲端做旁白時，要先指定憑證再載入 edge_tts（`build.py` 已經處理好）。

### 目前進度（2026-11-20）

已上線 13 課，影片在各課的 `video/<id>-ink.mp4`，課程頁最上方有播放框：
論語選、近體詩選、五柳先生傳、古詩選、愛蓮說、張釋之執法、木蘭詩、陋室銘、詞選、與宋元思書、生於憂患死於安樂、元曲選、鄒忌諷齊王納諫。

### 還沒做、等老師

- **世說新語選、筆記小說選、唐宋筆記選、空城計、大明湖：** 網站講義裡沒有課文原文。請老師貼原文，不要自己猜。
- **老師聽過後的讀音修正：** 破音字用同音字給語音唸，例如乘輿、車騎、曾不吝情、法家拂士。老師說哪裡念錯，就改該課腳本的 `tts` 欄位，再重新輸出。
- **木蘭詩對照課本：** 講義沒有原文，用的是常見版本。「旦辭」或「朝辭」、「驚惶」或「驚忙」、「願借明駝千里足」這幾處，以課本為準。

### 重新輸出一課的流程

1. 改 `lessons/<id>.json`。
2. `build.py voice <id>`、`build.py html <id>`，再用 `build.py stills <id>` 看每一張截圖。
3. `build.py render <id>`，影片會輸出到腳本的 `out` 位置。
4. 一次輸出約 10 分鐘，一個環境一次只輸出一課。
5. 單支影片要小於 25 MiB（網站單檔上限），木蘭詩已接近上限（25.4 MB）。

### 上線規矩（照 CLAUDE.md）

- 改動先說明、等老師同意；不要在老師上課時上線。
- 上線要更新 `guwen-site/assets/build.txt`，合併後用 `curl https://guwen-site.charyvalis.workers.dev/assets/build.txt` 確認正式網站已經是新內容。
- 看不到正式網站的畫面和聲音，只能說「測試通過、還沒親眼確認」。

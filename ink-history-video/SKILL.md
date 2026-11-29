---
name: ink_history_video
description: 當使用者要求「製作水墨動畫」、「水墨短片」、「水墨歷史短片」、「製作歷史短片」時觸發。此 Skill 指引 AI 以「宣紙底色＋墨色濃淡＋少量朱紅」的水墨風格，一條龍完成歷史／文化主題短片：代寫旁白稿與分鏡（先確認）→ Gemini TTS 逐句配音 → 去爆音與壓短停頓 → 依實際長度排時間軸與字幕 → 五聲音階程式配樂與自動壓低 → Python 程式逐格繪製水墨畫面 → 自動檢查 → 初版快速壓縮 → 確定版兩階段壓縮成 1080p MP4（大小上限內）。限定水墨風。
---

# 水墨歷史短片（ink_history_video）v2

以程式產生整支影片，不使用剪輯軟體。範例來自「白沙屯媽祖・粉紅超跑的由來」（2026-10）。

## v2 和 v1 的差別

- **引擎與場景分開**：`engine.py` 不用改；換主題只寫 `script.json`＋`scenes.py`。
- **不寫程式也能出初版**：沒寫場景的幕會用通用場景（`preset`：山水／江河／海／村落／夜，片頭、片尾自動），先給使用者看節奏，再把重點幕換成手寫場景。
- **`check` 指令**：把 lessons.md 能自動化的規則（缺字、直書符號、字幕長度、缺圖、旁白爆音、混用模型、成品規格）一次跑完。
- **跨平台**：自動找楷體字型（標楷體→全字庫正楷體→霞鶩文楷→文鼎 UKai）；Windows／macOS／Linux 都能跑。
- **修正**：確定版也做 loudnorm（v1 只有初版有）；超過大小上限自動降位元率重壓；中途打斷後自動清掉舊片段；缺圖時用淡墨剪影代替不會當掉；片尾、印章文字、配樂情緒改由 `script.json` 設定，不再寫死 `s9`、「媽祖」。
- **沒金鑰也能做**：`tts.py --edge`（免費台灣腔）、`--voxcpm`（老師克隆聲音）、`--placeholder`（espeak 佔位，只能試做）。

## 檔案

| 檔案 | 用途 |
|---|---|
| `scripts/engine.py` | 引擎：繪圖元件、場景基底、通用場景、題字字幕、轉場、旁白處理、配樂、檢查、輸出 |
| `scripts/build.py` | 指令入口：`check`／`audio`／`stills`／`cover`／`draft`／`video`／`encode` |
| `scripts/tts.py` | 逐句 Gemini TTS；額度用完自動換模型，記錄在 `tts/models.json`；`--list`、`--placeholder` |
| `scripts/scenes_example.py` | 白沙屯範例的手寫場景（複製成 `scenes.py` 改寫） |
| `scripts/requirements.txt` | `numpy pillow scipy fonttools google-genai` |
| `references/script_example.json` | 旁白稿與分鏡格式範例（白沙屯，搭配 `scenes_example.py`） |
| `references/script_preset_example.json` | 只用通用場景的範例（赤壁夜遊，不需要 `scenes.py`） |
| `references/lessons.md` | 渲染架構與檢查規則（**動工前必讀**） |

## script.json 欄位

| 欄位 | 說明 |
|---|---|
| `title`／`subtitle` | 片名、副標（片頭） |
| `seal_text` | 印章文字（2 或 4 字），片頭、題字、片尾共用 |
| `ending_lines` | 片尾直書欄（由右而左）；用通用片尾時才需要 |
| `style`／`voice`／`tts_models` | TTS 語氣說明、聲音（預設 Charon）、模型優先順序 |
| `output_dir`／`output_name`／`max_mb` | 輸出位置（相對專案資料夾）、檔名、大小上限（預設 20） |
| `font` | 指定字型路徑（可省略，自動尋找） |
| `scenes[].id`／`tag`／`seal`／`lines` | 幕 id、右上直書題字、題字下是否蓋印、旁白句子 |
| `scenes[].mood` | 平穩／哀傷／沉重／行進／高潮／莊嚴／歡欣／片尾，或自訂 dict |
| `scenes[].preset` | 沒有手寫場景時用：山水／江河／海／村落／夜；可加 `sun`、`boat`、`storm` |

最後一幕自動當片尾（停留 7.5 秒）。

## 標準流程（兩個 🛑 關卡必須停下等使用者）

### 1. 收件
確認：主題、旁白稿是否代寫、聲音（預設 Gemini TTS／Charon＋語氣說明）、畫面重點、輸出位置與大小上限（預設 20MB）。
- **金鑰只在對話中取得，執行時用環境變數 `GEMINI_API_KEY` 傳入，絕不寫進任何檔案。**
- 建立專案資料夾 `製作檔/`，安裝套件 `pip install -r scripts/requirements.txt`。指令都在 `製作檔/` 裡執行，程式可以不用複製：
  ```bash
  cd 製作檔 && python <skill>/scripts/build.py check
  ```
  （Windows 指令前加 `set PYTHONIOENCODING=utf-8`。）

### 2. 旁白稿與分鏡 → 🛑 STOP 1
- 先查證史實；有爭議的年代、數字標註「常見說法」，在確認時提醒使用者。
- 產出：片名、每幕的畫面描述、右上直書題字、是否蓋印、配樂情緒，以及完整旁白稿。
- 用表格呈現分鏡，**等使用者確認後才開始製作**。使用者改片名時，檢查旁白是否需要補一句呼應。
- 確認後寫入 `製作檔/script.json`，**馬上跑 `build.py check`**（缺字、直書符號、字幕太長在這一步就能抓到）。

### 3. 逐句配音
```bash
GEMINI_API_KEY='<金鑰>' python tts.py          # 背景執行，一句約 1 分鐘
python tts.py --list                           # 先看這把金鑰能用哪些 TTS 模型
python tts.py s3_1                             # 只重做單句
```
- 把使用者指定的模型放在 `tts_models` 第一順位。免費額度每個模型每天約 10 次，429 時自動換下一個模型。
- **完成後依 `tts/models.json` 回報哪些句子用了哪個模型**（音色可能不一致）。
- 還沒拿到金鑰時可先 `python tts.py --placeholder` 做時間軸與畫面；之後正式跑 `tts.py` 會自動覆蓋佔位句。
- **使用者沒有金鑰時的替代方案**（交付時要說明用的是哪一種）：
  - `python tts.py --edge`：微軟 Edge 免費台灣腔聲音（`edge_voice` 預設 zh-TW-YunJheNeural 男聲），免金鑰，但不能指定語氣；需要能連外網（部分雲端環境會擋）。
  - `python tts.py --voxcpm`：老師自己的克隆聲音（VoxCPM2，參考檔 `voxcpm_ref`），在已安裝 voxcpm 的電腦上執行。
  - 申請 Gemini 金鑰：Google AI Studio → Get API key → Create API key，免費。

### 4. 旁白處理、時間軸、配樂
```bash
python build.py audio
```
- 清除頭尾雜訊突波、壓短過長停頓、統一音量並柔性限幅；每幕時間依實際長度排；字幕依停頓切段。
- 配樂依每幕 `mood` 合成，旁白出現時自動壓低；混音後做兩階段 loudnorm（-16 LUFS）。

### 5. 畫面設計與截圖檢查
- 先用通用場景跑一次 `python build.py stills`，給自己（或使用者）看節奏。
- 重點幕再寫進 `scenes.py`（參考 `scenes_example.py`，`from engine import *` 就能用所有元件）；`SCENES` 沒列的幕繼續用通用場景。
- 需要人物、神像等細緻圖像時，用 `openai_image_gen` skill 生成「水墨風、透明背景、只有朱紅點綴」的圖，放進 `製作檔/assets/`，以 `load_img()`／`put_img()` 合成。
- `python build.py stills [幕id…]` 截圖（自動避開轉場）；對照 lessons.md 自己檢查一輪，再跑 `check`。

### 6. 初版輸出（單次快速壓縮）
```bash
python build.py draft && python build.py check
```
- 依 CPU 核心數平行渲染，veryfast＋CRF 單次壓縮。修改過程中的每次重新輸出都用初版模式。
- 交付時說明：規格、片長、檔案大小、`check` 結果，以及**AI 聽不到聲音、需要使用者試聽**的部分。

### 7. 修改
依使用者回饋修改，用 `python build.py stills <幕id>` 局部檢查。使用者要確認封面時跑 `python build.py cover`（預設取片頭印章蓋上後、轉場前的一格）。

### 8. 確定版 → 🛑 STOP 2
使用者明確說「確定版／定稿」後才執行：
```bash
python build.py video && python build.py check
```
- 依片長算位元率兩階段壓縮；超過上限自動降位元率重壓一次。只想重壓不重渲染時用 `encode`。
- 驗證：`check` 會列出 ffprobe 規格與大小；另抽樣畫面確認。

### 9. 後續（使用者要求才做）
- 粉專貼文：套用 `yijun_post_style`，可加「本片由 Claude 製作」。
- YouTube 上架：瀏覽器上傳工具上限 10MB，影片需由使用者拖曳進 YouTube Studio，其餘欄位（標題、說明含章節時間碼、縮圖、標籤、排程）由 AI 填寫，按下發布前先截圖確認。「AI 使用」揭露欄位交給使用者決定。
- 教學網頁：套用 `ijun_tool_intro_deploy`，放在 `/media/<slug>/`。

## 不可違反的規則
- 只用墨色與少量朱紅（火光、太陽、梅花、印章、香火紅點）。
- 金鑰不寫進檔案；不編造使用者沒說過的引言或史實。
- 佔位配音（placeholder）只能內部試做，不能當成品交付。
- 初版不做兩階段壓縮；確定版才控制檔案大小。

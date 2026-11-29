---
name: guwen-3d-game
description: 把任何一課國文課文做成 3D 闖關閱讀遊戲（Three.js，每課通用）。說「做 3D 教學遊戲」「3D 遊戲」「闖關遊戲」「課文做成遊戲」「沉浸式閱讀遊戲」「走進課文」「game3d」時使用。
---

# 國文 3D 闖關遊戲：通用做法（v0.2）

> 參考來源：一位老師的〈鳥〉遊戲 SKILL（edu_3d_game_workflow）。保留它的四步流程與自動檢查精神，
> 改成「**一套共用引擎 + 每課一份 lesson.js**」，換課只寫內容，不重寫程式。
> 第一個實作：〈兒時記趣〉`guwen-site/courses/book1/l07-jiqu/game3d/`（設計書 `cuidu-video-skills/guwen3d/l07-jiqu-design.md`）。
> 回覆老師一律用中文、白話、不用技術術語。任何要花錢的東西先問老師（她不綁信用卡）。

## 開始前：要用到的兩個倉庫

1. `charyvalis/guwen-site`：共用引擎與每課遊戲成品（給學生玩的東西都在這裡）。
2. `charyvalis/cuidu-video-skills`：本技能的工具，在 `guwen3d/`：`check.py`、`compose.py`、每課設計書、`README.md`（重新打包 Three.js）。

### 先問老師（缺的才問，一次問完）
- 哪一冊哪一課？課文用網站講義版本還是課本？
- 這課想讓學生特別讀懂什麼（寫作手法、情緒轉折、某幾句譬喻）？
- 收集物名稱、畫風有沒有偏好（沒有就給三種草圖讓她選）。

## 0. 核心原則

1. **每個互動都要回答一個教學問題**：學生做完這個動作，會更理解哪一句課文？答不出來就刪掉這個互動。
   寫進資料：每一關必填 `why`（教學問題），每題必填 `evidence`（課文依據），`check.py data` 會擋。
2. **課文原文不改字**；與 `source.txt` 有差異就列給老師確認。字音一律以教育部《國語辭典簡編本》為準；查不到就用老師講義、或問老師，不自己判斷。
3. **一套引擎，每課一份資料**：新課只寫 `lesson.js`（課文、關卡、題目、場景），引擎與工具都共用。
4. **不靠外部網站也能跑**：Three.js 打包在本站（學校網路常擋 CDN）；全部是一般 `<script>`，雙擊 file:// 也能玩；模型、配樂、音效都能用程式產生。
5. **避免傷人的設計**：不拿外表、身材、性別開玩笑；課文中的暴力情節如實寫在課文裡，但畫面不呈現（〈兒時記趣〉鞭打蝦蟆只演到把蝦蟆趕走），並留評鑑題讓學生討論。
6. **狀態詞要精準**：Created locally／Integrated／Deployed／Verified live，未驗證的項目要列出來。

## 1. 檔案結構

```
guwen-site/assets/guwen3d/          共用引擎（每一課共用，不要複製到課程資料夾）
  three.min.js                      Three.js r160，打包成全域 THREE（重新打包方法見 cuidu-video-skills/guwen3d/README.md）
  engine.js                         渲染、ENV 光影、移動與搖桿、HUD、對話框、題型、互動元件、存檔、證書、配樂、除錯鉤子
  engine.css
guwen-site/courses/bookN/lXX-xxx/game3d/
  index.html                        只引用引擎 + lesson.js（照抄〈兒時記趣〉那份，改標題即可）
  lesson.js                         這一課的全部內容
  source.txt                        老師確認的課文（text 檢查用）
  music/*.mp3                       配樂（compose.py 產生，或老師提供）
cuidu-video-skills/guwen3d/
  check.py                          檢查工具：data／text／play／touch／perf／all
  compose.py                        五聲音階配樂產生器
  SKILL.md                          本文件
  lXX-xxx-design.md                 每課的設計書（先寫、先給老師看）
```

## 2. 四個步驟

### 01 讀懂教材：從課文原句出發
1. 從本站講義（`courses/.../static.html`）取課文，存成 `game3d/source.txt`，**請老師確認版本**。
2. 依文意切段，每段決定是「關卡（有題目）」或「劇情站（`kind:'story'`，只讀課文）」。
3. 找出每段的**閱讀關鍵**（寫作手法、轉折、情緒、對照），這是挑互動元件的依據。
4. 需要注音的字依簡編本；本環境若連不到簡編本，用老師講義的注音並列給老師確認。
5. 寫設計書 `cuidu-video-skills/guwen3d/lXX-xxx-design.md`（關卡表、題目、美術、配樂、待確認清單）給老師確認後才實作。

### 02 設計互動：讓動作回到文意
1. 先列「場景 × 任務 × 互動 × 閱讀目標」對照表；互動從第 3 節元件庫挑，元件不夠才在 engine.js 新增。
2. 每關 2～3 題，PIRLS **四個理解歷程**都要出現（只有這四個）：
   `提取訊息`、`直接推論`、`詮釋整合`、`比較評估`。
3. 每題必填 `evidence`：必須逐字出現在本關或前面各關的 `text`；跨句用「；」或「……」分隔，每段都要逐字出現。
4. 題型：`choice`、`tf`、`multi`、`fill`、`match`（卡片可帶 `sound`）、`order`。
   - choice 正解位置由引擎平均分配到 A–D（不要手排）；選項長度要相近（check 會警告「正解明顯最長」）。
   - 同一關不連續 3 題同題型；全課至少 5 種題型。
5. 答錯：扣體力（預設 25）並顯示指回課文的提示（不直接給答案）；體力歸零重玩該關。
   收集物與稱號規則以 engine.js 實際行為為準，設計書與本文件寫法要一致（〈兒時記趣〉是「趣印」），結局依比例給稱號、產生證書。

### 03 建立世界：場景、模型與聲音
1. **場景**：`lesson.buildWorld(api)` 用 `api.props` 的程式化低多邊形模型搭場景，回傳世界物件 `W`（見第 4 節）。
   光影用 ENV 預設（summerDay、afternoon、dusk、summerNight、lampNight、dawn、noon、winter），每站 `env` 指定，換站自動插值；可在 `lesson.env` 覆寫數值。
2. **模型**：先用程式化模型（不需 Blender、沒有授權問題）。大片草叢用 `props.grassField()`（合成一個 InstancedMesh，低階設備也順）。
   需要更精緻時再用 Blender 做 glb（單檔 < 1 MB，+Y 朝上、面向 −Z、原點在腳底）。
3. **配樂**：`python cuidu-video-skills/guwen3d/compose.py guwen-site/courses/.../game3d/music`（需 numpy、ffmpeg），依 `TRACKS` 設定（速度、調式、樂器、亂數種子）自動作曲，輸出可無縫循環的 mp3。
   換課要換情緒就改 `TRACKS`。老師想用真實錄音時，用 CC0 來源下載，檔名對上 `lesson.music.tracks`，來源寫進設計書。
   重點音效時呼叫 `api.MUSIC.duck(true/false)` 壓低配樂。預設音量 0.2，右上可關。
4. **操作**（引擎內建）：電腦 WASD／方向鍵＋拖曳轉頭、E/Enter 互動、空白鍵按住、C 蹲下；觸控左下類比搖桿＋拖畫面轉頭；畫面高度跟著 visualViewport。

### 04 做完再驗證：把品質寫進流程
先完成一兩關給老師試玩，確認方向後再擴充全篇。`pip install playwright` 並 `playwright install chromium` 後，在 guwen-site 資料夾裡執行：

```
cd guwen-site
python ../cuidu-video-skills/guwen3d/check.py all courses/bookN/lXX-xxx/game3d
```

（check.py 會往上找 `assets/guwen3d/engine.js`，所以遊戲資料夾一定要在 guwen-site 裡。）

| 子命令 | 檢查內容 |
|---|---|
| `data` | 載入無錯誤、無 404；`id`＝索引；題號連續；各題型欄位合法；每關有 `why`；每題有 `evidence` 且逐字出現在課文；PIRLS 四歷程齊全；choice 位置 15%～35%；正解是否明顯最長；引用檔案存在；載入總量 |
| `text` | 每站 `text` 與 `source.txt` 逐字一致（去標點）；不一致列出差異字，請老師確認後才能用 `--map` 記錄異體 |
| `play` | **依題目資料自動玩完整場**：真的走到每個 ◆、完成每個互動元件、答錯一次確認扣血與提示、連續答錯確認體力歸零重玩、跑到結局、產生並下載證書、重新整理後解鎖仍在、清除紀錄後解鎖消失；截圖存 `QA/` |
| `touch` | 手機直／橫向，以真實觸控事件測：搖桿在畫面內、推到底與推一點點速度不同、放開即停且鈕回正、拖曳轉視角、`--appH` 正確、頁面不能捲動 |
| `perf` | 4× CPU 降速時各關 FPS；沒有 GPU（軟體繪圖）時只警告，有 GPU 時低於 30 FPS 算失敗 |

截圖（`QA/`，不進 git）一定要**目視**：場景是否看得清楚、HUD 是否遮擋、證書版面。
自動檢查**不涵蓋**：聲音好不好聽、iPad Safari 工具列收放（須真機）、實體 GPU 設備的幀率。這些列在回報的「未驗證項目」。

### 05 上線
老師確認後，guwen-site 開分支 → PR → 預覽確認 → **當天合併上線，不留 PR 到隔天**。設計書同步推到 cuidu-video-skills。回報附網址與 QR code。

## 3. 互動元件庫（engine.js 的 `MECH`）

每站 `mechanic: { type, ... }`。共同選項：`view: [x, z, yaw, pitch]` 開始前把玩家移到最佳位置、`viewAt: [x, y, z]` 看向哪裡。
站的 `mechFirst: true` 表示先演互動、再讀課文（適合「先發生事件，再讀原文」）。

| type | 動作 | 對應閱讀目標 | 主要欄位 | 用在〈兒時記趣〉 |
|---|---|---|---|---|
| `inspect` 細察 | 走到閃光處按「細看」，看清細節卡 | 擷取細節、觀察描寫 | `targets:[{pos,label,note}]` | 明察秋毫 |
| `imagine` 想像之眼 | 按住「想像」，實景變成想像；可要求抬頭 | 譬喻、聯想（本體↔喻體） | `need`、`lookUp`、`stiff`；世界提供 `W.imagine(blend)` | 群鶴舞空、項為之強 |
| `gentle` 徐 | 按住要輕要慢，力道保持在綠色區間 | 動詞、副詞的精確意義 | `zone`、`max`、`need`；世界提供 `W.gentle(v, prog)` | 徐噴以煙 |
| `crouch` 蹲 | 到指定地點蹲下、保持不動，出現想像標籤 | 視角轉換、類疊、誇飾 | `at`、`eye`、`hold`、`labels:[{pos,text,sub}]` | 蹲其身，使與臺齊 |
| `cutscene` 過場 | 演出一段事件（鏡頭、震動、音效） | 情節、情緒轉折 | `run`：世界裡的函式名 | 龐然大物 |

新增元件要寫清楚：動作、對應閱讀目標、成功／失敗條件、觸控時怎麼操作，並在 `check.py` 的 `run_mech` 加上自動操作方法，再把新元件補進本表。

## 4. lesson.js 格式

```js
window.LESSON = {
  id: 'l07-jiqu', title: '兒時記趣', subtitle: '…',
  saveKey: 'g3d-l07-jiqu-v1',            // 每課不同
  teacherPassword: 'jiqu',               // 關卡選單解鎖全部關卡
  collect: { name: '趣印', icon: '趣' },
  grades: [[.9,'物外之趣大師'],[.7,'明察秋毫'],[.45,'神遊小童'],[0,'初入花臺']],
  cert: { title: '…', line: '…' }, endText: '…', credits: '…',
  music: { base: 'music/', title: 'title', ending: 'ending', tracks: { title: 'title.mp3', … }, map: [[起始站號, 曲名], …] },
  area: { x0, x1, z0, z1 },              // 可走範圍（站內 area 可覆寫）
  stations: [
    { id: 0, kind: 'story', intro: true, name, para, env, spawn: [x, z, yaw, pitch], text },   // intro：導言，不比對課文
    { id: 1, name, para, env, spawn, target: [x, y, z], prompt, quest, obj,
      text: '課文原文，重點用 <em>…</em>', why: '這一關的教學問題',
      mechanic: { type: 'inspect', … },
      steps: [ { type: 'choice', level: '提取訊息', q, options: [4 個], answer: 0, hint, evidence } ] },
  ],
  buildWorld(api) { … return W; },       // W: blocks、lampPos、onStation(i)、update(dt,t)、imagine()、gentle()、過場函式…
};
```

引擎自動補：`qn`（第幾關）、`no`（連續題號）、choice 的 `pos`。除錯鉤子 `window.__g3d` 不可刪（check.py 依賴它）。

## 5. 驗收標準（全部達成才說 Created locally）

1. `check.py all` 全數通過；警告逐項處理或說明。
2. 每關 `why`、每題題目與 `evidence` 經老師確認。
3. 注音依簡編本（或老師講義），無法查證的已列給老師。
4. 雙擊 file:// 與本站網址都能玩；`QA/` 截圖已目視。
5. 配樂與模型來源、授權寫在設計書。
6. 回報附：檢查結果、截圖、未驗證項目（聲音、iPad 真機、實體 GPU 幀率）。

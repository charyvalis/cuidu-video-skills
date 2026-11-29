# 分鏡檔 storyboard.json 欄位

```json
{
 "title": "七年三班 校外教學",
 "aspect": "16:9",            // 16:9 橫式｜9:16 直式（Reels）｜1:1 方形
 "music": null,               // 音樂檔路徑（相對分鏡檔）；null = 內建合成配樂
 "music_mood": "warm",        // 合成配樂風格：warm 溫暖｜bright 輕快｜calm 安靜｜nostalgic 懷舊（小調，適合畢業）
 "music_volume": 0.85,
 "style": {
  "photo_seconds": 6.0,       // 每張預設秒數
  "transition": 1.0,          // 交叉淡化秒數
  "kenburns": 0.10,           // 推拉幅度，0 = 靜止
  "caption_size": 1.0,        // 字幕大小倍數
  "caption_position": "bottom", // bottom｜top
  "caption_box": true,        // 字幕底下半透明漸層
  "title_seconds": 5.0, "chapter_seconds": 3.5, "end_seconds": 5.0,
  "paper_color": [246, 241, 230], // 卡片用紙色底時的顏色
  "text_color": [255, 255, 255],
  "font": null,               // 字型檔路徑；null = 自動找（Mac 蘋方、Windows 微軟正黑）
  "fps": 25
 },
 "scenes": [
  {"type": "title", "text": "校外教學", "sub": "七年三班｜2026.11.03"},
  {"type": "chapter", "text": "第一站　植物園", "sub": "上午 9:30"},
  {"type": "photo", "file": "照片/IMG_0001.jpg", "caption": "出發囉！"},
  {"type": "photo", "file": "照片/IMG_0002.jpg", "caption": "", "seconds": 4},
  {"type": "photo", "file": "照片/IMG_0003.jpg", "caption": "找到比教室還高的樹",
   "motion": "in", "focus": [0.4, 0.3]},
  {"type": "photo", "file": "照片/IMG_0050.jpg", "caption": "我們的三班", "motion": "out", "seconds": 8},
  {"type": "end", "text": "謝謝觀看", "sub": "感謝家長志工協助"}
 ]
}
```

## 場景

| type | 說明 | 欄位 |
|---|---|---|
| `title` | 片頭 | `text`、`sub`、`background`（照片路徑或 `"paper"`；預設用下一張照片模糊當底） |
| `chapter` | 章節卡 | 同上 |
| `quote` | 文字卡（溫馨短句，段落之間用） | `text`（可用 `\n` 換行）、`sub`、`background`（`"paper"` 紙色底最溫馨） |
| `photo` | 照片 | `file`、`caption`、`seconds`、`motion`、`focus`、`kenburns`、`blur` |
| `end` | 片尾（不淡出，停在最後） | `text`、`sub`、`background`（預設最後一張照片） |

## motion（鏡頭）

`in` 推近｜`out` 拉遠｜`left`／`right` 左右平移｜`up`／`down` 上下平移｜`none` 靜止。
沒填就自動輪流。推近時朝 `focus` 推（[x, y]，0～1）。

## 字幕

- `\n` 可以手動換行；沒有的話自動換行並平均每行長度。
- 直式 9:16 的字幕放在畫面約 70% 高度，避開 Reels 下方按鈕與說明文字。

## blur（個資馬賽克）

班服上的學號、桌上的名牌等，在照片上打馬賽克：
`"blur": [[x0, y0, x1, y1], ...]`，0～1 比例座標（左上 0,0）。

找座標的方法：把照片疊上 10% 格線（或只裁下半部放大）用 Read 看，框要比字再大一圈。
全身合照的學號縮到影片裡通常看不清楚，自拍、近拍一定要處理。

## transition（進場轉場）

每個場景都可以設 `"transition"`，決定「從上一個場景換到這個場景」的方式：

| 值 | 效果 | 適合 |
|---|---|---|
| `fade` | 交叉淡化（預設） | 大部分 |
| `white` | 淡到白再淡入 | 進入新段落、文字卡 |
| `black` | 淡到黑再淡入 | 片尾、午休這種段落 |
| `push_left` | 新畫面從右邊推進來 | 同一段裡換場景 |
| `push_up` | 新畫面從下面推上來 | 偶爾變化 |
| `wipe` | 柔邊由左往右擦過去 | 同一段裡換場景 |
| `zoom` | 新畫面緩慢放大淡入 | 段落最後一張、重要照片 |

原則：fade 為主，其他輪流穿插，同一種不要連續兩次；不用旋轉、彈跳、閃白連發。

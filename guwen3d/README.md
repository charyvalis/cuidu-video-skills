# tools/guwen3d：3D 闖關閱讀遊戲工具

做法與資料格式見同資料夾 `SKILL.md`；老師版說明見 `使用說明.md`。
以下指令都在 guwen-site 資料夾裡執行，工具放在旁邊的 cuidu-video-skills。

| 檔案 | 用途 |
|---|---|
| `check.py` | 自動檢查：`python ../cuidu-video-skills/guwen3d/check.py all courses/book1/l07-jiqu/game3d`（需 `pip install playwright`） |
| `compose.py` | 五聲音階配樂：`python ../cuidu-video-skills/guwen3d/compose.py courses/book1/l07-jiqu/game3d/music`（需 numpy、ffmpeg） |

## 重新打包 three.min.js

引擎用 Three.js r160，打包成一般 `<script>` 可用的全域 `THREE`（不用 ES module，雙擊 file:// 才能玩）：

```
mkdir /tmp/g3dbuild && cd /tmp/g3dbuild && npm init -y && npm i three@0.160.0 esbuild
echo "export * from 'three';" > entry.js
npx esbuild entry.js --bundle --format=iife --global-name=THREE --minify --legal-comments=none --outfile=three.min.js
```

把輸出檔開頭加一行授權註解後，放到 `guwen-site/assets/guwen3d/three.min.js`；授權全文在同資料夾 `THREE-LICENSE.txt`（MIT）。
升級版本前，先在本機跑 `check.py all` 確認沒有壞掉。

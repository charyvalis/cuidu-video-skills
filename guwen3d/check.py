"""國文 3D 闖關遊戲：自動檢查工具（每一課通用）。

用法：
  python ../cuidu-video-skills/guwen3d/check.py data  <遊戲資料夾>        資料格式、題目、課文依據、檔案
  python ../cuidu-video-skills/guwen3d/check.py text  <遊戲資料夾> [--source source.txt] [--map 遊戲字=來源字,…]
  python ../cuidu-video-skills/guwen3d/check.py play  <遊戲資料夾>        自動玩完整場（含答錯扣血、體力歸零重玩、證書、解鎖）
  python ../cuidu-video-skills/guwen3d/check.py touch <遊戲資料夾>        手機直／橫向觸控搖桿與版面
  python ../cuidu-video-skills/guwen3d/check.py perf  <遊戲資料夾>        4× CPU 降速時的幀率（模擬學校 Chromebook）
  python ../cuidu-video-skills/guwen3d/check.py all   <遊戲資料夾>
共同選項：--headed（顯示瀏覽器）、--port 8799
需要：pip install playwright（瀏覽器：playwright install chromium，或設定 G3D_CHROME 指向 Chrome/Chromium 執行檔）
截圖存到 <遊戲資料夾>/QA/（已列入 .gitignore，不上傳）。有失敗時 exit code 1。
"""
import argparse, contextlib, difflib, glob, http.server, json, os, re, socketserver, sys, threading, time
from pathlib import Path

LEVELS = ['提取訊息', '直接推論', '詮釋整合', '比較評估']


class Report:
    def __init__(self, name):
        self.name, self.fails, self.warns, self.notes = name, [], [], []

    def ok(self, cond, msg):
        if not cond:
            self.fails.append(msg)
        return cond

    def show(self):
        print(f'\n══ {self.name} ══')
        for n in self.notes: print('資訊：', n)
        for w in self.warns: print('警告：', w)
        for f in self.fails: print('失敗：', f)
        print('結果：', '通過' if not self.fails else f'{len(self.fails)} 項失敗')
        return not self.fails


def site_root(game):
    p = game.resolve()
    for d in [p, *p.parents]:
        if (d / 'assets' / 'guwen3d' / 'engine.js').exists():
            return d
    sys.exit('找不到 assets/guwen3d/engine.js（遊戲資料夾要在網站資料夾裡）')


@contextlib.contextmanager
def serve(root, port):
    class Q(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k): super().__init__(*a, directory=str(root), **k)
        def log_message(self, *a): pass
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(('127.0.0.1', port), Q)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f'http://127.0.0.1:{port}'
    finally:
        srv.shutdown()


def launch(p, headed):
    args = ['--ignore-gpu-blocklist', '--enable-unsafe-swiftshader', '--autoplay-policy=no-user-gesture-required']
    exe = os.environ.get('G3D_CHROME')
    if not exe:
        try:
            return p.chromium.launch(headless=not headed, args=args)
        except Exception:
            found = sorted(glob.glob('/opt/pw-browsers/chromium-*/chrome-linux*/chrome'))
            exe = found[-1] if found else None
    return p.chromium.launch(headless=not headed, args=args, executable_path=exe)


class Game:
    """開啟遊戲頁、收集錯誤，提供操作工具。"""

    def __init__(self, browser, url, rep, **ctx):
        self.ctx = browser.new_context(**ctx)
        self.pg = self.ctx.new_page()
        self.rep, self.errors = rep, []
        self.pg.on('pageerror', lambda e: self.errors.append(f'pageerror：{e}'))
        self.pg.on('console', lambda m: m.type == 'error' and 'Failed to load resource' not in m.text and self.errors.append(f'console error：{m.text}'))
        self.pg.on('response', lambda r: r.status >= 400 and not r.url.endswith('favicon.ico') and self.errors.append(f'檔案讀取失敗 {r.status}：{r.url}'))
        self.pg.goto(url)
        self.pg.wait_for_function("document.querySelector('#loading')?.classList.contains('done') && window.__g3d", timeout=90000)

    def ev(self, js, arg=None):
        return self.pg.evaluate(js, arg)

    def phase(self):
        return self.ev('__g3d.phase')

    def wait_phase(self, want, timeout=30):
        t0 = time.time()
        while time.time() - t0 < timeout:
            ph = self.phase()
            if ph in want:
                return ph
            time.sleep(.1)
        raise TimeoutError(f'等不到階段 {want}（目前 {self.phase()}，第 {self.ev("__g3d.G.station")} 站）')

    def click(self, sel, timeout=15000):
        self.pg.locator(sel).first.click(timeout=timeout)

    def close(self):
        for e in self.errors:
            self.rep.fails.append(e)
        self.ctx.close()


# ───────────────────────── data ─────────────────────────
DATA_JS = r"""
(LEVELS) => {
  const B = window.__g3d, ST = B.ST, L = B.L, errs = [], warn = [];
  const E = m => errs.push(m), W = m => warn.push(m);
  const strip = s => (s || '').replace(/<[^>]+>/g, '');
  let no = 0, cum = ''; const choices = [], typeCount = {}, levelCount = {}, files = new Set();
  for (const k of ['id', 'title', 'saveKey', 'teacherPassword', 'collect', 'grades', 'stations']) if (!L[k]) E(`LESSON 缺 ${k}`);
  if (L.music) Object.values(L.music.tracks || {}).forEach(f => files.add((L.music.base || 'music/') + f));
  ST.forEach((s, i) => {
    if (s.id !== i) E(`ST[${i}].id=${s.id} 不等於索引`);
    if (!s.name) E(`第${i}站 缺 name`);
    if (!s.text || !strip(s.text).trim()) E(`第${i}站 缺 text`);
    if (!s.intro) cum += strip(s.text);
    if (!s.steps) { if (s.kind !== 'story') E(`第${i}站 沒有 steps 也不是 story`); return; }
    for (const k of ['quest', 'prompt', 'target', 'para', 'why']) if (!s[k]) E(`第${i}站 缺 ${k}${k === 'why' ? '（這一關要回答的教學問題）' : ''}`);
    if (s.mechanic && !B.MECH[s.mechanic.type]) E(`第${i}站 互動元件「${s.mechanic.type}」不存在`);
    if (s.steps.length < 2 || s.steps.length > 4) W(`第${i}站 題數 ${s.steps.length}（建議 2～3）`);
    let run = 1;
    s.steps.forEach((q, j) => {
      const t = q.type, tag = `第${i}站第${j + 1}題(${t})`;
      typeCount[t] = (typeCount[t] || 0) + 1; levelCount[q.level] = (levelCount[q.level] || 0) + 1;
      if (j && s.steps[j - 1].type === t) { run++; if (run >= 3) W(`${tag} 同關連續 3 題同題型`); } else run = 1;
      if (q.no !== ++no) E(`${tag} 題號 ${q.no} 不連續（應為 ${no}）`);
      for (const k of ['level', 'q', 'hint', 'evidence']) if (!q[k]) E(`${tag} 缺 ${k}`);
      if (q.level && !LEVELS.includes(q.level)) E(`${tag} level「${q.level}」不是 PIRLS 四歷程（${LEVELS.join('／')}）`);
      if (q.hint && /答案是|正確答案/.test(q.hint)) W(`${tag} hint 疑似直接給答案`);
      if (q.evidence) q.evidence.split(/；|……/).filter(Boolean).forEach(f => { if (!cum.includes(f)) E(`${tag} 課文依據「${f}」不在本站或之前各站的課文中`); });
      const has = (a, v) => a && a.includes(v);
      if (t === 'choice') {
        if (!q.options || q.options.length !== 4) E(`${tag} options 應為 4 個`);
        else if (!(q.answer >= 0 && q.answer < 4)) E(`${tag} answer 超出範圍`);
        else {
          choices.push(q);
          const Ls = q.options.map(o => strip(o).length), a = Ls[q.answer];
          if (a === Math.max(...Ls) && Ls.filter(x => x === a).length === 1 && a - Math.min(...Ls) > 8) W(`${tag} 正解明顯最長（${a} 字 vs 最短 ${Math.min(...Ls)} 字）`);
        }
      } else if (t === 'tf') { if (typeof q.answer !== 'boolean') E(`${tag} answer 應為 true/false`); }
      else if (t === 'multi') { if (!Array.isArray(q.answer) || !q.options || q.options.length < 4 || q.answer.some(x => x >= q.options.length)) E(`${tag} multi 答案不合法`); if (!/全部/.test(q.q)) W(`${tag} 題幹要寫「選出全部」`); }
      else if (t === 'fill') { if ((q.sentence || '').split('＿').length !== 2) E(`${tag} sentence 需恰有 1 個「＿」`); if (!has(q.tiles, q.answer)) E(`${tag} answer 不在 tiles`); }
      else if (t === 'match') {
        const id = c => typeof c === 'string' ? c : c.id, ids = (q.cards || []).map(id);
        if (!ids.length || ids.some(c => !(c in (q.answer || {})))) E(`${tag} cards 與 answer 不對應`);
        if (Object.values(q.answer || {}).some(z => !has(q.zones, z))) E(`${tag} answer 的框不在 zones`);
        (q.cards || []).forEach(c => { if (c.sound && !B.SND[c.sound]) E(`${tag} 聲音「${c.sound}」不存在`); });
      } else if (t === 'order') { if (!q.items || q.items.length < 2 || !q.labels || q.labels.length !== 2) E(`${tag} order 需 items 與 labels[2]`); }
      else E(`${tag} 未知題型（引擎支援 choice／tf／multi／fill／match／order）`);
    });
  });
  const pos = [0, 0, 0, 0];
  choices.forEach(q => { if (q.pos == null) E(`choice 缺 pos（第${q.no}題）`); else pos[q.pos]++; });
  if (choices.length >= 8) pos.forEach((n, k) => { const r = n / choices.length; if (r < .15 || r > .35) E(`choice 正解位置 ${'ABCD'[k]} 占 ${(r * 100).toFixed(0)}%（應 15%～35%）`); });
  if (Object.keys(typeCount).length < 5) W(`只用了 ${Object.keys(typeCount).length} 種題型（建議 ≥5）`);
  LEVELS.forEach(l => { if (!levelCount[l]) E(`PIRLS「${l}」沒有出現`); });
  return { errs, warn, summary: { stations: ST.length, levels: ST.filter(s => s.steps).length, questions: no, typeCount, levelCount, choicePos: pos.join('/') }, files: [...files] };
}
"""


def cmd_data(browser, base, game, rel, a):
    rep = Report('data：資料與題目')
    g = Game(browser, f'{base}/{rel}/index.html', rep, viewport={'width': 1280, 'height': 720})
    r = g.ev(DATA_JS, LEVELS)
    rep.fails += r['errs']; rep.warns += r['warn']
    rep.notes.append('摘要：' + json.dumps(r['summary'], ensure_ascii=False))
    for f in r['files']:
        rep.ok((game / f).exists(), f'引用的檔案不存在：{f}')
    total = sum(f.stat().st_size for f in game.rglob('*') if f.is_file() and 'QA' not in f.parts)
    eng = sum(f.stat().st_size for f in (site_root(game) / 'assets' / 'guwen3d').iterdir())
    mb = (total + eng) / 1048576
    rep.notes.append(f'首次載入檔案總量約 {mb:.1f} MB（引擎 {eng / 1048576:.1f} MB）')
    if mb > 5: rep.warns.append('首次載入超過 5 MB')
    for gl in game.rglob('*.glb'):
        rep.ok(gl.stat().st_size < 1048576, f'{gl.name} 超過 1 MB')
    g.close()
    return rep.show()


# ───────────────────────── text ─────────────────────────
PUNCT = re.compile(r'[\s，。、；：「」『』？！（）《》〈〉…—．·,.;:!?()\-]')


def cmd_text(browser, base, game, rel, a):
    rep = Report('text：課文逐字對照')
    src_path = Path(a.source) if a.source else game / 'source.txt'
    if not rep.ok(src_path.exists(), f'找不到來源檔 {src_path}（請放老師確認的課文 source.txt）'):
        return rep.show()
    mp = dict(x.split('=') for x in a.map.split(',')) if a.map else {}
    src = PUNCT.sub('', src_path.read_text(encoding='utf-8'))
    g = Game(browser, f'{base}/{rel}/index.html', rep, viewport={'width': 800, 'height': 600})
    sts = g.ev("__g3d.ST.map(s => ({id: s.id, name: s.name, intro: !!s.intro, text: s.text.replace(/<[^>]+>/g, '')}))")
    g.close()
    for s in sts:
        if s['intro']:
            rep.notes.append(f'第{s["id"]}站「{s["name"]}」是導言（intro），不比對')
            continue
        t = PUNCT.sub('', s['text'])
        for k, v in mp.items(): t = t.replace(k, v)
        if t in src:
            continue
        sm = difflib.SequenceMatcher(None, src, t, autojunk=False)
        blk = max(sm.get_matching_blocks(), key=lambda b: b.size)
        start = max(0, blk.a - blk.b)
        seg = src[start:start + len(t) + 4]
        diffs = [f'來源「{seg[i1:i2]}」↔ 遊戲「{t[j1:j2]}」' for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, seg, t, autojunk=False).get_opcodes() if op != 'equal']
        rep.fails.append(f'第{s["id"]}站「{s["name"]}」與來源不一致：' + '；'.join(diffs[:6]) + '（不可自行判斷，請老師確認）')
    if mp: rep.notes.append('已確認的異體對照：' + '、'.join(f'{k}={v}' for k, v in mp.items()))
    return rep.show()


# ───────────────────────── play ─────────────────────────
def answer(g, q, wrong=False):
    """依題目資料操作畫面作答；wrong=True 時故意答錯。"""
    t = q['type']
    if t == 'choice':
        i = q['answer'] if not wrong else (q['answer'] + 1) % 4
        g.click(f'#qpanel .opt[data-i="{i}"]')
    elif t == 'tf':
        g.click(f'#qpanel .opt[data-v="{str(q["answer"] != wrong).lower()}"]')
    elif t == 'multi':
        ans = q['answer'] if not wrong else q['answer'][:1]
        for i in ans: g.click(f'#qpanel .opt[data-i="{i}"]')
        g.click('#qpanel [data-confirm]')
    elif t == 'fill':
        v = q['answer'] if not wrong else next(x for x in q['tiles'] if x != q['answer'])
        g.click(f'#qpanel [data-tile="{v}"]'); g.click('#qpanel [data-confirm]')
    elif t == 'match':
        ids = [c if isinstance(c, str) else c['id'] for c in q['cards']]
        zones = list(q['answer'].values())
        for k, cid in enumerate(ids):
            z = q['answer'][cid] if not wrong else zones[(k + 1) % len(zones)]
            g.click(f'#qpanel [data-card="{cid}"]'); g.click(f'#qpanel .zone[data-zone="{z}"]')
        g.click('#qpanel [data-confirm]')
    elif t == 'order':
        items = q['items'] if not wrong else list(reversed(q['items']))
        for it in items: g.click(f'#qpanel [data-item="{it}"]')
        g.click('#qpanel [data-confirm]')


def near(target, spawn, d=1.0):
    tx, tz = target[0], target[2] if len(target) == 3 else target[1]
    sx, sz = spawn[0], spawn[1]
    L = max(1e-6, ((sx - tx) ** 2 + (sz - tz) ** 2) ** .5)
    return tx + (sx - tx) / L * d, tz + (sz - tz) / L * d


def run_mech(g, s, qa, rep):
    m = s['mechanic']; t = m['type']
    if t == 'inspect':
        for tg in m['targets']:
            x, z = near(tg['pos'], s['spawn'], .9)
            g.ev(f'__g3d.teleport({x}, {z})')
            g.pg.wait_for_selector('#actBtn:not(.g3d-hide)', timeout=5000)
            g.click('#actBtn'); g.click('.g3d-modal .g3d-btn')
    elif t == 'imagine':
        g.ev('(()=>{__g3d.P.pitch = .7; __g3d.hold(true)})()')
        time.sleep(1.5); g.pg.screenshot(path=str(qa / f'station-{s["id"]}-mech.png'))
        g.pg.wait_for_function('__g3d.mech === null', timeout=60000)
        g.ev('__g3d.hold(false)')
    elif t == 'gentle':
        g.ev("""(()=>{ const id = setInterval(()=>{ const m = __g3d.mech; if (__g3d.phase !== 'mech') { __g3d.hold(false); clearInterval(id); return; } if (!m || m.v === undefined) return;
          __g3d.hold(m.v < (m.zone[0] + m.zone[1]) / 2 - .05); }, 40); })()""")
        time.sleep(2.5); g.pg.screenshot(path=str(qa / f'station-{s["id"]}-mech.png'))
        g.pg.wait_for_function('__g3d.mech === null', timeout=60000)
    elif t == 'crouch':
        g.ev(f'__g3d.teleport({m["at"][0]}, {m["at"][1]}, 0, -.3)')
        g.pg.keyboard.press('KeyC')
        g.pg.wait_for_selector('.g3d-label', timeout=60000)
        time.sleep(1.5); g.pg.screenshot(path=str(qa / f'station-{s["id"]}-mech.png'))
        g.pg.wait_for_function('__g3d.mech === null', timeout=60000)
    elif t == 'cutscene':
        time.sleep(6); g.pg.screenshot(path=str(qa / f'station-{s["id"]}-mech.png'))
        g.wait_phase(['read', 'quiz'], 90)
    rep.notes.append(f'第{s["id"]}站 互動 {t} 完成')


def cmd_play(browser, base, game, rel, a):
    rep = Report('play：自動玩完整場')
    qa = game / 'QA'; qa.mkdir(exist_ok=True)
    g = Game(browser, f'{base}/{rel}/index.html', rep, viewport={'width': 1280, 'height': 720}, accept_downloads=True)
    g.pg.screenshot(path=str(qa / 'title.png'))
    g.click('#startBtn')
    ST = g.ev('__g3d.ST.map(s => JSON.parse(JSON.stringify(s, (k, v) => k.startsWith("_") ? undefined : v)))')
    last = len(ST) - 1
    try:
        _play_loop(g, ST, qa, rep, last)
    except Exception as e:
        g.pg.screenshot(path=str(qa / 'FAIL.png'))
        rep.fails.append(f'第{g.ev("__g3d.G.station")}站（階段 {g.phase()}）中斷：{str(e).splitlines()[0]}（截圖 QA/FAIL.png）')
        g.close(); return rep.show()
    _ending(g, ST, qa, rep)
    g.close()
    return rep.show()


def _play_loop(g, ST, qa, rep, last):
    tested_wrong = tested_ko = False
    i = 0
    while i <= last:
        s = ST[i]
        ph = g.wait_phase(['story', 'seek'], 60)
        rep.ok(g.ev('__g3d.G.station') == i, f'應在第{i}站，實際在第{g.ev("__g3d.G.station")}站')
        if ph == 'story':
            g.click('#dialog .g3d-btn')
        else:
            x, z = near(s['target'], s['spawn'], 1.0)
            g.ev(f'__g3d.teleport({x}, {z})')
            g.pg.wait_for_selector('#actBtn:not(.g3d-hide)', timeout=5000)
            g.pg.screenshot(path=str(qa / f'station-{i}-seek.png'))
            g.click('#actBtn')
            if s.get('mechFirst') and s.get('mechanic'):
                g.wait_phase(['mech'], 10); run_mech(g, s, qa, rep)
            g.wait_phase(['read'], 90)
            g.pg.wait_for_selector('#dialog', timeout=10000)
            g.click('#dialog .g3d-btn')
            if s.get('mechanic') and not s.get('mechFirst'):
                g.wait_phase(['mech'], 10); run_mech(g, s, qa, rep)
            g.wait_phase(['quiz'], 90)
            restarted = False
            for j, q in enumerate(s['steps']):
                g.pg.wait_for_selector('#qpanel', timeout=10000)
                if not tested_wrong:
                    hp0 = g.ev('__g3d.G.hp'); answer(g, q, wrong=True)
                    rep.ok(g.ev('__g3d.G.hp') < hp0, '答錯沒有扣體力')
                    rep.ok(g.pg.locator('#qpanel .hint').count() == 1, '答錯沒有顯示提示')
                    g.pg.screenshot(path=str(qa / 'wrong-hint.png'))
                    tested_wrong = True
                elif not tested_ko and i >= 2:
                    while g.pg.locator('#qpanel button[data-next]').count() == 0:
                        answer(g, q, wrong=True)
                    rep.ok(g.ev('__g3d.G.hp') == 0, '連續答錯後體力應歸零')
                    g.click('#qpanel button[data-next]')
                    g.wait_phase(['seek', 'story'], 20)
                    rep.ok(g.ev('__g3d.G.hp') == 100 and g.ev('__g3d.G.station') == i, '體力歸零後應重玩同一關且體力回滿')
                    rep.notes.append(f'第{i}站 體力歸零重玩：通過')
                    tested_ko = restarted = True
                    break
                answer(g, q)
                g.click('#qpanel button[data-next]')
            if restarted:
                continue
            if i < last or True:
                g.pg.wait_for_selector('.g3d-modal', timeout=10000)
                g.click('.g3d-modal .g3d-btn')
        i += 1


def _ending(g, ST, qa, rep):
    # 結局與證書
    g.pg.wait_for_selector('#certName', timeout=20000)
    n = g.ev('__g3d.G.stamps.reduce((a,b)=>a+(b||0),0)')
    total = sum(len(s.get('steps', [])) for s in ST)
    rep.notes.append(f'收集 {n} / {total}（有 2 題故意答錯，第 1 次答錯的題目不給印）')
    g.pg.fill('#certName', '測試同學')
    g.click('#certMake')
    g.pg.wait_for_selector('#certImg', timeout=5000)
    wh = g.ev("(()=>{const i=document.querySelector('#certImg');return [i.naturalWidth,i.naturalHeight]})()")
    rep.ok(wh == [1200, 840], f'證書尺寸 {wh}（應 1200×840）')
    blank = g.ev("""(()=>{const i=document.querySelector('#certImg'),c=document.createElement('canvas');c.width=120;c.height=84;const x=c.getContext('2d');x.drawImage(i,0,0,120,84);
      const d=x.getImageData(0,0,120,84).data;const s=new Set();for(let k=0;k<d.length;k+=16)s.add(d[k]>>4<<8|d[k+1]>>4<<4|d[k+2]>>4);return s.size})()""")
    rep.ok(blank > 8, '證書看起來是空白的')
    with g.pg.expect_download() as dl:
        g.click('#certDl')
    rep.ok(dl.value.suggested_filename == '測試同學.png', f'下載檔名 {dl.value.suggested_filename}')
    g.pg.screenshot(path=str(qa / 'ending.png'))
    data_url = g.ev("document.querySelector('#certImg').src")
    import base64
    (qa / 'cert.png').write_bytes(base64.b64decode(data_url.split(',', 1)[1]))
    g.pg.reload(); g.pg.wait_for_function("window.__g3d", timeout=60000)
    rep.ok(g.ev('__g3d.G.unlocked') is True, '重新整理後沒有解鎖全部關卡')
    key = g.ev('__g3d.L.saveKey')
    g.ev(f"localStorage.removeItem('{key}'); localStorage.removeItem('{key}-cert')")
    g.pg.reload(); g.pg.wait_for_function("window.__g3d", timeout=60000)
    rep.ok(g.ev('__g3d.G.unlocked') is False, '清除紀錄後仍是解鎖狀態')
    rep.notes.append('截圖：QA/title.png、station-*.png、wrong-hint.png、ending.png、cert.png（請目視）')


# ───────────────────────── touch ─────────────────────────
def touch_drag(cdp, pts, dur):
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': pts[0][0], 'y': pts[0][1]}]})
    steps = 10
    for k in range(1, steps + 1):
        x = pts[0][0] + (pts[1][0] - pts[0][0]) * k / steps; y = pts[0][1] + (pts[1][1] - pts[0][1]) * k / steps
        cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y}]}); time.sleep(.02)
    time.sleep(dur)
    cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})


def cmd_touch(browser, base, game, rel, a):
    rep = Report('touch：手機觸控')
    qa = game / 'QA'; qa.mkdir(exist_ok=True)
    for name, vp in (('portrait', (375, 812)), ('landscape', (812, 375))):
        g = Game(browser, f'{base}/{rel}/index.html', rep, viewport={'width': vp[0], 'height': vp[1]}, has_touch=True, is_mobile=True, device_scale_factor=2)
        rep.ok(g.ev("matchMedia('(pointer:coarse)').matches"), f'{name}：(pointer:coarse) 不成立')
        g.click('#startBtn')
        g.wait_phase(['story'], 20); g.click('#dialog .g3d-btn')
        g.wait_phase(['seek'], 20)
        g.ev('__g3d.teleport(0, 6, 0, 0)')
        box = g.pg.locator('#pad').bounding_box()
        rep.ok(box and box['x'] >= 0 and box['y'] >= 0 and box['x'] + box['width'] <= vp[0] and box['y'] + box['height'] <= vp[1], f'{name}：搖桿不完整在畫面內 {box}')
        cx, cy = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        cdp = g.ctx.new_cdp_session(g.pg)
        dist = lambda p0: g.ev(f'Math.hypot(__g3d.P.pos.x-({p0[0]}), __g3d.P.pos.z-({p0[1]}))')
        pos = lambda: g.ev('[__g3d.P.pos.x, __g3d.P.pos.z]')
        p0 = pos(); touch_drag(cdp, [(cx, cy), (cx, cy - box['height'])], 1.0); full = dist(p0)
        g.ev('__g3d.teleport(0, 6, 0, 0)'); p0 = pos(); touch_drag(cdp, [(cx, cy), (cx, cy - box['height'] * .2)], 1.0); half = dist(p0)
        p0 = pos(); time.sleep(.5); still = dist(p0)
        rep.notes.append(f'{name}：推到底 1 秒走 {full:.2f} m、推一點點 {half:.2f} m、放開後 {still:.2f} m')
        rep.ok(full >= 1.5, f'{name}：推到底 1 秒只走 {full:.2f} m（應 ≥1.5）')
        rep.ok(half < full * .75, f'{name}：推一點點沒有比較慢（類比搖桿）')
        rep.ok(still < .05, f'{name}：放開後還在移動')
        knob = g.ev("getComputedStyle(document.querySelector('#pad i')).transform")
        rep.ok(knob in ('none', 'matrix(1, 0, 0, 1, 0, 0)'), f'{name}：放開後搖桿沒有回正（{knob}）')
        y0 = g.ev('__g3d.P.yaw'); touch_drag(cdp, [(vp[0] * .6, vp[1] * .4), (vp[0] * .3, vp[1] * .4)], .1)
        rep.ok(abs(g.ev('__g3d.P.yaw') - y0) > .2, f'{name}：拖曳畫面沒有轉視角')
        appH = g.ev("parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--appH'))")
        rep.ok(abs(appH - vp[1]) < 2, f'{name}：--appH={appH} 與視窗高度 {vp[1]} 不符')
        rep.ok(g.ev('document.scrollingElement.scrollHeight <= innerHeight + 1'), f'{name}：頁面可以垂直捲動（可能有下方黑區）')
        g.pg.screenshot(path=str(qa / f'touch-{name}.png'))
        g.close()
    rep.notes.append('截圖：QA/touch-portrait.png、touch-landscape.png（請目視搖桿與 HUD 是否遮擋）；iPad Safari 工具列須真機確認')
    return rep.show()


# ───────────────────────── perf ─────────────────────────
def cmd_perf(browser, base, game, rel, a):
    rep = Report('perf：低階設備幀率')
    g = Game(browser, f'{base}/{rel}/index.html', rep, viewport={'width': 1280, 'height': 720})
    gl = g.ev("(()=>{const c=document.createElement('canvas').getContext('webgl2');const d=c&&c.getExtension('WEBGL_debug_renderer_info');return d?c.getParameter(d.UNMASKED_RENDERER_WEBGL):'?'})()")
    soft = bool(re.search(r'SwiftShader|llvmpipe|Software', gl, re.I))
    rep.notes.append(f'繪圖：{gl}' + ('（軟體繪圖，幀率僅供參考）' if soft else ''))
    g.click('#startBtn')
    res = {}
    for i in range(len(g.ev('__g3d.ST'))):
        if g.ev(f'__g3d.ST[{i}].steps') is None: continue
        g.ev(f'void __g3d.enterStation({i})'); time.sleep(3)
        t = g.ev(f'__g3d.ST[{i}].target'); g.ev(f'__g3d.teleport({t[0]}, {t[2] + 2})')
        if g.ev(f'__g3d.ST[{i}].mechanic?.type') == 'imagine': g.ev('__g3d.P.pitch=.7')
        cdp = g.ctx.new_cdp_session(g.pg); cdp.send('Emulation.setCPUThrottlingRate', {'rate': 4})
        time.sleep(3); res[i] = g.ev('__g3d.G.fps')
        cdp.send('Emulation.setCPUThrottlingRate', {'rate': 1})
    rep.notes.append('各關 FPS（4× CPU 降速）：' + '、'.join(f'第{k}站 {v}' for k, v in res.items()))
    low = [k for k, v in res.items() if v < 30]
    if low:
        (rep.warns if soft else rep.fails).append(f'第 {low} 站低於 30 FPS')
    g.close()
    return rep.show()


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['data', 'text', 'play', 'touch', 'perf', 'all'])
    ap.add_argument('game')
    ap.add_argument('--source'); ap.add_argument('--map')
    ap.add_argument('--port', type=int, default=8799); ap.add_argument('--headed', action='store_true')
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    game = Path(a.game).resolve(); root = site_root(game); rel = game.relative_to(root).as_posix()
    cmds = ['data', 'text', 'play', 'touch', 'perf'] if a.cmd == 'all' else [a.cmd]
    ok = True
    with serve(root, a.port) as base, sync_playwright() as p:
        br = launch(p, a.headed)
        for c in cmds:
            try:
                ok &= globals()['cmd_' + c](br, base, game, rel, a)
            except Exception as e:
                print(f'\n══ {c} ══\n失敗：執行中斷：{e}'); ok = False
        br.close()
    print('\n總結：', '全部通過' if ok else '有失敗項目')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()

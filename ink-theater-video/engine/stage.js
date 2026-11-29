/*
 * 水墨劇場 stage.js —— 依 window.DATA（build.py 產生）組出整支影片的畫面與時間軸。
 * 只用一條暫停的 gsap timeline；所有畫面都是時間的函式（可任意跳格）。
 * 小人動作資料：window.INK_CLIPS（CMU 動作捕捉，經 OpenMontage 轉檔）。
 */
(function () {
  'use strict';
  var D = window.DATA, C = D.colors, BG = C.bg, FG = C.fg, AC = C.accent;
  var NS = 'http://www.w3.org/2000/svg';
  var W = 1920, H = 1080, GROUND = 868;
  var tl = gsap.timeline({ paused: true });
  window.__timelines = window.__timelines || {};
  window.__timelines.main = tl;

  function el(tag, a, parent) {
    var n = document.createElementNS(NS, tag);
    if (a) for (var k in a) n.setAttribute(k, a[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function div(cls, parent, html) {
    var d = document.createElement('div');
    if (cls) d.className = cls;
    if (html != null) d.innerHTML = html;
    (parent || document.body).appendChild(d);
    return d;
  }
  function lerp(a, b, u) { return a + (b - a) * u; }
  function clamp(x, a, b) { return x < a ? a : x > b ? b : x; }
  function smooth(u) { u = clamp(u, 0, 1); return u * u * (3 - 2 * u); }
  // 可重現的亂數
  function rng(seed) { var s = seed >>> 0; return function () { s += 0x6D2B79F5; var t = s; t = Math.imul(t ^ t >>> 15, t | 1); t ^= t + Math.imul(t ^ t >>> 7, t | 61); return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

  var svg = document.getElementById('stage');
  var overlay = document.getElementById('overlay');
  var defs = el('defs', null, svg);
  defs.innerHTML =
    '<filter id="boil" x="-10%" y="-10%" width="120%" height="120%"><feTurbulence id="boilTurb" type="fractalNoise" baseFrequency="0.02" numOctaves="1" seed="1" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="3"/></filter>' +
    '<linearGradient id="wash" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + FG + '" stop-opacity=".30"/><stop offset=".55" stop-color="' + FG + '" stop-opacity=".10"/><stop offset="1" stop-color="' + FG + '" stop-opacity="0"/></linearGradient>' +
    '<linearGradient id="washL" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + FG + '" stop-opacity=".14"/><stop offset="1" stop-color="' + FG + '" stop-opacity="0"/></linearGradient>' +
    '<radialGradient id="sunG"><stop offset="0" stop-color="' + AC + '" stop-opacity=".95"/><stop offset=".7" stop-color="' + AC + '" stop-opacity=".8"/><stop offset="1" stop-color="' + AC + '" stop-opacity="0"/></radialGradient>' +
    '<radialGradient id="moonG"><stop offset="0" stop-color="#fffaf0" stop-opacity="1"/><stop offset=".8" stop-color="#f6efe0" stop-opacity="1"/><stop offset="1" stop-color="#f6efe0" stop-opacity="0"/></radialGradient>';

  // 紙紋：固定雜點（一次畫好）
  (function paper() {
    var g = el('g', { opacity: .5 }, svg), r = rng(7);
    for (var i = 0; i < 260; i++) {
      el('circle', { cx: r() * W, cy: r() * H, r: .6 + r() * 1.6, fill: FG, opacity: .03 + r() * .05 }, g);
    }
  })();
  var world = el('g', null, svg);

  // ───────────────────────── 線稿道具庫（原點在底部中央，向上為負） ─────────────────────────
  // 每個道具回傳 [{d, w(線寬), fill, op, red}]
  function P(d, o) { o = o || {}; o.d = d; return o; }
  function ridge(w, h, seed, n) {
    var r = rng(seed), pts = [], k = n || 9;
    var ph = [r() * 6, r() * 6, r() * 6];
    for (var i = 0; i <= k * 4; i++) {
      var u = i / (k * 4), x = -w / 2 + u * w;
      var env = Math.sin(Math.PI * u);
      var y = -h * env * (.62 + .22 * Math.sin(u * 7 + ph[0]) + .16 * Math.sin(u * 17 + ph[1]) + .06 * Math.sin(u * 37 + ph[2]));
      pts.push([x, y]);
    }
    return pts;
  }
  function polyD(pts) { var s = 'M' + pts[0][0].toFixed(1) + ' ' + pts[0][1].toFixed(1); for (var i = 1; i < pts.length; i++) s += ' L' + pts[i][0].toFixed(1) + ' ' + pts[i][1].toFixed(1); return s; }
  function ellD(cx, cy, rx, ry) { return 'M' + (cx - rx) + ' ' + cy + ' a' + rx + ' ' + ry + ' 0 1 0 ' + (2 * rx) + ' 0 a' + rx + ' ' + ry + ' 0 1 0 ' + (-2 * rx) + ' 0'; }
  function cloudD(cx, cy, w, h) {
    var n = 5, s = 'M' + (cx - w / 2) + ' ' + cy;
    for (var i = 0; i < n; i++) { var x0 = cx - w / 2 + w * i / n, x1 = cx - w / 2 + w * (i + 1) / n; s += ' Q' + ((x0 + x1) / 2) + ' ' + (cy - h * (i % 2 ? .9 : 1.25)) + ' ' + x1 + ' ' + cy; }
    return s + ' Q' + cx + ' ' + (cy + h * .5) + ' ' + (cx - w / 2) + ' ' + cy;
  }
  var PROPS = {
    mountain: function (o) { var w = o.w || 900, h = o.h || 300, pts = ridge(w, h, o.seed || 3), out = [];
      var fillD = polyD(pts) + ' L' + (w / 2) + ' 0 L' + (-w / 2) + ' 0 Z';
      out.push(P(fillD, { fill: 'url(#wash)', w: 0 }));
      out.push(P(polyD(pts), { w: 4 }));
      var r = rng((o.seed || 3) + 9);
      for (var i = 0; i < 7; i++) { var p = pts[4 + Math.floor(r() * (pts.length - 8))]; out.push(P('M' + p[0] + ' ' + (p[1] + 12) + ' q' + (r() * 30 - 15) + ' ' + (h * .2) + ' ' + (r() * 20 - 10) + ' ' + (h * .35), { w: 2.5, op: .6 })); }
      return out; },
    hills: function (o) { var w = o.w || 1920, h = o.h || 120, pts = ridge(w, h, o.seed || 11, 5);
      return [P(polyD(pts) + ' L' + (w / 2) + ' 0 L' + (-w / 2) + ' 0 Z', { fill: 'url(#washL)', w: 0 }), P(polyD(pts), { w: 3, op: .7 })]; },
    ground: function (o) { var w = o.w || 1700; return [P('M' + (-w / 2) + ' 0 Q' + (-w / 4) + ' -6 0 0 T' + (w / 2) + ' 0', { w: 3.5, op: .75 })]; },
    tree: function (o) { var h = o.h || 420;
      return [P('M-18 0 Q-10 ' + (-h * .3) + ' -14 ' + (-h * .55) + ' M18 0 Q10 ' + (-h * .3) + ' 14 ' + (-h * .55), { w: 5 }),
        P('M-12 ' + (-h * .45) + ' Q-60 ' + (-h * .6) + ' -110 ' + (-h * .62) + ' M10 ' + (-h * .5) + ' Q60 ' + (-h * .66) + ' 105 ' + (-h * .7), { w: 4 }),
        P(cloudD(0, -h * .62, h * .78, h * .26) + ' ' + cloudD(0, -h * .84, h * .55, h * .2), { w: 4, fill: FG, fop: .07 })]; },
    willow: function (o) { var h = o.h || 460, out = [P('M-14 0 Q-4 ' + (-h * .4) + ' -20 ' + (-h * .78) + ' M14 0 Q6 ' + (-h * .4) + ' 2 ' + (-h * .8), { w: 5 }),
        P('M-8 ' + (-h * .78) + ' Q-70 ' + (-h * .95) + ' -150 ' + (-h * .86) + ' M0 ' + (-h * .8) + ' Q80 ' + (-h * 1.0) + ' 160 ' + (-h * .88), { w: 4 })];
      for (var i = 0; i < 9; i++) { var x = -150 + i * 38, y0 = -h * (.86 + .1 * Math.sin(i * 1.3)); out.push(P('M' + x + ' ' + y0 + ' Q' + (x + 14) + ' ' + (y0 + h * .25) + ' ' + (x + 4) + ' ' + (y0 + h * (.45 + .1 * Math.sin(i))), { w: 2.4, op: .85 })); }
      return out; },
    bamboo: function (o) { var h = o.h || 480, out = [];
      [-30, 10, 44].forEach(function (x, j) { var hh = h * (1 - j * .12); out.push(P('M' + x + ' 0 L' + (x + 6) + ' ' + (-hh), { w: 6 }));
        for (var k = 1; k < 6; k++) out.push(P('M' + (x - 7) + ' ' + (-hh * k / 6) + ' l14 -2', { w: 3 }));
        out.push(P('M' + (x + 4) + ' ' + (-hh * .7) + ' q40 -20 80 -10 q-40 6 -80 10 M' + (x + 5) + ' ' + (-hh * .85) + ' q-40 -24 -76 -12 q36 4 76 12', { w: 2.5, fill: FG, fop: .25 })); });
      return out; },
    pine: function (o) { var h = o.h || 440, out = [P('M-10 0 Q-24 ' + (-h * .45) + ' 2 ' + (-h * .95) + ' M10 0 Q-4 ' + (-h * .45) + ' 8 ' + (-h * .9), { w: 5 })];
      [[-.42, -46, 150], [-.62, 40, 130], [-.8, -24, 110], [-.97, 10, 76]].forEach(function (t) { var y = h * t[0], x = t[1], w = t[2];
        out.push(P('M' + (x - w) + ' ' + y + ' Q' + (x - w * .5) + ' ' + (y - 40) + ' ' + x + ' ' + (y - 30) + ' Q' + (x + w * .5) + ' ' + (y - 44) + ' ' + (x + w) + ' ' + y + ' Q' + x + ' ' + (y + 18) + ' ' + (x - w) + ' ' + y + ' Z', { w: 3, fill: FG, fop: .28 })); });
      return out; },
    grass: function (o) { var w = o.w || 120, out = [], r = rng(o.seed || 5);
      for (var i = 0; i < 9; i++) { var x = -w / 2 + w * i / 8, hh = 30 + r() * 40; out.push(P('M' + x + ' 0 q' + (r() * 16 - 8) + ' ' + (-hh * .6) + ' ' + (r() * 30 - 15) + ' ' + (-hh), { w: 2.5 })); }
      return out; },
    rock: function (o) { var s = o.w || 160; return [P('M' + (-s / 2) + ' 0 Q' + (-s * .45) + ' ' + (-s * .5) + ' ' + (-s * .1) + ' ' + (-s * .55) + ' Q' + (s * .35) + ' ' + (-s * .6) + ' ' + (s / 2) + ' 0 Z', { w: 4, fill: FG, fop: .12 }), P('M' + (-s * .15) + ' ' + (-s * .45) + ' q10 20 -4 40', { w: 2.5 })]; },
    river: function (o) { var w = o.w || 1700, out = [];
      for (var i = 0; i < 4; i++) { var y = i * 26, x0 = -w / 2 + i * 60, x1 = w / 2 - i * 40, s = 'M' + x0 + ' ' + y; for (var x = x0; x < x1; x += 120) s += ' q30 -10 60 0 t60 0'; out.push(P(s, { w: 2.6, op: .65 - i * .1 })); }
      return out; },
    waves: function (o) { return PROPS.river(o); },
    boat: function (o) { return [P('M-150 -30 Q-120 10 0 12 Q120 10 160 -36 Q0 -14 -150 -30 Z', { w: 4.5, fill: FG, fop: .12 }), P('M-40 -24 L-40 -90 Q10 -100 60 -90 L60 -20', { w: 4 }), P('M100 -30 L170 -200', { w: 3.5 })]; },
    hut: function (o) { var w = o.w || 300; return [
        P('M' + (-w / 2 - 30) + ' -150 Q0 -260 ' + (w / 2 + 30) + ' -150 Q0 -175 ' + (-w / 2 - 30) + ' -150 Z', { w: 4.5, fill: FG, fop: .16 }),
        P('M' + (-w / 2) + ' -160 L' + (-w / 2) + ' 0 L' + (w / 2) + ' 0 L' + (w / 2) + ' -160', { w: 4.5 }),
        P('M-30 0 L-30 -100 L30 -100 L30 0 M' + (w / 4) + ' -120 l46 0 l0 40 l-46 0 Z', { w: 3.5 }),
        P('M' + (-w / 2 - 10) + ' -190 l40 -16 M' + (w / 2 - 40) + ' -205 l50 10', { w: 2.5, op: .7 })]; },
    house: function (o) { var w = o.w || 420; return [
        P('M' + (-w / 2 - 60) + ' -230 Q' + (-w / 2) + ' -236 ' + (-w / 2 + 40) + ' -290 L' + (w / 2 - 40) + ' -290 Q' + (w / 2) + ' -236 ' + (w / 2 + 60) + ' -230 Q0 -250 ' + (-w / 2 - 60) + ' -230 Z', { w: 5, fill: FG, fop: .55 }),
        P('M' + (-w / 2 + 10) + ' -232 L' + (-w / 2 + 10) + ' 0 M' + (w / 2 - 10) + ' -232 L' + (w / 2 - 10) + ' 0 M' + (-w / 6) + ' -232 L' + (-w / 6) + ' 0 M' + (w / 6) + ' -232 L' + (w / 6) + ' 0', { w: 5 }),
        P('M' + (-w / 2 - 20) + ' 0 L' + (w / 2 + 20) + ' 0 M' + (-w / 2 - 30) + ' 18 L' + (w / 2 + 30) + ' 18', { w: 4 }),
        P('M' + (-w / 2 + 10) + ' -200 L' + (w / 2 - 10) + ' -200', { w: 3 })]; },
    palace: function (o) { var w = o.w || 620; return [
        P('M' + (-w / 2 - 70) + ' -300 Q' + (-w / 2) + ' -306 ' + (-w / 2 + 60) + ' -370 L' + (w / 2 - 60) + ' -370 Q' + (w / 2) + ' -306 ' + (w / 2 + 70) + ' -300 Q0 -322 ' + (-w / 2 - 70) + ' -300 Z', { w: 5, fill: FG, fop: .6 }),
        P('M' + (-w / 3) + ' -372 Q0 -440 ' + (w / 3) + ' -372', { w: 4, fill: FG, fop: .45 }),
        P('M' + (-w / 2 + 20) + ' -302 L' + (-w / 2 + 20) + ' -40 M' + (w / 2 - 20) + ' -302 L' + (w / 2 - 20) + ' -40 M' + (-w / 6) + ' -302 L' + (-w / 6) + ' -40 M' + (w / 6) + ' -302 L' + (w / 6) + ' -40', { w: 6, red: 1 }),
        P('M' + (-w / 2 - 20) + ' -40 L' + (w / 2 + 20) + ' -40 M' + (-w / 2 - 50) + ' -20 L' + (w / 2 + 50) + ' -20 M' + (-w / 2 - 80) + ' 0 L' + (w / 2 + 80) + ' 0', { w: 4 })]; },
    citywall: function (o) { var w = o.w || 1100, out = [], s = 'M' + (-w / 2) + ' -260';
      for (var x = -w / 2; x < w / 2; x += 60) s += ' l0 -30 l30 0 l0 30 l30 0';
      out.push(P(s + ' L' + (w / 2) + ' 0 L' + (-w / 2) + ' 0 Z', { w: 4.5, fill: FG, fop: .1 }));
      out.push(P('M-90 0 L-90 -120 Q0 -200 90 -120 L90 0', { w: 5, fill: FG, fop: .35 }));
      out.push(P('M-160 -290 L-160 -400 L160 -400 L160 -290 M-200 -400 Q0 -430 200 -400 Q170 -470 0 -480 Q-170 -470 -200 -400', { w: 4.5, fill: FG, fop: .2 }));
      for (var i = 0; i < 5; i++) out.push(P('M' + (-w / 2 + 40) + ' ' + (-40 - i * 48) + ' l' + (w * .3) + ' 0 M' + (w / 2 - 40 - w * .3) + ' ' + (-40 - i * 48) + ' l' + (w * .3) + ' 0', { w: 1.6, op: .4 }));
      return out; },
    gate: function () { return [P('M-150 0 L-150 -300 M150 0 L150 -300 M-200 -300 L200 -300 M-180 -260 L180 -260', { w: 7, red: 1 }), P('M-220 -300 Q0 -330 220 -300 L200 -330 Q0 -360 -200 -330 Z', { w: 4, fill: FG, fop: .55 })]; },
    fence: function (o) { var w = o.w || 400, s = ''; for (var x = -w / 2; x <= w / 2; x += 40) s += 'M' + x + ' 0 L' + x + ' -90 '; return [P(s + 'M' + (-w / 2 - 10) + ' -60 L' + (w / 2 + 10) + ' -60 M' + (-w / 2 - 10) + ' -25 L' + (w / 2 + 10) + ' -25', { w: 3.5 })]; },
    wall: function (o) { var w = o.w || 600; return [P('M' + (-w / 2) + ' 0 L' + (-w / 2) + ' -160 L' + (w / 2) + ' -160 L' + (w / 2) + ' 0 M' + (-w / 2 - 14) + ' -160 L' + (w / 2 + 14) + ' -160 L' + (w / 2) + ' -182 L' + (-w / 2) + ' -182 Z', { w: 4.5, fill: FG, fop: .08 })]; },
    sun: function (o) { var r = o.r || 70; return [P(ellD(0, 0, r, r), { w: 0, fill: 'url(#sunG)', red: 1, nostroke: 1 })]; },
    moon: function (o) { var r = o.r || 60; return [P(ellD(0, 0, r, r), { w: 3.5, fill: 'url(#moonG)' })]; },
    stars: function (o) { var r = rng(o.seed || 2), s = ''; for (var i = 0; i < 26; i++) { var x = (r() - .5) * 1700, y = -r() * 300; s += 'M' + (x - 5) + ' ' + y + ' l10 0 M' + x + ' ' + (y - 5) + ' l0 10 '; } return [P(s, { w: 2, op: .6 })]; },
    cloud: function (o) { var w = o.w || 260; return [P(cloudD(0, 0, w, w * .28), { w: 3, fill: '#fffaf0', fop: .9 }), P('M' + (-w * .25) + ' ' + (-w * .06) + ' q' + (w * .15) + ' -18 ' + (w * .3) + ' 0', { w: 2, op: .6 })]; },
    pond: function (o) { var w = o.w || 700; return [P(ellD(0, -20, w / 2, 46), { w: 4, fill: FG, fop: .06 }), P('M' + (-w * .3) + ' -16 q40 -8 80 0 M' + (w * .05) + ' -30 q40 -8 80 0 M' + (-w * .1) + ' 0 q30 -6 60 0', { w: 2, op: .5 })]; },
    lotus: function (o) { var h = o.h || 220; return [
        P('M0 0 Q-8 ' + (-h * .5) + ' 4 ' + (-h), { w: 3.5 }),
        P('M4 ' + (-h) + ' Q-30 ' + (-h - 10) + ' -26 ' + (-h - 60) + ' Q-6 ' + (-h - 40) + ' 4 ' + (-h - 80) + ' Q14 ' + (-h - 40) + ' 34 ' + (-h - 60) + ' Q38 ' + (-h - 10) + ' 4 ' + (-h) + ' Z', { w: 3.5, red: 1, fill: AC, fop: .35 }),
        P('M-6 ' + (-h * .45) + ' Q-120 ' + (-h * .6) + ' -150 ' + (-h * .42) + ' Q-80 ' + (-h * .3) + ' -6 ' + (-h * .45) + ' Z', { w: 3, fill: FG, fop: .2 }),
        P('M30 -10 Q120 -50 170 -14 Q100 10 30 -10 Z', { w: 3, fill: FG, fop: .2 })]; },
    chrys: function (o) { var out = [P('M0 0 Q6 -60 -2 -120', { w: 3 })], s = '';
      for (var i = 0; i < 12; i++) { var a = i / 12 * Math.PI * 2; s += 'M0 -140 l' + (Math.cos(a) * 32).toFixed(1) + ' ' + (Math.sin(a) * 26).toFixed(1) + ' '; }
      out.push(P(s, { w: 3.2, red: o.red ? 1 : 0 })); out.push(P('M0 -60 q-30 -14 -46 4 q20 8 46 -4 M0 -90 q30 -14 46 4 q-20 8 -46 -4', { w: 2.5, fill: FG, fop: .2 })); return out; },
    peony: function () { return [P('M0 0 Q4 -60 0 -110', { w: 3 }), P(ellD(0, -150, 52, 40) + ' ' + ellD(0, -156, 30, 22), { w: 3.5, red: 1, fill: AC, fop: .45 }), P('M0 -80 q-50 -10 -70 14 q30 10 70 -14 M0 -60 q50 -10 70 14 q-30 10 -70 -14', { w: 2.5, fill: FG, fop: .2 })]; },
    flower: function (o) { return PROPS.chrys({ red: 1 }); },
    table: function (o) { var w = o.w || 300; return [P('M' + (-w / 2) + ' -90 L' + (w / 2) + ' -90 L' + (w / 2 - 14) + ' -78 L' + (-w / 2 + 14) + ' -78 Z', { w: 4, fill: FG, fop: .25 }), P('M' + (-w / 2 + 24) + ' -78 L' + (-w / 2 + 24) + ' 0 M' + (w / 2 - 24) + ' -78 L' + (w / 2 - 24) + ' 0', { w: 4.5 })]; },
    deskbook: function () { return [P('M-60 -104 L60 -104 L60 -90 L-60 -90 Z M-60 -97 L60 -97', { w: 3 })]; },
    jar: function (o) { return [P('M-26 -120 L26 -120 L22 -104 Q60 -80 50 -30 Q40 0 0 0 Q-40 0 -50 -30 Q-60 -80 -22 -104 Z', { w: 4, fill: FG, fop: .25 }), P('M-28 -70 L28 -70 L28 -40 L-28 -40 Z', { w: 2.5, red: 1, fill: AC, fop: .5 })]; },
    lamp: function () { return [P('M0 0 L0 -120 M-30 0 L30 0', { w: 4 }), P('M-26 -120 L26 -120 L20 -180 L-20 -180 Z', { w: 3.5, fill: AC, fop: .25, red: 1 }), P(ellD(0, -150, 8, 14), { w: 0, fill: AC, fop: .9, red: 1, nostroke: 1 })]; },
    candle: function () { return [P('M-10 0 L-10 -70 L10 -70 L10 0 Z', { w: 3 }), P('M0 -72 q-10 -16 0 -34 q10 18 0 34 Z', { w: 2, fill: AC, fop: .9, red: 1 })]; },
    qin: function () { return [P('M-150 -70 Q-160 -100 -130 -102 L140 -96 Q160 -86 150 -68 Z', { w: 4, fill: FG, fop: .3 }), P('M-130 -92 L140 -88 M-130 -84 L140 -80 M-130 -76 L140 -74', { w: 1.6 }), P('M-100 -70 L-100 0 M100 -70 L100 0', { w: 4 })]; },
    mirror: function () { return [P(ellD(0, -210, 60, 70), { w: 5, fill: '#fffaf0', fop: .9 }), P('M0 -140 L0 0 M-50 0 L50 0', { w: 5 }), P('M-26 -240 q20 -14 40 -6', { w: 2.5, op: .6 })]; },
    bed: function () { return [P('M-200 -70 L200 -70 L200 -50 L-200 -50 Z', { w: 4, fill: FG, fop: .15 }), P('M-190 -50 L-190 0 M190 -50 L190 0 M-200 -70 L-200 -200 M200 -70 L200 -200 M-210 -200 L210 -200', { w: 4 })]; },
    horse: function (o) { return [P('M-120 -150 Q-40 -170 70 -150 Q110 -140 120 -170 L150 -240 Q172 -246 180 -228 L190 -200 Q150 -190 140 -150 Q130 -100 100 -96 L-100 -96 Q-140 -100 -130 -140 Z', { w: 4.5, fill: FG, fop: .2 }),
        P('M-100 -100 L-112 0 M-70 -98 L-60 0 M70 -98 L60 0 M100 -98 L116 0', { w: 5 }), P('M-128 -140 Q-170 -120 -176 -60', { w: 4 }), P('M150 -238 Q130 -220 120 -180', { w: 3, op: .7 })]; },
    bird: function (o) { return [P('M-24 0 Q-12 -14 0 0 Q12 -14 24 0', { w: 3 })]; },
    birds: function (o) { return [P('M-24 0 Q-12 -14 0 0 Q12 -14 24 0 M40 -40 Q52 -54 64 -40 Q76 -54 88 -40 M-90 -60 Q-80 -72 -70 -60 Q-60 -72 -50 -60', { w: 3 })]; },
    fish: function () { return [P('M-50 0 Q0 -36 40 0 Q0 36 -50 0 Z M40 0 L70 -22 L70 22 Z', { w: 3.5, fill: FG, fop: .15 }), P(ellD(-30, -4, 3, 3), { w: 3 })]; },
    flag: function () { return [P('M0 0 L0 -360', { w: 5 }), P('M0 -360 Q60 -340 120 -356 L120 -260 Q60 -246 0 -262 Z', { w: 3.5, red: 1, fill: AC, fop: .55 })]; },
    drum: function () { return [P(ellD(0, -150, 70, 24) + ' M-70 -150 L-70 -60 Q0 -36 70 -60 L70 -150', { w: 4, fill: AC, fop: .3, red: 1 }), P('M-50 -60 L-70 0 M50 -60 L70 0', { w: 4 })]; },
    scrollwall: function (o) { return [P('M-70 -380 L70 -380 M-60 -380 L-60 -150 L60 -150 L60 -380 M-70 -150 L70 -150', { w: 4, fill: '#fffaf0', fop: .9 }), P('M0 -350 L0 -180', { w: 6, op: .6 })]; },
    bridge: function (o) { var w = o.w || 520; return [P('M' + (-w / 2) + ' 0 Q0 -' + (w * .4) + ' ' + (w / 2) + ' 0 M' + (-w / 2 + 20) + ' -40 Q0 -' + (w * .48) + ' ' + (w / 2 - 20) + ' -40', { w: 4.5 })]; },
    pagoda: function () { var out = []; for (var i = 0; i < 4; i++) { var y = -i * 90, w = 150 - i * 26; out.push(P('M' + (-w) + ' ' + (y - 70) + ' Q0 ' + (y - 96) + ' ' + w + ' ' + (y - 70) + ' M' + (-w * .6) + ' ' + y + ' L' + (-w * .6) + ' ' + (y - 70) + ' M' + (w * .6) + ' ' + y + ' L' + (w * .6) + ' ' + (y - 70), { w: 4 })); } out.push(P('M0 -360 L0 -420', { w: 4 })); return out; },
    loom: function () { return [P('M-120 0 L-120 -220 M120 0 L120 -220 M-140 -220 L140 -220 M-120 -120 L120 -120 M-120 -60 L120 -60', { w: 4.5 }), P('M-100 -200 L-100 -130 M-60 -200 L-60 -130 M-20 -200 L-20 -130 M20 -200 L20 -130 M60 -200 L60 -130 M100 -200 L100 -130', { w: 1.6, op: .6 })]; },
    tent: function () { return [P('M-200 0 L0 -260 L200 0 Z', { w: 4.5, fill: FG, fop: .14 }), P('M0 -260 L0 -310 M-40 0 L0 -110 L40 0', { w: 4 }), P('M0 -310 l50 14 l-50 14', { w: 3, red: 1, fill: AC, fop: .6 })]; },
    snow: function (o) { var r = rng(o.seed || 4), s = ''; for (var i = 0; i < 40; i++) { var x = (r() - .5) * 1800, y = -r() * 700; s += 'M' + (x - 4) + ' ' + y + ' l8 0 M' + x + ' ' + (y - 4) + ' l0 8 '; } return [P(s, { w: 2, op: .5 })]; },
    rain: function (o) { var r = rng(o.seed || 4), s = ''; for (var i = 0; i < 70; i++) { var x = (r() - .5) * 1900, y = -r() * 800; s += 'M' + x + ' ' + y + ' l-10 34 '; } return [P(s, { w: 2, op: .35 })]; },
    pit: function () { return [P('M-80 -60 L0 -10 L80 -60', { w: 0 })]; },
    crow: function (o) { return [P('M-70 -40 Q-30 -90 30 -76 Q70 -70 84 -96 Q104 -110 116 -92 L140 -86 L116 -78 Q110 -50 70 -30 Q20 -10 -40 -20 L-110 -4 Q-90 -24 -70 -40 Z', { w: 3.5, fill: FG, fop: .85 }), P(ellD(104, -94, 3.5, 3.5), { w: 0, fill: BG, fop: 1, nostroke: 1 }), P('M10 -16 L4 20 M40 -22 L40 18 M-10 20 L30 22', { w: 4 })]; },
    rabbit: function (o) { return [P(ellD(0, -44, 56, 40), { w: 4, fill: '#fffaf0', fop: 1 }), P(ellD(52, -86, 26, 22), { w: 4, fill: '#fffaf0', fop: 1 }), P('M44 -104 Q30 -170 46 -176 Q60 -150 56 -106 M60 -104 Q70 -166 86 -166 Q90 -136 70 -100', { w: 4 }), P(ellD(62, -90, 3, 3) + ' M-56 -40 q-14 -6 -12 10', { w: 3.5 }), P('M-30 -8 l-10 10 M30 -8 l10 10', { w: 4 })]; },
    seal: function (o) { return [P('M-50 -100 L50 -100 L50 0 L-50 0 Z', { w: 5, red: 1 })]; },
    label: function (o) { return []; }
  };

  // 手持／隨身物件（原點在雙手中點或腰部）
  var HOLD = {
    scroll: { at: 'hands', d: [P('M-46 -14 L46 -14 L46 14 L-46 14 Z', { w: 3, fill: '#fffaf0', fop: 1 }), P('M-46 -18 L-46 18 M46 -18 L46 18', { w: 6 }), P('M-30 -4 L30 -4 M-30 6 L20 6', { w: 2, op: .6 })] },
    book: { at: 'hands', d: [P('M-40 -26 L40 -26 L40 26 L-40 26 Z M0 -26 L0 26', { w: 3, fill: '#fffaf0', fop: 1 })] },
    cup: { at: 'handR', d: [P('M-14 -16 L14 -16 L10 8 L-10 8 Z', { w: 3, fill: FG, fop: .3 })] },
    jar: { at: 'handR', d: [P('M-10 -36 L10 -36 L8 -28 Q30 -14 24 10 Q18 24 0 24 Q-18 24 -24 10 Q-30 -14 -8 -28 Z', { w: 3, fill: FG, fop: .3 })] },
    gourd: { at: 'handR', d: [P(ellD(0, -14, 10, 10) + ' ' + ellD(0, 10, 16, 16), { w: 3, fill: FG, fop: .2 })] },
    bowl: { at: 'hands', d: [P('M-30 -8 L30 -8 Q26 18 0 18 Q-26 18 -30 -8 Z', { w: 3, fill: FG, fop: .2 })] },
    fan: { at: 'handR', d: [P('M0 10 L-40 -50 Q0 -70 40 -50 Z', { w: 3, fill: '#fffaf0', fop: 1 }), P('M0 10 L-20 -60 M0 10 L0 -64 M0 10 L20 -60', { w: 1.5, op: .6 })] },
    sword: { at: 'handR', d: [P('M0 0 L0 -150 M-16 -6 L16 -6', { w: 5 })] },
    stick: { at: 'handR', d: [P('M0 -60 L4 90', { w: 4 })] },
    whip: { at: 'handR', d: [P('M0 0 L-10 -60 Q-40 -110 -80 -90', { w: 3 })] },
    brush: { at: 'handR', d: [P('M0 -40 L0 30', { w: 4 }), P('M-4 30 L0 50 L4 30 Z', { w: 2, fill: FG, fop: .9 })] },
    flag: { at: 'handR', d: [P('M0 60 L0 -200', { w: 4 }), P('M0 -200 L80 -186 L80 -130 L0 -144 Z', { w: 3, red: 1, fill: AC, fop: .6 })] },
    lantern: { at: 'handR', d: [P('M0 0 L0 30', { w: 2.5 }), P(ellD(0, 54, 22, 26), { w: 3, red: 1, fill: AC, fop: .5 })] },
    mirror: { at: 'handR', d: [P(ellD(0, -40, 24, 28), { w: 3.5, fill: '#fffaf0', fop: 1 }), P('M0 -12 L0 20', { w: 4 })] },
    qin: { at: 'hips', d: [P('M-120 -4 Q-130 -26 -104 -28 L114 -24 Q130 -16 120 0 Z', { w: 3.5, fill: FG, fop: .3 }), P('M-104 -20 L114 -18 M-104 -12 L114 -10', { w: 1.4 })] },
    horse: { at: 'hips', d: [P('M-150 60 Q-50 40 90 60 Q130 66 140 40 L176 -40 Q200 -48 210 -26 L222 6 Q176 18 166 60 Q156 120 120 126 L-130 126 Q-178 120 -164 70 Z', { w: 4.5, fill: BG, fop: 1 }), P('M-150 60 Q-50 40 90 60 Q130 66 140 40 L176 -40 Q200 -48 210 -26 L222 6 Q176 18 166 60 Q156 120 120 126 L-130 126 Q-178 120 -164 70 Z', { w: 0, fill: FG, fop: .18 }),
      P('M-126 122 L-140 250 M-90 124 L-80 250 M90 124 L80 250 M126 122 L144 250', { w: 5.5 }), P('M-162 70 Q-210 96 -216 170', { w: 4.5 })] },
    basket: { at: 'hands', d: [P('M-34 -10 L34 -10 L26 28 L-26 28 Z M-30 -10 Q0 -60 30 -10', { w: 3, fill: FG, fop: .15 })] },
    tablet: { at: 'hands', d: [P('M-10 -60 L10 -60 L12 30 L-12 30 Z', { w: 3, fill: '#fffaf0', fop: 1 })] },
    boat: { at: 'hips', d: [P('M-300 60 Q-240 140 0 144 Q240 140 320 52 Q0 96 -300 60 Z', { w: 6, fill: BG, fop: 1 }), P('M-300 60 Q-240 140 0 144 Q240 140 320 52 Q0 96 -300 60 Z', { w: 0, fill: FG, fop: .15 }), P('M140 64 L140 -80 Q190 -96 250 -80 L250 58', { w: 5 }), P('M-250 70 L-330 -220', { w: 5 })] },
    bundle: { at: 'hands', d: [P(ellD(0, 0, 36, 26), { w: 3, fill: FG, fop: .2 }), P('M-10 -26 L10 -40', { w: 3 })] }
  };

  function drawShape(g, sh, o) {
    var p = el('path', { d: sh.d, fill: 'none', stroke: sh.red ? AC : FG, 'stroke-width': sh.w == null ? 3.5 : sh.w, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g);
    if (sh.nostroke || sh.w === 0) p.setAttribute('stroke', 'none');
    if (sh.op != null) p.setAttribute('opacity', sh.op);
    if (sh.fill) { p.setAttribute('fill', sh.fill); if (sh.fop != null) p.setAttribute('fill-opacity', sh.fop); }
    return p;
  }
  // 在時間 t0 起，用 dur 秒把道具一筆一筆畫出來
  function drawIn(paths, t0, dur) {
    paths.forEach(function (p, i) {
      var hasStroke = p.getAttribute('stroke') !== 'none';
      var fillOp = p.getAttribute('fill') !== 'none';
      var st = t0 + dur * .6 * i / Math.max(1, paths.length);
      if (hasStroke) {
        var L = 0; try { L = p.getTotalLength(); } catch (e) { L = 0; }
        if (L > 0) {
          L = Math.ceil(L) + 2;
          tl.fromTo(p, { strokeDasharray: L + ' ' + L, strokeDashoffset: L }, { strokeDashoffset: 0, duration: dur * .55, ease: 'power1.inOut', immediateRender: true }, st);
        }
      }
      if (fillOp) {
        var fo = p.getAttribute('fill-opacity'); fo = fo == null ? 1 : +fo;
        tl.fromTo(p, { attr: { 'fill-opacity': 0 } }, { attr: { 'fill-opacity': fo }, duration: dur * .5, immediateRender: true }, st + dur * .3);
      }
    });
  }
  function placeProp(parent, spec, t0) {
    var fn = PROPS[spec.k];
    if (!fn) { console.warn('unknown prop', spec.k); return null; }
    var g = el('g', { transform: 'translate(' + (spec.x || 0) + ',' + (spec.y == null ? GROUND : spec.y) + ') scale(' + (spec.flip ? -1 : 1) * (spec.s || 1) + ',' + (spec.s || 1) + ')' }, parent);
    var inner = el('g', null, g);
    if (spec.op != null) inner.setAttribute('opacity', spec.op);
    var paths = fn(spec).map(function (sh) { return drawShape(inner, sh); });
    if (spec.text) {
      var tx = el('text', { x: 0, y: spec.ty || 40, 'text-anchor': 'middle', 'font-family': 'GW', 'font-size': spec.fs || 34, fill: FG }, inner);
      tx.textContent = spec.text;
      if (spec.red) tx.setAttribute('fill', AC);
      tl.fromTo(tx, { opacity: 0 }, { opacity: 1, duration: .5, immediateRender: true }, t0 + (spec.dd || 1.2) * .4);
    }
    drawIn(paths, t0, spec.dd || 1.2);
    return g;
  }

  // ───────────────────────── 小人（自寫的簡筆人，吃 CMU 動作資料） ─────────────────────────
  var K = 343 / 262;
  function sc(po) { var o = {}; for (var k in po) o[k] = Array.isArray(po[k]) ? [po[k][0] * K, po[k][1] * K] : po[k]; o.groundY = 343; return o; }
  var BASE = {
    stand: { hips: [0, 0], chest: [0, -88], neck: [0, -150], head: [0, -182], shR: [44, -140], elR: [54, -62], haR: [58, 18], shL: [-44, -140], elL: [-54, -62], haL: [-58, 18], hipR: [24, -4], knR: [28, 122], ftR: [34, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-34, 262] },
    squat: { hips: [0, 112], chest: [0, 30], neck: [0, -28], head: [0, -60], shR: [44, -18], elR: [92, 62], haR: [64, 122], shL: [-44, -18], elL: [-92, 62], haL: [-64, 122], hipR: [24, 108], knR: [86, 150], ftR: [46, 262], hipL: [-24, 108], knL: [-86, 150], ftL: [-46, 262] },
    bow: { hips: [0, 0], chest: [0, -86], neck: [0, -144], head: [0, -170], shR: [44, -136], elR: [46, -78], haR: [8, -100], shL: [-44, -136], elL: [-46, -78], haL: [-8, -100], hipR: [24, -4], knR: [28, 122], ftR: [34, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-34, 262] },
    point: { hips: [0, 0], chest: [0, -88], neck: [0, -150], head: [4, -182], shR: [44, -140], elR: [124, -150], haR: [200, -166], shL: [-44, -140], elL: [-54, -62], haL: [-58, 18], hipR: [24, -4], knR: [28, 122], ftR: [40, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-34, 262] },
    pointL: { hips: [0, 0], chest: [0, -88], neck: [0, -150], head: [-4, -182], shL: [-44, -140], elL: [-124, -150], haL: [-200, -166], shR: [44, -140], elR: [54, -62], haR: [58, 18], hipR: [24, -4], knR: [28, 122], ftR: [34, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-40, 262] },
    read: { hips: [0, 0], chest: [0, -88], neck: [0, -148], head: [0, -174], shR: [44, -138], elR: [58, -66], haR: [26, -88], shL: [-44, -138], elL: [-58, -66], haL: [-26, -88], hipR: [24, -4], knR: [28, 122], ftR: [34, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-34, 262] },
    drink: { hips: [0, 0], chest: [0, -88], neck: [0, -150], head: [-4, -184], shR: [44, -140], elR: [70, -96], haR: [16, -150], shL: [-44, -140], elL: [-54, -62], haL: [-58, 18], hipR: [24, -4], knR: [28, 122], ftR: [34, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-34, 262] },
    think: { hips: [0, 0], chest: [0, -88], neck: [0, -150], head: [6, -180], shR: [44, -140], elR: [66, -92], haR: [12, -146], shL: [-44, -140], elL: [-40, -66], haL: [30, -62], hipR: [24, -4], knR: [28, 122], ftR: [34, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-34, 262] },
    cheer: { hips: [0, 0], chest: [0, -90], neck: [0, -152], head: [0, -186], shR: [44, -142], elR: [92, -214], haR: [112, -290], shL: [-44, -142], elL: [-92, -214], haL: [-112, -290], hipR: [24, -4], knR: [32, 122], ftR: [44, 262], hipL: [-24, -4], knL: [-32, 122], ftL: [-44, 262] },
    sad: { hips: [0, 0], chest: [2, -84], neck: [6, -140], head: [10, -160], shR: [40, -128], elR: [44, -54], haR: [40, 24], shL: [-38, -128], elL: [-42, -54], haL: [-36, 24], hipR: [24, -4], knR: [26, 122], ftR: [30, 262], hipL: [-24, -4], knL: [-26, 122], ftL: [-30, 262] },
    kneel: { hips: [0, 120], chest: [0, 36], neck: [0, -24], head: [0, -52], shR: [44, -16], elR: [46, 42], haR: [8, 20], shL: [-44, -16], elL: [-46, 42], haL: [-8, 20], hipR: [24, 116], knR: [30, 250], ftR: [36, 262], hipL: [-24, 116], knL: [-30, 250], ftL: [-36, 262] },
    sitfloor: { hips: [0, 200], chest: [0, 112], neck: [0, 52], head: [0, 22], shR: [44, 62], elR: [78, 140], haR: [34, 186], shL: [-44, 62], elL: [-78, 140], haL: [-34, 186], hipR: [24, 196], knR: [108, 246], ftR: [-18, 258], hipL: [-24, 196], knL: [-108, 246], ftL: [18, 258] },
    sitplay: { hips: [0, 200], chest: [0, 112], neck: [0, 52], head: [0, 24], shR: [44, 62], elR: [80, 140], haR: [60, 196], shL: [-44, 62], elL: [-80, 140], haL: [-40, 196], hipR: [24, 196], knR: [108, 246], ftR: [-18, 258], hipL: [-24, 196], knL: [-108, 246], ftL: [18, 258] },
    sitread: { hips: [0, 200], chest: [0, 112], neck: [0, 54], head: [0, 30], shR: [44, 64], elR: [70, 130], haR: [26, 110], shL: [-44, 64], elL: [-70, 130], haL: [-26, 110], hipR: [24, 196], knR: [108, 246], ftR: [-18, 258], hipL: [-24, 196], knL: [-108, 246], ftL: [18, 258] },
    sitdrink: { hips: [0, 200], chest: [0, 112], neck: [0, 52], head: [-2, 20], shR: [44, 62], elR: [70, 104], haR: [16, 60], shL: [-44, 62], elL: [-78, 140], haL: [-34, 186], hipR: [24, 196], knR: [108, 246], ftR: [-18, 258], hipL: [-24, 196], knL: [-108, 246], ftL: [18, 258] },
    ride: { hips: [0, 0], chest: [0, -88], neck: [0, -150], head: [0, -182], shR: [44, -140], elR: [70, -70], haR: [40, -40], shL: [-44, -140], elL: [-70, -70], haL: [-40, -40], hipR: [24, -4], knR: [76, 60], ftR: [70, 140], hipL: [-24, -4], knL: [-76, 60], ftL: [-70, 140] },
    shout: { hips: [0, 0], chest: [0, -88], neck: [0, -152], head: [0, -186], shR: [44, -140], elR: [80, -110], haR: [24, -170], shL: [-44, -140], elL: [-80, -110], haL: [-24, -170], hipR: [24, -4], knR: [32, 122], ftR: [44, 262], hipL: [-24, -4], knL: [-32, 122], ftL: [-44, 262] },
    lie: { hips: [0, 236], chest: [-88, 236], neck: [-150, 236], head: [-184, 230], shR: [-140, 222], elR: [-70, 214], haR: [-10, 222], shL: [-140, 248], elL: [-70, 252], haL: [-10, 250], hipR: [4, 228], knR: [120, 232], ftR: [250, 236], hipL: [4, 244], knL: [120, 248], ftL: [250, 252] },
    lookup: { hips: [0, 0], chest: [0, -88], neck: [0, -152], head: [0, -190], shR: [44, -140], elR: [60, -64], haR: [40, 4], shL: [-44, -140], elL: [-60, -64], haL: [-40, 4], hipR: [24, -4], knR: [28, 122], ftR: [34, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-34, 262] },
    give: { hips: [0, 0], chest: [0, -88], neck: [0, -150], head: [4, -180], shR: [44, -138], elR: [100, -100], haR: [150, -96], shL: [-44, -138], elL: [-20, -80], haL: [40, -90], hipR: [24, -4], knR: [28, 122], ftR: [38, 262], hipL: [-24, -4], knL: [-28, 122], ftL: [-34, 262] }
  };
  var POSES = {}; for (var pk in BASE) POSES[pk] = sc(BASE[pk]);
  var JOINTS = ['hips', 'chest', 'neck', 'head', 'shR', 'elR', 'haR', 'shL', 'elL', 'haL', 'hipR', 'knR', 'ftR', 'hipL', 'knL', 'ftL'];
  function mix(a, b, u) { var o = {}; JOINTS.forEach(function (j) { o[j] = [lerp(a[j][0], b[j][0], u), lerp(a[j][1], b[j][1], u)]; }); o.rootY = lerp(a.rootY || 0, b.rootY || 0, u); o.groundY = lerp(a.groundY || 343, b.groundY || 343, u); return o; }
  function PT(p) { return p[0].toFixed(1) + ' ' + p[1].toFixed(1); }

  function makePuppet(parent, ch) {
    var outer = el('g', null, parent);
    var g = el('g', { filter: 'url(#boil)' }, outer);
    var sw = 8, HR = 50;
    var robe = el('path', { fill: BG, stroke: FG, 'stroke-width': 5, 'stroke-linejoin': 'round' }, g);
    var robeWash = el('path', { fill: ch.robeColor === 'red' ? AC : FG, 'fill-opacity': ch.robeColor === 'red' ? .35 : (ch.dark ? .45 : .1), stroke: 'none' }, g);
    if (!ch.robe) { robe.style.display = 'none'; robeWash.style.display = 'none'; }
    function limb() { return el('path', { fill: 'none', stroke: FG, 'stroke-width': sw, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g); }
    var legL = limb(), legR = limb(), spine = limb(), armL = limb(), armR = limb();
    var head = el('circle', { fill: BG, stroke: FG, 'stroke-width': sw }, g);
    var face = el('g', null, g);
    var eyeL = el('circle', { r: 4.5, fill: FG }, face), eyeR = el('circle', { r: 4.5, fill: FG }, face);
    var acc = el('g', null, g);
    buildAccessory(acc, ch.look || 'plain', HR);
    var holdG = el('g', null, g), holdKind = null, holdEls = {};
    var tag = null;
    if (ch.name) {
      tag = el('g', null, outer);
      var nlen = ch.name.length;
      el('rect', { x: -nlen * 19 - 16, y: -36, width: nlen * 38 + 32, height: 52, rx: 10, fill: BG, stroke: AC, 'stroke-width': 3 }, tag);
      var t = el('text', { x: 0, y: 4, 'text-anchor': 'middle', 'font-family': 'GW', 'font-size': 36, fill: AC }, tag);
      t.textContent = ch.name;
    }
    function setHold(kind, po) {
      if (kind !== holdKind) {
        for (var k in holdEls) holdEls[k].style.display = 'none';
        if (kind && HOLD[kind]) {
          if (!holdEls[kind]) { var hg = el('g', null, holdG); HOLD[kind].d.forEach(function (sh) { drawShape(hg, sh); }); holdEls[kind] = hg; }
          holdEls[kind].style.display = '';
        }
        holdKind = kind;
      }
      if (kind && HOLD[kind]) {
        var at = HOLD[kind].at, p;
        if (at === 'hands') p = [(po.haR[0] + po.haL[0]) / 2, (po.haR[1] + po.haL[1]) / 2];
        else if (at === 'handR') p = po.haR; else p = [po.hips[0], po.hips[1] - 20];
        holdEls[kind].setAttribute('transform', 'translate(' + PT(p) + ') scale(1.25)');
      }
    }
    var pup = {
      outer: outer, tag: tag,
      set: function (po, x, holdk) {
        var hc = [po.head[0], po.head[1] - HR * .3];
        head.setAttribute('cx', hc[0].toFixed(1)); head.setAttribute('cy', hc[1].toFixed(1)); head.setAttribute('r', HR);
        eyeL.setAttribute('cx', (hc[0] - 16).toFixed(1)); eyeL.setAttribute('cy', (hc[1] + 2).toFixed(1));
        eyeR.setAttribute('cx', (hc[0] + 16).toFixed(1)); eyeR.setAttribute('cy', (hc[1] + 2).toFixed(1));
        acc.setAttribute('transform', 'translate(' + PT(hc) + ')');
        spine.setAttribute('d', 'M' + PT(po.hips) + ' L' + PT(po.chest) + ' L' + PT(po.neck) + ' L' + PT([po.head[0], po.head[1] + HR * .55]));
        armR.setAttribute('d', 'M' + PT(po.shR) + ' L' + PT(po.elR) + ' L' + PT(po.haR));
        armL.setAttribute('d', 'M' + PT(po.shL) + ' L' + PT(po.elL) + ' L' + PT(po.haL));
        legR.setAttribute('d', 'M' + PT(po.hipR) + ' L' + PT(po.knR) + ' L' + PT(po.ftR));
        legL.setAttribute('d', 'M' + PT(po.hipL) + ' L' + PT(po.knL) + ' L' + PT(po.ftL));
        if (ch.robe) {
          // 長袍：肩→腰→膝下，下擺略寬
          var kR = po.knR, kL = po.knL, fR = po.ftR, fL = po.ftL;
          var hemR = [lerp(kR[0], fR[0], .5) + 40, lerp(kR[1], fR[1], .5)], hemL = [lerp(kL[0], fL[0], .5) - 40, lerp(kL[1], fL[1], .5)];
          var d = 'M' + PT([po.shL[0] - 6, po.shL[1] + 4]) + ' L' + PT([po.shR[0] + 6, po.shR[1] + 4]) + ' Q' + PT([po.hipR[0] + 34, po.hipR[1] - 20]) + ' ' + PT(hemR) +
            ' Q' + PT([(hemR[0] + hemL[0]) / 2, Math.max(hemR[1], hemL[1]) + 10]) + ' ' + PT(hemL) + ' Q' + PT([po.hipL[0] - 34, po.hipL[1] - 20]) + ' ' + PT([po.shL[0] - 6, po.shL[1] + 4]) + ' Z';
          robe.setAttribute('d', d); robeWash.setAttribute('d', d);
        }
        setHold(holdk, po);
        // 外層：位置＋大小；內層：腳底貼地
        g.setAttribute('transform', 'translate(0,' + (-(po.groundY || 343) + (po.rootY || 0)).toFixed(1) + ')');
        outer.setAttribute('transform', 'translate(' + x.toFixed(1) + ',' + (ch.y || GROUND) + ') scale(' + (ch.flip ? -1 : 1) * (ch.s || .7) + ',' + (ch.s || .7) + ')');
        if (tag) tag.setAttribute('transform', 'translate(0,' + (-(ch.tagY || 790)) + ') scale(' + (ch.flip ? -1 : 1) / (ch.s || .7) * .9 + ',' + 1 / (ch.s || .7) * .9 + ')');
      }
    };
    return pup;
  }
  function buildAccessory(g, look, R) {
    var S = function (d, o) { o = o || {}; var p = el('path', { d: d, fill: o.fill || 'none', stroke: o.red ? AC : FG, 'stroke-width': o.w || 6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g); if (o.fop != null) p.setAttribute('fill-opacity', o.fop); return p; };
    var looks = look.split(' ');
    looks.forEach(function (lk) {
      if (lk === 'kid') { S(ellD(-34, -R - 4, 16, 16), { fill: FG, fop: 1 }); S(ellD(34, -R - 4, 16, 16), { fill: FG, fop: 1 }); }
      if (lk === 'scholar') { S('M-40 ' + (-R + 8) + ' L-36 ' + (-R - 34) + ' L36 ' + (-R - 34) + ' L40 ' + (-R + 8) + ' Z', { fill: FG, fop: 1 }); S('M36 ' + (-R - 20) + ' q30 10 34 50', { w: 5 }); }
      if (lk === 'official') { S('M-44 ' + (-R + 12) + ' Q-46 ' + (-R - 44) + ' 0 ' + (-R - 46) + ' Q46 ' + (-R - 44) + ' 44 ' + (-R + 12) + ' Z', { fill: FG, fop: 1 }); S('M-44 ' + (-R - 8) + ' L-104 ' + (-R - 18) + ' M44 ' + (-R - 8) + ' L104 ' + (-R - 18), { w: 9 }); }
      if (lk === 'king') { S('M-66 ' + (-R - 26) + ' L66 ' + (-R - 26) + ' L60 ' + (-R - 40) + ' L-60 ' + (-R - 40) + ' Z', { fill: FG, fop: 1 }); S('M-30 ' + (-R + 6) + ' L-30 ' + (-R - 26) + ' L30 ' + (-R - 26) + ' L30 ' + (-R + 6), { fill: FG, fop: 1 });
        for (var i = -2; i <= 2; i++) S('M' + (i * 26) + ' ' + (-R - 26) + ' L' + (i * 26) + ' ' + (-R + 8), { w: 2.5, red: 1 }); }
      if (lk === 'woman') { S(ellD(0, -R - 14, 30, 22), { fill: FG, fop: 1 }); S('M-40 ' + (-R - 22) + ' L44 ' + (-R - 8), { w: 4, red: 1 }); S('M-46 -10 Q-56 30 -40 56 M46 -10 Q56 30 40 56', { w: 5 }); }
      if (lk === 'general') { S('M-50 ' + (-R + 16) + ' Q-50 ' + (-R - 50) + ' 0 ' + (-R - 52) + ' Q50 ' + (-R - 50) + ' 50 ' + (-R + 16), { fill: FG, fop: .6 }); S('M0 ' + (-R - 52) + ' L0 ' + (-R - 80), { w: 5 }); S('M0 ' + (-R - 80) + ' q-20 -20 0 -40 q20 20 0 40', { red: 1, w: 4, fill: AC, fop: .8 }); }
      if (lk === 'beard') { S('M-20 ' + (R * .55) + ' Q0 ' + (R * 1.7) + ' 20 ' + (R * .55), { w: 4 }); S('M0 ' + (R * .6) + ' L0 ' + (R * 1.6), { w: 3 }); }
      if (lk === 'old') { S('M-24 ' + (R * .5) + ' Q0 ' + (R * 1.9) + ' 24 ' + (R * .5), { w: 4, fill: '#fffaf0', fop: 1 }); S('M-28 -14 l14 4 M28 -14 l-14 4', { w: 3 }); }
      if (lk === 'hermit') { S('M-48 ' + (-R + 18) + ' Q0 ' + (-R - 50) + ' 48 ' + (-R + 18), { w: 5, fill: FG, fop: .25 }); S('M-14 ' + (-R - 22) + ' L0 ' + (-R - 40) + ' L14 ' + (-R - 22), { w: 4 }); }
      if (lk === 'monk') { S('M-18 ' + (-R * .4) + ' l0 6 M0 ' + (-R * .5) + ' l0 6 M18 ' + (-R * .4) + ' l0 6', { w: 4 }); }
      if (lk === 'servant') { S('M-40 ' + (-R + 4) + ' Q0 ' + (-R - 26) + ' 40 ' + (-R + 4) + ' Z', { fill: FG, fop: .8 }); }
      if (lk === 'blush') { S(ellD(-30, 18, 9, 6), { w: 0, fill: AC, fop: .5 }); S(ellD(30, 18, 9, 6), { w: 0, fill: AC, fop: .5 }); }
      if (lk === 'hat') { S('M-80 ' + (-R + 10) + ' Q0 ' + (-R - 70) + ' 80 ' + (-R + 10) + ' Z', { fill: FG, fop: .35 }); }
    });
  }

  // 一個小人在整段裡的動作表 → 任何時間的姿勢與位置（純函式）
  function scheduleFn(ch, entries, segT0, segT1) {
    var CL = window.INK_CLIPS || {};
    entries.sort(function (a, b) { return a.t0 - b.t0; });
    // 位置：每個帶 dx 的動作，在其時間內線性移動
    function xAt(t) {
      var x = ch.x || 960;
      entries.forEach(function (e) { if (e.dx) { var u = clamp((t - e.t0) / Math.max(.01, e.t1 - e.t0), 0, 1); x += e.dx * (e.ease === 'none' ? u : smooth(u) * .3 + u * .7); } });
      return x;
    }
    var STAND = POSES.stand;
    function poseOf(e, t) {
      var lt = t - e.t0;
      if (e.pose) return POSES[e.pose] || STAND;
      var clip = CL[e.clip];
      if (!clip) return STAND;
      var idx = Math.floor(lt * clip.fps * (e.speed || 1));
      idx = e.loop === false ? Math.min(idx, clip.frames.length - 1) : idx % clip.frames.length;
      var fr = clip.frames[idx], o = {};
      JOINTS.forEach(function (j) { o[j] = fr[j]; }); o.rootY = fr.rootY || 0; o.groundY = clip.groundY;
      return o;
    }
    return function (t) {
      var cur = null;
      for (var i = 0; i < entries.length; i++) if (t >= entries[i].t0 && t < entries[i].t1) cur = entries[i];
      var hold = ch.hold || null;
      if (!cur) {
        // 最近一個已結束且 keep 的姿勢
        var last = null; for (var j = 0; j < entries.length; j++) if (entries[j].t1 <= t && entries[j].keep) last = entries[j];
        if (last) return { po: poseOf(last, last.t1 - .001), x: xAt(t), hold: last.hold !== undefined ? last.hold : hold };
        return { po: STAND, x: xAt(t), hold: hold };
      }
      var po = poseOf(cur, t);
      var bin = cur.prevKeep ? 1 : smooth((t - cur.t0) / .35);
      var bout = cur.keep ? 1 : smooth((cur.t1 - t) / .3);
      var from = cur.prevKeep ? poseOf(cur.prevKeep, cur.prevKeep.t1 - .001) : STAND;
      var b = Math.min(bin, bout);
      if (cur.prevKeep && bin < 1) po = mix(from, po, smooth((t - cur.t0) / .35));
      else if (b < 1) po = mix(STAND, po, b);
      return { po: po, x: xAt(t), hold: cur.hold !== undefined ? cur.hold : hold };
    };
  }

  // ───────────────────────── 文字工具 ─────────────────────────
  var PUNCT = /[，。、；：？！「」『』（）《》〈〉…—　,.;:?!()\s·．]/;
  // chars: [{c, t}] t=null 表示標點（跟前一個字一起亮）
  function charSpans(container, chars, opts) {
    var spans = [];
    chars.forEach(function (ch) {
      var s = document.createElement('span'); s.textContent = ch.c;
      if (ch.key) s.className = 'key';
      container.appendChild(s); spans.push({ s: s, t: ch.t, key: ch.key });
    });
    var lastT = null;
    spans.forEach(function (o) {
      var t = o.t != null ? o.t : lastT;
      if (t == null) t = opts.t0;
      lastT = t;
      tl.fromTo(o.s, { color: opts.dim }, { color: o.key ? AC : FG, duration: .12, immediateRender: true }, t);
    });
    return spans;
  }
  function tagV(parent, text, t0) {
    var d = div('vtag', parent);
    text.split('').forEach(function (c) { var s = document.createElement('span'); s.textContent = c; d.appendChild(s); });
    tl.fromTo(d, { opacity: 0, y: -12 }, { opacity: 1, y: 0, duration: .8, immediateRender: true }, t0 + .3);
    return d;
  }
  function sealEl(parent, text, cls) {
    var d = div('seal ' + (cls || ''), parent);
    var t = text.split('');
    if (t.length === 4) d.innerHTML = '<span>' + t[2] + t[0] + '</span><span>' + t[3] + t[1] + '</span>';
    else d.innerHTML = '<span>' + t.join('') + '</span>';
    return d;
  }

  // ───────────────────────── 各種段落 ─────────────────────────
  var BOTTOM = H - 132;
  // 字幕：一句太長時，在標點處切成幾段，依序出現（每段一行）
  var SUBMAX = 27;
  function splitChunks(chars) {
    var chunks = [], cur = [], n = 0, lastBreak = -1;
    chars.forEach(function (ch) {
      cur.push(ch); if (!PUNCT.test(ch.c)) n++;
      if (PUNCT.test(ch.c) && /[，。；：？！、]/.test(ch.c)) lastBreak = cur.length;
      if (n > SUBMAX && lastBreak > 0) {
        chunks.push(cur.slice(0, lastBreak)); cur = cur.slice(lastBreak);
        n = cur.filter(function (c) { return !PUNCT.test(c.c); }).length; lastBreak = -1;
      }
    });
    if (cur.length) {
      if (chunks.length && cur.every(function (c) { return PUNCT.test(c.c); })) chunks[chunks.length - 1] = chunks[chunks.length - 1].concat(cur);
      else chunks.push(cur);
    }
    return chunks;
  }
  function firstT(ch) { for (var i = 0; i < ch.length; i++) if (ch[i].t != null) return ch[i].t; return null; }
  function subtitle(segDiv, ln) {
    if (!ln.cap || ln.nocap) return;
    var chunks = splitChunks(ln.chars);
    chunks.forEach(function (ch, k) {
      var d = div('sub', segDiv);
      charSpans(d, ch, { dim: 'rgba(43,38,34,.30)', t0: ln.t0 });
      var a = k === 0 ? ln.t0 - .05 : firstT(ch) - .08;
      var b = k === chunks.length - 1 ? ln.t1end - .05 : firstT(chunks[k + 1]) - .1;
      tl.fromTo(d, { opacity: 0 }, { opacity: 1, duration: .12, immediateRender: true }, a);
      tl.to(d, { opacity: 0, duration: .1 }, b);
    });
  }
  function card(segDiv, ln, c) {
    var d = div('card', segDiv);
    if (c.pos === 'right') d.classList.add('right');
    var inner = '';
    if (c.big) inner += '<div class="cbig">' + (c.ruby ? c.ruby : c.big) + '</div>';
    if (c.zy) inner += '<div class="czy">' + c.zy + '</div>';
    if (c.note) inner += '<div class="cnote">' + c.note + '</div>';
    d.innerHTML = inner;
    var t0 = ln.t0 + (c.at || 0), t1 = c.until != null ? c.until : ln.t1end;
    tl.fromTo(d, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: .35, immediateRender: true }, t0);
    tl.to(d, { opacity: 0, duration: .3 }, t1 - .3);
  }
  function balloon(segSvg, segDiv, pupInfo, ln, sy) {
    var who = pupInfo[sy.who || Object.keys(pupInfo)[0]];
    if (!who) return;
    var at = ln.t0 + (sy.at || .1) * (ln.t1 - ln.t0), dur = sy.dur || Math.max(1.8, ln.t1end - at);
    var st = who.fn(at), s = who.ch.s || .7;
    var headY = (who.ch.y || GROUND) + (-(st.po.groundY || 343) + (st.po.rootY || 0) + st.po.head[1] - 60) * s;
    var mouth = [st.x + st.po.head[0] * s * (who.ch.flip ? -1 : 1), headY + 40 * s];
    var n = sy.text.length, fs = 48, w = Math.max(220, n * fs * 1.06 + 90), h = 108;
    var side = sy.side || (st.x < 960 ? 1 : -1);
    var cx = clamp(mouth[0] + side * (w / 2 + 40), w / 2 + 30, W - w / 2 - 30), cy = clamp(sy.y || (headY - 150), 90, 620);
    var g = el('g', { filter: 'url(#boil)' }, segSvg);
    var tx = cx - side * (w / 2 - 50);
    el('path', { d: 'M' + (tx - 22) + ' ' + (cy + h / 2 - 8) + ' L' + mouth[0].toFixed(1) + ' ' + mouth[1].toFixed(1) + ' L' + (tx + 22) + ' ' + (cy + h / 2 - 8) + ' Z', fill: '#fffdf7', stroke: FG, 'stroke-width': 4, 'stroke-linejoin': 'round' }, g);
    el('rect', { x: cx - w / 2, y: cy - h / 2, width: w, height: h, rx: h / 2, fill: '#fffdf7', stroke: FG, 'stroke-width': 4 }, g);
    el('path', { d: 'M' + (tx - 18) + ' ' + (cy + h / 2 - 2) + ' L' + (tx + 18) + ' ' + (cy + h / 2 - 2), stroke: '#fffdf7', 'stroke-width': 7 }, g);
    var t = div('balloon', segDiv, sy.text);
    t.style.left = (cx - w / 2) + 'px'; t.style.top = (cy - h / 2) + 'px'; t.style.width = w + 'px'; t.style.height = h + 'px'; t.style.fontSize = fs + 'px';
    gsap.set(g, { svgOrigin: mouth[0] + ' ' + mouth[1] });
    tl.fromTo(g, { scale: 0, opacity: 1 }, { scale: 1, duration: .4, ease: 'back.out(1.8)', immediateRender: true }, at);
    tl.fromTo(t, { opacity: 0 }, { opacity: 1, duration: .25, immediateRender: true }, at + .15);
    tl.to([g, t], { opacity: 0, duration: .25 }, at + dur - .25);
  }

  function buildStory(seg, sg, sd) {
    // 背景道具
    (seg.props || []).forEach(function (p, i) {
      var t0 = p.line != null ? seg.lines[p.line].t0 + (p.at || 0) : seg.t0 + .2 + (p.d != null ? p.d : i * .25);
      var g = placeProp(sg, p, t0);
      if (!g) return;
      if (p.hideLine != null) tl.to(g, { opacity: 0, duration: .5 }, seg.lines[p.hideLine].t0);
      (p.moves || []).forEach(function (m) {
        var mt = seg.lines[m.line].t0 + (m.at || 0);
        var tr = g.getAttribute('transform');
        var sx = (p.flip ? -1 : 1) * (p.s || 1), sy = p.s || 1;
        var x0 = p.x || 0, y0 = p.y == null ? GROUND : p.y;
        var prev = p._cur || [x0, y0];
        var nx = prev[0] + (m.dx || 0), ny = prev[1] + (m.dy || 0);
        var proxy = { u: 0 };
        (function (a, b) {
          tl.fromTo(proxy, { u: 0 }, { u: 1, duration: m.dur || 2, ease: m.ease || 'power1.inOut', immediateRender: false, onUpdate: function () {
            g.setAttribute('transform', 'translate(' + lerp(a[0], b[0], proxy.u).toFixed(1) + ',' + lerp(a[1], b[1], proxy.u).toFixed(1) + ') scale(' + sx + ',' + sy + ')');
          } }, mt);
        })(prev, [nx, ny]);
        p._cur = [nx, ny];
      });
    });
    // 小人
    var info = {};
    (seg.chars || []).forEach(function (ch) {
      var entries = [];
      seg.lines.forEach(function (ln) {
        var acts = ln.act && (Array.isArray(ln.act) ? (ch.id === seg.chars[0].id ? ln.act : null) : ln.act[ch.id]);
        if (!acts) return;
        var t = ln.t0, span = ln.t1end - ln.t0;
        acts.forEach(function (a) {
          var st = a.at != null ? ln.t0 + a.at * span : t;
          var du = a.dur == null || a.dur >= 99 ? null : a.dur;
          entries.push({ t0: st, t1: du == null ? -1 : st + du, clip: a.clip, pose: a.pose, dx: a.dx || 0, loop: a.loop, keep: !!a.keep, hold: a.hold, speed: a.speed, ease: a.ease });
          t = du == null ? st : st + du;
        });
      });
      // dur:99 → 做到下一個動作或段落結束
      entries.sort(function (a, b) { return a.t0 - b.t0; });
      entries.forEach(function (e, i) { if (e.t1 < 0) e.t1 = i + 1 < entries.length ? entries[i + 1].t0 : seg.t1; });
      entries.forEach(function (e, i) { if (i > 0 && entries[i - 1].keep && Math.abs(entries[i - 1].t1 - e.t0) < .05) e.prevKeep = entries[i - 1]; });
      var fn = scheduleFn(ch, entries, seg.t0, seg.t1);
      var holder = el('g', null, sg);
      var pup = makePuppet(holder, ch);
      info[ch.id] = { ch: ch, fn: fn, pup: pup };
      var st0 = fn(seg.t0); pup.set(st0.po, st0.x, st0.hold);
      var appear = ch.enterLine != null ? seg.lines[ch.enterLine].t0 : seg.t0 + .4;
      tl.fromTo(holder, { opacity: 0 }, { opacity: 1, duration: .6, immediateRender: true }, appear);
      if (ch.exitLine != null) tl.to(holder, { opacity: 0, duration: .5 }, seg.lines[ch.exitLine].t0);
      var proxy = { u: 0 }, len = seg.t1 - seg.t0;
      tl.fromTo(proxy, { u: 0 }, { u: 1, duration: len, ease: 'none', immediateRender: false, onUpdate: function () {
        var s = fn(seg.t0 + proxy.u * len); pup.set(s.po, s.x, s.hold);
      } }, seg.t0);
    });
    // 每句：字幕、小卡、泡泡、震動
    seg.lines.forEach(function (ln) {
      subtitle(sd, ln);
      if (ln.card) card(sd, ln, ln.card);
      (ln.say ? (Array.isArray(ln.say) ? ln.say : [ln.say]) : []).forEach(function (sy) { balloon(sg, sd, info, ln, sy); });
      if (ln.shake) { var sh = { u: 0 }; tl.fromTo(sh, { u: 0 }, { u: 1, duration: .8, immediateRender: false, onUpdate: function () { var a = (1 - sh.u) * 12 * Math.sin(sh.u * 60); sg.setAttribute('transform', 'translate(' + a.toFixed(1) + ',0)'); }, onComplete: function () { sg.setAttribute('transform', ''); } }, ln.t0 + (ln.shake.at || 0) * (ln.t1 - ln.t0)); }
    });
  }

  function buildText(seg, sg, sd) {
    // 淡淡山水背景
    placeProp(sg, { k: 'mountain', x: 1500, y: 900, w: 900, h: 260, seed: seg.seed || 5, op: .2, dd: 1.6 }, seg.t0 + .1);
    placeProp(sg, { k: 'mountain', x: 380, y: 920, w: 700, h: 170, seed: (seg.seed || 5) + 4, op: .15, dd: 1.6 }, seg.t0 + .3);
    if (seg.tag) tagV(sd, seg.tag, seg.t0);
    var hd = div('thead', sd, seg.head || '');
    tl.fromTo(hd, { opacity: 0 }, { opacity: 1, duration: .5, immediateRender: true }, seg.t0 + .2);
    var box = div('tbody', sd);
    var all = []; seg.lines.forEach(function (ln) { all = all.concat(ln.chars); });
    var n = all.filter(function (c) { return !PUNCT.test(c.c); }).length;
    var fs = seg.fs || (n <= 40 ? 76 : n <= 70 ? 66 : n <= 110 ? 58 : n <= 160 ? 50 : n <= 230 ? 44 : 38);
    box.style.fontSize = fs + 'px';
    if (seg.poem) { box.classList.add('poem'); }
    seg.lines.forEach(function (ln, i) {
      var sp = document.createElement('span'); box.appendChild(sp);
      charSpans(sp, ln.chars, { dim: 'rgba(43,38,34,.20)', t0: ln.t0 });
      if (!seg.poem && ln.br) box.appendChild(document.createElement('br'));
    });
    if (seg.poem && !seg.fs) {
      var maxLen = 0; seg.lines.forEach(function (ln) { maxLen = Math.max(maxLen, ln.chars.length); });
      fs = Math.min(fs, 72, Math.floor((H - 190 - 150) / (seg.lines.length * 1.75)), Math.floor((W - 420) / (maxLen + 1)));
      box.style.fontSize = fs + 'px'; box.style.lineHeight = '1.75';
    }
    // 太長放不下就自動縮小字
    if (!seg.poem) for (var k = 0; k < 14 && (box.scrollHeight > box.clientHeight + 2 || box.scrollWidth > box.clientWidth + 2); k++) { fs = Math.round(fs * .92); box.style.fontSize = fs + 'px'; }
    tl.fromTo(box, { opacity: 0 }, { opacity: 1, duration: .6, immediateRender: true }, seg.t0 + .3);
    seg.lines.forEach(function (ln) { if (ln.card) card(sd, ln, Object.assign({ pos: 'right' }, ln.card)); });
  }

  function buildTitle(seg, sg, sd) {
    placeProp(sg, { k: 'mountain', x: 1450, y: 860, w: 1000, h: 380, seed: 21, op: .55, dd: 2 }, seg.t0 + .2);
    placeProp(sg, { k: 'mountain', x: 520, y: 900, w: 900, h: 220, seed: 8, op: .35, dd: 2 }, seg.t0 + .5);
    placeProp(sg, { k: 'sun', x: 1720, y: 560, r: 54 }, seg.t0 + .8);
    var t = div('ttitle', sd);
    seg.title.split('').forEach(function (c, i) { var s = document.createElement('span'); s.textContent = c; t.appendChild(s); tl.fromTo(s, { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: .5, immediateRender: true }, seg.t0 + .5 + i * .18); });
    var a = div('tauthor', sd, seg.author || '');
    tl.fromTo(a, { opacity: 0 }, { opacity: 1, duration: .6, immediateRender: true }, seg.t0 + 1.2 + seg.title.length * .18);
    if (seg.src) { var s2 = div('tsrc', sd, seg.src); tl.fromTo(s2, { opacity: 0 }, { opacity: 1, duration: .6, immediateRender: true }, seg.t0 + 1.6 + seg.title.length * .18); }
    var se = sealEl(sd, seg.seal || '翠讀', 'tseal');
    tl.fromTo(se, { opacity: 0, scale: 1.6 }, { opacity: 1, scale: 1, duration: .35, ease: 'power3.in', immediateRender: true }, seg.t0 + 2.0 + seg.title.length * .18);
    seg.lines.forEach(function (ln) { subtitle(sd, ln); });
  }

  function buildWords(seg, sg, sd) {
    if (seg.tag) tagV(sd, seg.tag, seg.t0);
    var hd = div('thead', sd, seg.head || '字音字形');
    tl.fromTo(hd, { opacity: 0 }, { opacity: 1, duration: .5, immediateRender: true }, seg.t0 + .2);
    var grid = div('wgrid', sd);
    var items = seg.items || [];
    if (items.length > 6) grid.classList.add('many');
    items.forEach(function (it, i) {
      var c = div('witem', grid, '<div class="ww">' + it.w + '</div><div class="wz">' + it.zy + '</div><div class="wm">' + (it.m || '') + '</div>');
      var ln = seg.lines[it.line != null ? it.line : Math.min(i + (seg.lines.length > items.length ? 1 : 0), seg.lines.length - 1)];
      tl.fromTo(c, { opacity: 0, y: 20 }, { opacity: 1, y: 0, duration: .4, immediateRender: true }, ln.t0);
    });
    seg.lines.forEach(function (ln) { subtitle(sd, ln); });
  }

  function buildEnd(seg, sg, sd) {
    placeProp(sg, { k: 'mountain', x: 960, y: 880, w: 1500, h: 300, seed: 31, op: .4, dd: 2 }, seg.t0 + .2);
    var b = div('ebig', sd);
    (seg.big || '').split('').forEach(function (c, i) { var s = document.createElement('span'); s.textContent = c; b.appendChild(s); tl.fromTo(s, { opacity: 0, scale: 1.3 }, { opacity: 1, scale: 1, duration: .5, immediateRender: true }, seg.t0 + .4 + i * .25); });
    if (seg.small) { var sm = div('esmall', sd, seg.small); tl.fromTo(sm, { opacity: 0 }, { opacity: 1, duration: .6, immediateRender: true }, seg.t0 + 1.2 + (seg.big || '').length * .25); }
    var se = sealEl(sd, seg.seal || '翠讀', 'eseal');
    tl.fromTo(se, { opacity: 0, scale: 1.6 }, { opacity: 1, scale: 1, duration: .35, ease: 'power3.in', immediateRender: true }, seg.t0 + 1.6 + (seg.big || '').length * .25);
    var cr = div('ecredit', sd, D.credit || '');
    tl.fromTo(cr, { opacity: 0 }, { opacity: 1, duration: .6, immediateRender: true }, seg.t1 - 4);
    seg.lines.forEach(function (ln) { subtitle(sd, ln); });
  }

  D.segs.forEach(function (seg, i) {
    var sg = el('g', null, world);
    var sd = div('seg', overlay);
    var fn = { title: buildTitle, text: buildText, story: buildStory, words: buildWords, end: buildEnd }[seg.type];
    fn(seg, sg, sd);
    if (seg.type === 'story' && seg.tag) tagV(sd, seg.tag, seg.t0);
    if (seg.type === 'story' && seg.head) { var hd = div('shead', sd, seg.head); tl.fromTo(hd, { opacity: 0 }, { opacity: 1, duration: .5, immediateRender: true }, seg.t0 + .2); }
    // 進出場
    tl.fromTo([sg, sd], { opacity: 0 }, { opacity: 1, duration: .5, immediateRender: true }, seg.t0);
    if (i < D.segs.length - 1) tl.to([sg, sd], { opacity: 0, duration: .5 }, seg.t1);
    tl.set([sg, sd], { visibility: 'hidden' }, Math.max(0, seg.t0 - .01));
    tl.set([sg, sd], { visibility: 'visible' }, seg.t0);
    if (i < D.segs.length - 1) tl.set([sg, sd], { visibility: 'hidden' }, seg.t1 + .52);
  });

  // 線條微微抖動（手繪感）
  var turb = document.getElementById('boilTurb'), bp = { s: 0 };
  tl.fromTo(bp, { s: 0 }, { s: Math.floor(D.total * 8), duration: D.total, ease: 'none', immediateRender: false, onUpdate: function () { turb.setAttribute('seed', 1 + (Math.floor(bp.s) % 6)); } }, 0);
  tl.set({}, {}, D.total);
})();

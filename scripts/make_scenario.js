#!/usr/bin/env node
// docs/base-visual.html 의 애니메이션을 처음부터 끝까지 재생해 docs/scenario.svg 를 만든다.
// 페이지의 스크립트를 그대로 실행하고(화면 대신 그리기 명령을 받아 적는다), 움직이는 것은 SVG 애니메이션으로 옮긴다.
//
//   node scripts/make_scenario.js                    다시 생성 (저장소 루트에서)
//   node scripts/make_scenario.js --frame 20 a.svg   20초 때의 한 장면만 저장 (확인용)
//
// Node.js 가 없으면 gjs 로도 실행된다 (gjs scripts/make_scenario.js).
'use strict';

var io = (typeof process !== 'undefined' && process.versions && process.versions.node)
  ? { read: function (f) { return require('fs').readFileSync(f, 'utf8'); },
      write: function (f, s) { require('fs').writeFileSync(f, s); },
      args: process.argv.slice(2), log: function (s) { console.log(s); } }
  : (function () {
      var GLib = imports.gi.GLib;
      return { read: function (f) { return new TextDecoder().decode(GLib.file_get_contents(f)[1]); },
        write: function (f, s) { GLib.file_set_contents(f, s); },
        args: ARGV, log: function (s) { print(s); } };
    })();

var PAGE = 'docs/base-visual.html', OUT = 'docs/scenario.svg';
var DT = 0.025, EVERY = 2, HOLD = 3;          // 계산 간격(초), 몇 번에 한 번 적을지, 끝난 뒤 멈춰 있는 시간(초)
var VIEW_WIDTH = 864;                         // 글자의 최소 크기를 정하는 화면 폭 (README 에 보이는 폭)

// ---- 숫자와 속성
function n(v) { var s = (Math.round(v * 100) / 100).toString(); return s === '-0' ? '0' : s; }
function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;'); }
function attrs(o) {
  return Object.keys(o).filter(function (k) { return o[k] !== null && o[k] !== undefined && o[k] !== ''; })
    .map(function (k) { return ' ' + k + '="' + o[k] + '"'; }).join('');
}

// ---- 그리기 명령을 SVG 요소로 받아 적는 캔버스
function Recorder() {
  var st, stack, d, cur, out, clipN = 0, self = this;
  function fresh() { return { fillStyle: '#000', strokeStyle: '#000', lineWidth: 1, lineJoin: 'miter', lineCap: 'butt', dash: [], globalAlpha: 1,
    font: '10px sans-serif', textAlign: 'left', textBaseline: 'alphabetic', m: [1, 0, 0, 1, 0, 0], clip: null }; }
  function mul(a, b) { return [a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
    a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5]]; }
  function common() {
    var m = st.m, o = {};
    if (m.some(function (v, i) { return Math.abs(v - [1, 0, 0, 1, 0, 0][i]) > 1e-9; })) {
      o.transform = (Math.abs(m[0] - 1) < 1e-9 && Math.abs(m[3] - 1) < 1e-9 && Math.abs(m[1]) < 1e-9 && Math.abs(m[2]) < 1e-9)
        ? 'translate(' + n(m[4]) + ' ' + n(m[5]) + ')' : 'matrix(' + m.map(function (v) { return (Math.round(v * 1e4) / 1e4).toString(); }).join(' ') + ')';
    }
    if (st.clip) o['clip-path'] = 'url(#' + st.clip + ')';
    return o;
  }
  function fillAttrs() { var o = { fill: st.fillStyle }; if (st.globalAlpha < 1) o['fill-opacity'] = n(st.globalAlpha); return o; }
  function strokeAttrs() {
    var o = { fill: 'none', stroke: st.strokeStyle, 'stroke-width': n(st.lineWidth) };
    if (st.globalAlpha < 1) o['stroke-opacity'] = n(st.globalAlpha);
    if (st.dash.length) o['stroke-dasharray'] = st.dash.map(n).join(' ');
    return o;
  }
  function pathStroke() { var o = strokeAttrs(); if (st.lineCap !== 'butt') o['stroke-linecap'] = st.lineCap; if (st.lineJoin !== 'miter') o['stroke-linejoin'] = st.lineJoin; return o; }
  function emit(tag, a, b, body) { out.push('<' + tag + attrs(Object.assign({}, a, b, common())) + (body === undefined ? '/>' : '>' + body + '</' + tag + '>')); }
  function to(c, x, y) { d += c + n(x) + ' ' + n(y); cur = [x, y]; }

  ['fillStyle', 'strokeStyle', 'lineWidth', 'lineJoin', 'lineCap', 'globalAlpha', 'font', 'textAlign', 'textBaseline'].forEach(function (k) {
    Object.defineProperty(self, k, { get: function () { return st[k]; }, set: function (v) { st[k] = v; } });
  });
  this.start = function () { st = fresh(); stack = []; d = ''; cur = [0, 0]; out = []; };
  this.take = function () { var o = out; out = []; return o; };
  this.setLineDash = function (a) { st.dash = a.slice(); };
  this.save = function () { stack.push(Object.assign({}, st, { m: st.m.slice(), dash: st.dash.slice() })); };
  this.restore = function () { st = stack.pop(); };
  this.setTransform = function () { st.m = [1, 0, 0, 1, 0, 0]; };          // 화면 배율은 viewBox 가 맡는다
  this.translate = function (x, y) { st.m = mul(st.m, [1, 0, 0, 1, x, y]); };
  this.rotate = function (a) { st.m = mul(st.m, [Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), 0, 0]); };
  this.scale = function (x, y) { st.m = mul(st.m, [x, 0, 0, y, 0, 0]); };
  this.fillRect = function (x, y, w, h) { emit('rect', { x: n(x), y: n(y), width: n(w), height: n(h) }, fillAttrs()); };
  this.strokeRect = function (x, y, w, h) { emit('rect', { x: n(x), y: n(y), width: n(w), height: n(h) }, strokeAttrs()); };
  this.beginPath = function () { d = ''; };
  this.moveTo = function (x, y) { to('M', x, y); };
  this.lineTo = function (x, y) { to(d ? 'L' : 'M', x, y); };
  this.closePath = function () { d += 'Z'; };
  this.rect = function (x, y, w, h) { d += 'M' + n(x) + ' ' + n(y) + 'h' + n(w) + 'v' + n(h) + 'h' + n(-w) + 'Z'; cur = [x, y]; };
  this.arc = function (x, y, r, a0, a1) { this.ellipse(x, y, r, r, 0, a0, a1); };
  this.ellipse = function (x, y, rx, ry, rot, a0, a1) {
    if (rot) throw new Error('ellipse: 기울인 타원은 옮기지 못함');
    if (Math.abs(a1 - a0) >= 2 * Math.PI - 1e-6) {
      d += 'M' + n(x + rx) + ' ' + n(y) + 'A' + n(rx) + ' ' + n(ry) + ' 0 1 1 ' + n(x - rx) + ' ' + n(y) + 'A' + n(rx) + ' ' + n(ry) + ' 0 1 1 ' + n(x + rx) + ' ' + n(y) + 'Z';
      cur = [x + rx, y]; return;
    }
    to(d ? 'L' : 'M', x + rx * Math.cos(a0), y + ry * Math.sin(a0));
    d += 'A' + n(rx) + ' ' + n(ry) + ' 0 ' + (a1 - a0 > Math.PI ? 1 : 0) + ' 1 ' + n(x + rx * Math.cos(a1)) + ' ' + n(y + ry * Math.sin(a1));
    cur = [x + rx * Math.cos(a1), y + ry * Math.sin(a1)];
  };
  this.arcTo = function (x1, y1, x2, y2, r) {
    var ax = cur[0] - x1, ay = cur[1] - y1, bx = x2 - x1, by = y2 - y1, la = Math.hypot(ax, ay), lb = Math.hypot(bx, by);
    if (la < 1e-9 || lb < 1e-9 || r <= 0) { to('L', x1, y1); return; }
    ax /= la; ay /= la; bx /= lb; by /= lb;
    var half = Math.acos(Math.max(-1, Math.min(1, ax * bx + ay * by))) / 2, t = r / Math.tan(half);
    to('L', x1 + ax * t, y1 + ay * t);
    d += 'A' + n(r) + ' ' + n(r) + ' 0 0 ' + ((-ax) * by - (-ay) * bx > 0 ? 1 : 0) + ' ' + n(x1 + bx * t) + ' ' + n(y1 + by * t);
    cur = [x1 + bx * t, y1 + by * t];
  };
  this.fill = function () { emit('path', { d: d }, fillAttrs()); };
  this.stroke = function () { emit('path', { d: d }, pathStroke()); };
  this.clip = function () {                    // 자르는 모양과 잘리는 것을 같은 좌표에서 그린다고 본다
    var id = 'clip' + (++clipN);
    out.push('<clipPath id="' + id + '"><path d="' + d + '"/></clipPath>'); st.clip = id;
  };
  function fontOf() { var m = /^\s*(\d+)?\s*([\d.]+)px/.exec(st.font) || []; return { weight: m[1] || '400', size: parseFloat(m[2] || '10') }; }
  this.measureText = function (s) {
    var f = fontOf(), w = 0;
    for (var i = 0; i < s.length; i++) { var c = s.charCodeAt(i); w += c > 0x2e80 ? f.size : c === 32 ? f.size * 0.3 : f.size * 0.6; }
    return { width: w };
  };
  this.fillText = function (s, x, y) {
    var f = fontOf(), o = { x: n(x), y: n(y), 'font-size': n(f.size), 'font-weight': f.weight };
    if (st.textAlign === 'center') o['text-anchor'] = 'middle'; else if (st.textAlign === 'right') o['text-anchor'] = 'end';
    if (st.textBaseline === 'middle') o['dominant-baseline'] = 'central';
    emit('text', o, fillAttrs(), esc(s));
  };
  this.start();
}

// ---- 페이지를 화면 없이 실행
function loadPage() {
  var html = io.read(PAGE), colors = {}, m, re = /--([a-z-]+):\s*(#[0-9a-fA-F]+)/g;
  while ((m = re.exec(html))) if (!(m[1] in colors)) colors[m[1]] = m[2];   // 처음 나오는 값이 밝은 화면의 색
  var a = html.lastIndexOf('<script>'), b = html.lastIndexOf('</script>');
  if (a < 0 || b < a) throw new Error(PAGE + ' 에서 스크립트를 찾지 못함');
  var rec = new Recorder();
  function element() {
    return { textContent: '', className: '', innerHTML: '', disabled: false, clientWidth: VIEW_WIDTH, width: 0, height: 0, style: {},
      classList: { toggle: function () {} }, setAttribute: function () {}, removeAttribute: function () {}, getAttribute: function () { return null; },
      addEventListener: function () {}, appendChild: function () {}, getContext: function () { return rec; } };
  }
  var win = { addEventListener: function () {}, devicePixelRatio: 1 };
  var doc = { querySelector: element, querySelectorAll: function () { return []; }, createElement: element, documentElement: element() };
  var style = function () { return { getPropertyValue: function (k) { return colors[k.replace(/^--/, '')] || ''; } }; };
  new Function('window', 'document', 'location', 'getComputedStyle', 'performance', 'requestAnimationFrame', 'setTimeout', html.slice(a + 8, b))(
    win, doc, { hash: '' }, style, { now: function () { return 0; } }, function () {}, function () {});
  if (!win.baseVisual) throw new Error(PAGE + ' 에 window.baseVisual 이 없음');
  return { bv: win.baseVisual, rec: rec, colors: colors };
}

// ---- 시간에 따라 바뀌는 값: [{t, v: [숫자...], key}] 를 줄여 SVG 애니메이션으로
function simplify(track, tol) {                 // 곧은 구간의 중간 점을 뺀다. key 가 바뀌는 곳은 끊어서 그대로 둔다
  var keep = [true];
  function rdp(i, j) {
    var worst = 0, at = -1, a = track[i], b = track[j];
    for (var k = i + 1; k < j; k++) {
      var w = (track[k].t - a.t) / (b.t - a.t), e = 0;
      for (var c = 0; c < a.v.length; c++) e = Math.max(e, Math.abs(track[k].v[c] - (a.v[c] + (b.v[c] - a.v[c]) * w)));
      if (e > worst) { worst = e; at = k; }
    }
    if (worst > tol) { keep[at] = true; rdp(i, at); rdp(at, j); }
  }
  var start = 0;
  for (var i = 1; i <= track.length; i++) {
    if (i === track.length || track[i].key !== track[i - 1].key) { keep[start] = keep[i - 1] = true; rdp(start, i - 1); start = i; }
  }
  var out = [];
  track.forEach(function (p, i) {
    if (!keep[i]) return;
    if (out.length && p.key !== track[i - 1].key) out.push({ t: p.t - 1e-3, v: out[out.length - 1].v });   // 바뀌기 직전까지 앞의 값
    out.push(p);
  });
  return out;
}
function moving(track) { return track.some(function (p) { return p.v.some(function (x, c) { return Math.abs(x - track[0].v[c]) > 1e-6; }); }); }
function unwrap(track) {                         // 각도가 ±180도에서 튀지 않게 잇는다 (도)
  for (var i = 1; i < track.length; i++) {
    var dlt = track[i].v[0] - track[i - 1].v[0];
    track[i].v[0] -= 360 * Math.round(dlt / 360);
  }
  return track;
}
function Anim(dur) {
  function times(pts) { return pts.map(function (p) { return (Math.round(Math.max(0, Math.min(1, p.t / dur)) * 1e4) / 1e4).toString(); }).join(';'); }
  function ends(pts) {                           // 처음과 끝을 0 과 1 에 맞춘다
    pts = pts.slice();
    if (pts[0].t > 0) pts.unshift({ t: 0, v: pts[0].v });
    if (pts[pts.length - 1].t < dur) pts.push({ t: dur, v: pts[pts.length - 1].v });
    return pts;
  }
  var tail = ' dur="' + n(dur) + 's" repeatCount="indefinite"/>';
  this.transform = function (type, track, tol) {
    var first = type + '(' + track[0].v.map(n).join(' ') + ')';
    if (!moving(track)) return { attr: first, anim: '' };
    var pts = ends(simplify(track, tol));
    return { attr: first, anim: '<animateTransform attributeName="transform" type="' + type + '" values="' +
      pts.map(function (p) { return p.v.map(n).join(' '); }).join(';') + '" keyTimes="' + times(pts) + '"' + tail };
  };
  this.points = function (track, tol) {
    var first = track[0].v.map(n).join(' ');
    if (!moving(track)) return { attr: first, anim: '' };
    var pts = ends(simplify(track, tol));
    return { attr: first, anim: '<animate attributeName="points" values="' + pts.map(function (p) { return p.v.map(n).join(' '); }).join(';') +
      '" keyTimes="' + times(pts) + '"' + tail };
  };
  this.shown = function (flags) {                // [{t, on}] → 보였다 안 보였다
    var pts = [{ t: 0, v: [flags[0].on ? 1 : 0] }];
    flags.forEach(function (f) { if ((f.on ? 1 : 0) !== pts[pts.length - 1].v[0]) pts.push({ t: f.t, v: [f.on ? 1 : 0] }); });
    if (pts.length === 1) return { attr: String(pts[0].v[0]), anim: '', ever: !!pts[0].v[0] };
    return { attr: String(pts[0].v[0]), ever: true, anim: '<animate attributeName="opacity" calcMode="discrete" values="' +
      pts.map(function (p) { return p.v[0]; }).join(';') + '" keyTimes="' + times(pts) + '"' + tail };
  };
}

// ---- 재생하며 상태를 적는다
function deg(a) { return a * 180 / Math.PI; }
function snapshot(bv) {
  var st = bv.state(), S = st.S;
  return {
    t: S.t,
    trucks: S.trucks.map(function (tr) {
      var h = bv.hitchOf(tr), route = null;
      if (tr.mode === 'drive' && tr.route.length) route = [[tr.x, tr.y]].concat(tr.route.map(function (k) { return bv.NODES[k]; }));
      return { pos: [tr.x, tr.y], th: deg(tr.th), hitch: h, tt: deg(tr.tt), lidar: tr.mode === 'drive', badge: bv.truckBadge(tr) || '',
        name: bv.namePos(tr), badgeAt: bv.badgePos(tr), route: route, routeKey: tr.route.join('>') };
    }),
    cargo: S.missions.map(function (m, mi) { var p = bv.cargoPos(mi); return { pos: [p[0], p[1]], rot: deg(p[2]) }; }),
    arms: st.arms.map(function (arm) {
      var r = bv.reach(arm), a1 = deg(Math.atan2(r.elbow[1] - arm.base[1], r.elbow[0] - arm.base[0]));
      return { a1: a1, a2: deg(Math.atan2(r.tip[1] - r.elbow[1], r.tip[0] - r.elbow[0])) - a1, tip: r.tip };
    }),
    people: Object.keys(S.walk).map(function (k) { return { pos: [S.walk[k].x, bv.personY(k)], seen: S.walk[k].seen }; }),
    blocks: Object.keys(bv.BLOCKS).map(function (k) { return !!S.blocks[k]; })
  };
}
function play(bv) {
  bv.reset();
  var frames = [snapshot(bv)], i = 0, guard = 0;
  for (;;) {
    var S = bv.state().S;
    if (S.phase === 'done' && S.phaseT >= HOLD) break;
    if (++guard > 400 / DT) throw new Error('재생이 끝나지 않음 (400초를 넘김)');
    bv.tick(DT);
    if (++i % EVERY === 0) frames.push(snapshot(bv));
  }
  return frames;
}

// ---- 조립
function build() {
  var page = loadPage(), bv = page.bv, rec = page.rec, C = page.colors, TK = bv.TK;
  function shape(fn) { rec.start(); fn(); return rec.take().join(''); }
  function g(a, body) { return '<g' + attrs(a) + '>' + body + '</g>'; }

  if (io.args[0] === '--frame') {                // 한 장면: 페이지가 그리는 그대로
    var until = parseFloat(io.args[1]), file = io.args[2];
    if (!(until >= 0) || !file) throw new Error('사용법: --frame <초> <파일.svg>');
    bv.reset();
    while (bv.state().S.t < until) bv.tick(DT);
    return { file: file, svg: head('tinyhaul 시나리오 ' + until + '초', '') + shape(bv.draw) + '\n</svg>\n' };
  }

  var frames = play(bv), dur = frames[frames.length - 1].t, A = new Anim(dur);
  var S0 = bv.state().S;
  function track(pick, key) { return frames.map(function (f) { var p = { t: f.t, v: pick(f) }; if (key) p.key = key(f); return p; }); }
  function moved(type, tr, tol, body) { var a = A.transform(type, tr, tol); return g({ transform: a.attr }, a.anim + body); }
  function shownIf(pick, body, extra) {
    var a = A.shown(frames.map(function (f) { return { t: f.t, on: pick(f) }; }));
    if (!a.ever) return '';
    return g(Object.assign({ opacity: a.anim ? a.attr : null }, extra || {}), a.anim + body);
  }
  bv.reset();
  var out = [head('tinyhaul 시나리오',
    '트럭 두 대가 차고에서 나와 적재소에서 화물을 싣고, 하역장 도크에 후진으로 붙여 내리고, 길가 충전 자리에서 충전한 뒤 차고에 후진으로 들어가는 한 바퀴. ' +
    '트레일러는 연결 고리에서 꺾인다. 약 ' + Math.round(dur) + '초마다 되풀이된다.')];
  out.push(g({ id: 'ground' }, '\n' + shape(bv.shapes.ground).replace(/></g, '>\n<') + '\n'));
  out.push(g({ id: 'stations' }, '\n' + shape(bv.shapes.stations).replace(/></g, '>\n<') + '\n'));

  var person = shape(function () { bv.shapes.person(false); }), seen = shape(function () { bv.shapes.person(true); }).slice(person.length);
  out.push(g({ id: 'people' }, '\n' + frames[0].people.map(function (_, i) {
    return moved('translate', track(function (f) { return f.people[i].pos; }), 0.4, person + shownIf(function (f) { return f.people[i].seen; }, seen));
  }).join('\n') + '\n'));

  var block = shape(bv.shapes.block);
  out.push(g({ id: 'blocks' }, '\n' + Object.keys(bv.BLOCKS).map(function (k, i) {
    return shownIf(function (f) { return f.blocks[i]; }, block, { transform: 'translate(' + bv.BLOCKS[k].pos.map(n).join(' ') + ')' });
  }).filter(Boolean).join('\n') + '\n'));

  var colors = S0.trucks.map(function (tr) { return bv.truckColor(tr); });
  var maxRoute = Math.max.apply(null, frames.map(function (f) { return Math.max.apply(null, f.trucks.map(function (t) { return t.route ? t.route.length : 0; })); }));
  out.push(g({ id: 'routes', fill: 'none', 'stroke-width': 7, 'stroke-dasharray': '20 16', 'stroke-linejoin': 'round', 'stroke-opacity': 0.85 }, '\n' +
    S0.trucks.map(function (_, i) {
      var last = null;
      var pts = A.points(track(function (f) {
        var r = f.trucks[i].route;
        if (r) { last = []; for (var k = 0; k < maxRoute; k++) { var p = r[Math.min(k, r.length - 1)]; last.push(p[0], p[1]); } }
        return last || new Array(maxRoute * 2).fill(0);
      }, function (f) { return f.trucks[i].route ? f.trucks[i].routeKey : ''; }), 0.4);
      var vis = A.shown(frames.map(function (f) { return { t: f.t, on: !!f.trucks[i].route }; }));
      return '<polyline' + attrs({ points: pts.attr, stroke: colors[i], opacity: vis.attr }) + '>' + vis.anim + pts.anim + '</polyline>';
    }).join('\n') + '\n'));

  out.push(g({ id: 'trucks' }, '\n' + S0.trucks.map(function (_, i) {
    var col = colors[i], scale = { transform: 'scale(' + TK + ')' };
    var trailer = moved('translate', track(function (f) { return f.trucks[i].hitch; }), 0.4,
      moved('rotate', unwrap(track(function (f) { return [f.trucks[i].tt]; })), 0.5, g(scale, shape(function () { bv.shapes.trailer(col); }))));
    var pinky = moved('translate', track(function (f) { return f.trucks[i].pos; }), 0.4,
      moved('rotate', unwrap(track(function (f) { return [f.trucks[i].th]; })), 0.5,
        g(scale, shownIf(function (f) { return f.trucks[i].lidar; }, shape(function () { bv.shapes.lidar(col); })) + shape(function () { bv.shapes.pinky(col); }))));
    return trailer + '\n' + pinky;
  }).join('\n') + '\n'));

  out.push(g({ id: 'cargo' }, '\n' + S0.missions.map(function (m, i) {
    return moved('translate', track(function (f) { return f.cargo[i].pos; }), 0.4,
      moved('rotate', track(function (f) { return [f.cargo[i].rot]; }, function (f) { return f.cargo[i].rot; }), 0.5,
        shape(function () { bv.shapes.cargo(0, 0, m.c); })));
  }).join('\n') + '\n'));

  out.push(g({ id: 'labels' }, '\n' + S0.trucks.map(function (tr, i) {
    var badges = [];
    frames.forEach(function (f) { var b = f.trucks[i].badge; if (b && badges.indexOf(b) < 0) badges.push(b); });
    var name = moved('translate', track(function (f) { return f.trucks[i].name; }), 0.4,
      '<text' + attrs({ 'font-size': 40, 'font-weight': 700, fill: C.panel, 'text-anchor': 'middle', 'dominant-baseline': 'central' }) + '>' + tr.name + '</text>');
    var badge = moved('translate', track(function (f) { return f.trucks[i].badgeAt; }), 0.4,
      badges.map(function (b) { return shownIf(function (f) { return f.trucks[i].badge === b; }, shape(function () { bv.shapes.badge(b); })); }).join(''));
    return name + '\n' + badge;
  }).join('\n') + '\n'));

  var W = bv.ARM_W;
  out.push(g({ id: 'arms' }, '\n' + bv.state().arms.map(function (arm, i) {
    var fore = moved('rotate', unwrap(track(function (f) { return [f.arms[i].a2]; })), 0.5,
      '<line' + attrs({ x2: n(arm.l2), 'stroke-width': n(W * 0.78) }) + '/><circle' + attrs({ r: n(W * 0.36), fill: C.joint, stroke: 'none' }) + '/>');
    var upper = moved('rotate', unwrap(track(function (f) { return [f.arms[i].a1]; })), 0.5,
      '<line' + attrs({ x2: n(arm.l1), 'stroke-width': W }) + '/>' + g({ transform: 'translate(' + n(arm.l1) + ' 0)' }, fore));
    var base = g({ transform: 'translate(' + arm.base.map(n).join(' ') + ')', stroke: C.arm, 'stroke-linecap': 'round' },
      '<rect' + attrs({ x: n(-W * 1.5), y: n(-W * 1.5), width: W * 3, height: W * 3, rx: 8, fill: C.building, 'stroke-width': 6 }) + '/>' +
      upper + '<circle' + attrs({ r: n(W * 0.42), fill: C.joint, stroke: 'none' }) + '/>');
    var grip = moved('translate', track(function (f) { return f.arms[i].tip; }), 0.4,
      '<rect' + attrs({ x: -24, y: -24, width: 48, height: 48, fill: 'none', stroke: C.arm, 'stroke-width': 6 }) + '/>');
    return base + '\n' + grip;
  }).join('\n') + '\n'));

  out.push('</svg>\n');
  io.log('SCENARIO OK: ' + n(dur) + '초, 장면 ' + frames.length + '개');
  return { file: OUT, svg: out.join('\n') };

  function head(title, desc) {
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + bv.W + ' ' + bv.H +
      '" font-family="\'IBM Plex Sans KR\', \'Noto Sans KR\', \'Apple SD Gothic Neo\', \'Malgun Gothic\', sans-serif">\n<title>' + esc(title) + '</title>' +
      (desc ? '\n<desc>' + esc(desc) + '</desc>' : '') + '\n<rect width="' + bv.W + '" height="' + bv.H + '" fill="' + C.board + '"/>';
  }
}

var result = build();
io.write(result.file, result.svg);

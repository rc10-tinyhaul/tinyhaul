// 기지 지도. 배치는 게이트웨이가 준 base.yaml(mm, 원점은 남서쪽 모서리, y 는 북쪽)에서 그린다.
// 그림의 모양과 색은 docs/base-visual.html 과 같다 (그림 단위 = mm × 0.75, y 는 뒤집힌다).
//
// 진짜 값은 트럭의 위치와 경로뿐이다. 트레일러의 꺾임은 트럭이 지나온 길로 셈한 것이고,
// 팔의 움직임과 화물은 상태(팔이 작업 중인지, 임무가 어느 단계인지)에 맞춰 그린 그림이다.
const K = 0.75, ARM_LEN = 95, ARM_W = 17;
const MOVING = ['moving', 'to_load', 'hauling', 'docking', 'to_charge', 'returning'];
const CARRYING = ['hauling', 'docking', 'unloading'];
const FONT = '"Pretendard", "Noto Sans KR", "Noto Sans CJK KR", "Malgun Gothic", system-ui, sans-serif';

export function makeMap(canvas, wrap, base) {
  const ctx = canvas.getContext('2d'), C = {};
  const BH = base.board.height, W = base.board.width * K, H = BH * K;
  const X = x => x * K, Y = y => (BH - y) * K;
  const rect = r => [X(r.x[0]), Y(r.y[1]), (r.x[1] - r.x[0]) * K, (r.y[1] - r.y[0]) * K];
  const mid = r => [X((r.x[0] + r.x[1]) / 2), Y((r.y[0] + r.y[1]) / 2)];
  const HITCH = -base.truck.hitch, AXLE = -base.truck.trailer.axle, BED = -base.truck.bed_centre - HITCH;
  const trailers = (base.control && base.control.trailers) || [];
  const cs = getComputedStyle(document.documentElement);
  ['board', 'asphalt', 'lane', 'tape', 'mark', 'wall', 'building', 'roof', 'accent', 'wait', 'park', 'red', 'blue',
    'truck-a', 'truck-b', 'arm', 'joint', 'ink', 'muted', 'panel'].forEach(k => C[k] = cs.getPropertyValue('--' + k).trim());

  let state = null, poses = {}, scale = 1, last = performance.now();
  const trucks = {};                                         // 이름 -> 그릴 때 쓰는 값 {i, x, y, th, tt, ax, ay}
  const S = base.stations;
  const zones = {load: rect(S.load.zone), charge: rect(S.charge.zone),
    unload: (r => [r[0] + 12, r[1] + 12, r[2] - 24, r[3] - 24])(rect(S.unload.pocket))};
  const zoneMid = {load: mid(S.load.zone), charge: mid(S.charge.zone), unload: mid(S.unload.pocket)};
  const arms = {};
  for (const name of Object.keys(S)) {
    const b = [X(S[name].arm[0]), Y(S[name].arm[1])], z = zoneMid[name];
    const d = Math.hypot(z[0] - b[0], z[1] - b[1]), u = [(z[0] - b[0]) / d, (z[1] - b[1]) / d];
    const rest = [b[0] + u[0] * 30 - u[1] * 50, b[1] + u[1] * 30 + u[0] * 50];
    arms[name] = {base: b, rest, tip: rest.slice(), held: null};
  }

  // ---- 그리기 도우미
  const fs = (world, minPx) => Math.max(world, (minPx || 10.5) / scale);
  function text(str, x, y, o = {}) {
    ctx.font = (o.weight || 500) + ' ' + fs(o.size || 30, o.min) + 'px ' + FONT;
    ctx.fillStyle = o.color || C.ink; ctx.textAlign = o.align || 'left'; ctx.textBaseline = o.base || 'alphabetic';
    ctx.fillText(str, x, y);
  }
  function rr(x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.arcTo(x + w, y, x + w, y + r, r); ctx.lineTo(x + w, y + h - r);
    ctx.arcTo(x + w, y + h, x + w - r, y + h, r); ctx.lineTo(x + r, y + h); ctx.arcTo(x, y + h, x, y + h - r, r); ctx.lineTo(x, y + r);
    ctx.arcTo(x, y, x + r, y, r); ctx.closePath();
  }
  function chevron(x, y, th) {
    ctx.save(); ctx.translate(x, y); ctx.rotate(th); ctx.beginPath(); ctx.moveTo(-16, -22); ctx.lineTo(10, 0); ctx.lineTo(-16, 22);
    ctx.strokeStyle = C.lane; ctx.lineWidth = 9; ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.stroke(); ctx.restore();
  }
  function cargoBox(x, y, item) {
    const z = 34;
    ctx.save(); ctx.translate(x, y);
    ctx.fillStyle = C.wall; ctx.fillRect(-z / 2, -z / 2, z, z);
    ctx.strokeStyle = C.tape; ctx.lineWidth = 3; ctx.strokeRect(-z / 2, -z / 2, z, z);
    if (item === 'hazard') { ctx.rotate(Math.PI / 4); ctx.fillStyle = C.red; ctx.fillRect(-z * 0.24, -z * 0.24, z * 0.48, z * 0.48); }
    if (item === 'cold') { ctx.fillStyle = C.blue; ctx.beginPath(); ctx.arc(0, 0, z * 0.28, 0, 7); ctx.fill(); }
    ctx.restore();
  }
  const truckColor = t => t.i === 0 ? C['truck-a'] : C['truck-b'];
  const info = name => (state && state.trucks[name]) || {};
  const missionOf = name => state && state.missions.find(m => m.id === info(name).mission);

  // ---- 바닥
  function roadsPath() {
    const r = base.roads;
    ctx.beginPath(); ctx.rect(X(r.west.x), Y(r.north.y), X(r.east.x) - X(r.west.x), Y(r.south.y) - Y(r.north.y));
    for (const [name, v] of Object.entries(r)) {             // 바깥 고리 말고 가로지르는 길
      if (['west', 'east', 'south', 'north'].includes(name)) continue;
      if (Array.isArray(v.x)) { ctx.moveTo(X(v.x[0]), Y(v.y)); ctx.lineTo(X(v.x[1]), Y(v.y)); }
      else { ctx.moveTo(X(v.x), Y(v.y[0])); ctx.lineTo(X(v.x), Y(v.y[1])); }
    }
  }
  function drawGround() {
    const r = base.roads, road = base.road_width * K;
    ctx.fillStyle = C.board; ctx.fillRect(0, 0, W, H);
    ctx.lineJoin = 'round'; ctx.lineCap = 'butt'; ctx.setLineDash([]);
    const apron = rect(base.garage.apron), pocket = rect(S.unload.pocket);
    [[C.tape, 20], [C.asphalt, 0]].forEach(([col, g]) => {   // 테두리를 먼저 그리고 그 위에 바닥을 덮는다
      ctx.strokeStyle = col; ctx.fillStyle = col;
      roadsPath(); ctx.lineWidth = road + 2 * g; ctx.stroke();
      ctx.fillRect(apron[0] - g / 2, apron[1] - g / 2, apron[2] + g, apron[3] + g + 20);
      ctx.fillRect(pocket[0] - 20, pocket[1] - g / 2, pocket[2] + 20 + g / 2, pocket[3] + g);
    });
    const xm = f => X(r.west.x + (r.east.x - r.west.x) * f), ym = f => Y(r.south.y + (r.north.y - r.south.y) * f);
    [[xm(0.3), Y(r.north.y), Math.PI], [xm(0.75), Y(r.north.y), Math.PI], [X(r.west.x), ym(0.2), Math.PI / 2],
      [xm(0.25), Y(r.south.y), 0], [xm(0.75), Y(r.south.y), 0], [X(r.east.x), ym(0.55), -Math.PI / 2],
      ...(r.mid ? [[xm(0.45), Y(r.mid.y), 0]] : [])].forEach(a => chevron(a[0], a[1], a[2]));   // 한 방향으로 도는 길
    for (const [k, b] of Object.entries(base.garage.bays)) {
      const q = rect(b);
      ctx.strokeStyle = C.park; ctx.lineWidth = 8; ctx.strokeRect(q[0], q[1], q[2], q[3]);
      text('차고 ' + k.toUpperCase(), q[0] + q[2] - 12, q[1] + q[3] - 10, {size: 22, color: C.mark, weight: 600, align: 'right'});
    }
    ctx.fillStyle = C.wait;                                  // 대기선
    for (const l of base.wait_lines || []) {
      if (Array.isArray(l.y)) ctx.fillRect(X(l.x) - 7, Y(l.y[1]), 14, (l.y[1] - l.y[0]) * K);
      else ctx.fillRect(X(l.x[0]), Y(l.y) - 7, (l.x[1] - l.x[0]) * K, 14);
    }
    ctx.fillStyle = C.mark;                                  // 건널목
    for (const c of base.crosswalks || []) {
      const y0 = Y(r[c.road].y) - road / 2, w = c.width * K;
      for (let zy = y0 + 12; zy < y0 + road - 12; zy += 30) ctx.fillRect(X(c.x) - w / 2, zy, w, 15);
    }
    for (const [name, z] of Object.entries(zones)) {         // 정차 구역: 비면 점선, 트럭이 쓰면 그 트럭의 색
      const s = state && state.stations[name], t = s && s.truck && trucks[s.truck];
      ctx.strokeStyle = !t ? C.accent : info(s.truck).state === 'need_human' ? C.red : truckColor(t);
      ctx.lineWidth = t ? 10 : 8; ctx.setLineDash(t ? [] : [26, 16]);
      ctx.strokeRect(z[0], z[1], z[2], z[3]); ctx.setLineDash([]);
    }
    for (const b of base.buildings || []) {
      const q = rect(b);
      ctx.fillStyle = C.building; ctx.fillRect(q[0], q[1], q[2], q[3]);
      if (q[2] > 40 && q[3] > 40) { ctx.strokeStyle = C.roof; ctx.lineWidth = 6; ctx.strokeRect(q[0] + 10, q[1] + 10, q[2] - 20, q[3] - 20); }
    }
    ctx.strokeStyle = C.wall; ctx.lineWidth = 22; ctx.strokeRect(11, 11, W - 22, H - 22);
  }
  function panel(q, stroke) { ctx.fillStyle = C.panel; ctx.fillRect(q[0], q[1], q[2], q[3]); ctx.strokeStyle = stroke; ctx.lineWidth = 5; ctx.strokeRect(q[0], q[1], q[2], q[3]); }
  const supply = S.load.supply_bin && (b => [X(b.centre[0] - b.size[0] / 2), Y(b.centre[1] + b.size[1] / 2), b.size[0] * K, b.size[1] * K])(S.load.supply_bin);
  function drawStations() {
    if (S.load.inlet_tray) panel(rect(S.load.inlet_tray), C.muted);
    if (supply) panel(supply, C.muted);
    for (const [k, b] of Object.entries(S.unload.bins || {})) {
      const q = rect(b);
      panel(q, C.muted);
      text(k, q[0] + q[2] + 10, q[1] + q[3] / 2, {size: 26, weight: 600, base: 'middle'});
    }
    const top = Math.min(zones.load[1], supply ? supply[1] : H);
    text('적재소', Math.max(30, Math.min(zones.load[0], supply ? supply[0] : W)), top - 26, {size: 32, weight: 700});
    const bins = Object.values(S.unload.bins || {}).map(rect);
    text('하역장', Math.max(...bins.map(q => q[0] + q[2]), zones.unload[0] + zones.unload[2]), Math.min(...bins.map(q => q[1]), zones.unload[1]) - 18, {size: 32, weight: 700, align: 'right'});
    text('충전소', arms.charge.base[0] + 70, arms.charge.base[1] - 20, {size: 32, weight: 700});
  }

  // ---- 트럭
  const hitchOf = t => [t.x - HITCH * K * Math.cos(t.th), t.y - HITCH * K * Math.sin(t.th)];
  function setTrailer(t, tt) { const h = hitchOf(t); t.tt = tt; t.ax = h[0] - AXLE * K * Math.cos(tt); t.ay = h[1] - AXLE * K * Math.sin(tt); }
  function trayPos(t) {                                      // 화물을 싣는 자리: 트레일러 위, 트레일러가 없으면 트럭 위
    if (!t.trailer) return [t.x - 18 * K * Math.cos(t.th), t.y - 18 * K * Math.sin(t.th)];
    const h = hitchOf(t); return [h[0] - BED * K * Math.cos(t.tt), h[1] - BED * K * Math.sin(t.tt)];
  }
  function place(name, i) {                                  // 트럭을 둘 자리: 받은 위치, 없으면 상태에 적힌 자리(가짜 트럭)
    const t = trucks[name] || (trucks[name] = {i, trailer: trailers.includes(name)});
    const p = poses[name], at = base.places[info(name).place] || base.places[Object.keys(base.garage.bays)[i] ? 'garage_' + Object.keys(base.garage.bays)[i] : ''];
    const to = p ? [X(p.x * 1000), Y(p.y * 1000), -p.yaw] : at ? [X(at[0]), Y(at[1]), -at[2] * Math.PI / 180] : null;
    if (!to) return null;
    const jump = t.x === undefined || Math.hypot(to[0] - t.x, to[1] - t.y) > 60;
    [t.x, t.y, t.th] = to; t.i = i; t.real = !!p;
    if (p && p.trailer !== undefined) setTrailer(t, -p.trailer);   // 연결부 각도를 읽은 값. 없을 때만 아래처럼 어림한다(뒤로 갈 때는 어림이 틀린다)
    else if (jump) setTrailer(t, t.th);                           // 처음이거나 자리가 건너뛰면 곧게 편다
    else { const h = hitchOf(t); setTrailer(t, Math.atan2(h[1] - t.ay, h[0] - t.ax)); }   // 바퀴 축이 연결 고리를 따라온다
    return t;
  }
  function drawRoute(name, t) {
    const plan = poses[name] && poses[name].plan;
    if (!plan || plan.length < 2 || !MOVING.includes(info(name).state)) return;
    ctx.beginPath(); ctx.moveTo(t.x, t.y);
    let near = 0, best = Infinity;                           // 이미 지나온 부분은 그리지 않는다
    plan.forEach((q, k) => { const d = Math.hypot(X(q[0] * 1000) - t.x, Y(q[1] * 1000) - t.y); if (d < best) { best = d; near = k; } });
    plan.slice(near + 1).forEach(q => ctx.lineTo(X(q[0] * 1000), Y(q[1] * 1000)));
    ctx.strokeStyle = truckColor(t); ctx.lineWidth = 7; ctx.setLineDash([20, 16]); ctx.globalAlpha = 0.85; ctx.lineJoin = 'round'; ctx.stroke();
    ctx.setLineDash([]); ctx.globalAlpha = 1;
  }
  function drawTruck(name, t) {
    const col = truckColor(t), h = hitchOf(t), st = info(name).state;
    if (t.trailer) {                                         // 연결 고리가 원점 (mm)
      ctx.save(); ctx.translate(h[0], h[1]); ctx.rotate(t.tt); ctx.scale(K, K);
      ctx.strokeStyle = C.tape; ctx.lineWidth = 8; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(-44, 0); ctx.stroke();
      ctx.fillStyle = C.tape; ctx.fillRect(-AXLE - 22, -45, 44, 12); ctx.fillRect(-AXLE - 22, 33, 44, 12);
      ctx.fillStyle = C.panel; rr(-210, -35, 170, 70, 8); ctx.fill(); ctx.strokeStyle = col; ctx.lineWidth = 7; ctx.stroke();
      ctx.fillStyle = C.tape; ctx.beginPath(); ctx.arc(0, 0, 9, 0, 7); ctx.fill();
      ctx.restore();
    }
    ctx.save(); ctx.translate(t.x, t.y); ctx.rotate(t.th); ctx.scale(K, K);   // 바퀴 축이 원점, 앞이 +x
    if (MOVING.includes(st)) { ctx.beginPath(); ctx.moveTo(0, 0); ctx.arc(0, 0, 250, -1.0, 1.0); ctx.closePath(); ctx.fillStyle = col; ctx.globalAlpha = 0.1; ctx.fill(); ctx.globalAlpha = 1; }
    ctx.strokeStyle = C.tape; ctx.lineWidth = 8; ctx.beginPath(); ctx.moveTo(-70, 0); ctx.lineTo(-HITCH, 0); ctx.stroke();
    ctx.fillStyle = C.tape; ctx.fillRect(-34, -74, 68, 14); ctx.fillRect(-34, 60, 68, 14);
    ctx.fillStyle = col; rr(-75, -65, 114, 130, 16); ctx.fill();
    ctx.fillStyle = C.panel; ctx.globalAlpha = 0.85; rr(11, -44, 20, 88, 6); ctx.fill(); ctx.globalAlpha = 1;
    ctx.restore();
    text(String.fromCharCode(65 + t.i), t.x - Math.cos(t.th) * 13, t.y - Math.sin(t.th) * 13, {size: 40, weight: 700, color: C.panel, align: 'center', base: 'middle', min: 12});
    const m = missionOf(name);
    if (m && CARRYING.includes(m.state === 'need_human' ? m.stage : m.state)) { const p = trayPos(t); cargoBox(p[0], p[1], m.item); }
  }
  function drawBadge(name, t) {
    const i = info(name), holding = state.stations.charge && state.stations.charge.truck === name && (state.stations.charge.arm || {}).phase === 'holding';
    const badge = i.state === 'need_human' ? (i.why === 'stop' ? '정지' : '사람 확인') : holding ? '충전 중' : /기다립니다/.test(i.note || '') ? '대기' : '';
    if (!badge) return;
    ctx.save(); ctx.translate(t.x, t.y + (t.y < 140 ? 100 : -100));
    ctx.font = '600 ' + fs(26) + 'px ' + FONT;
    const tw = ctx.measureText(badge).width + 24, bh = fs(26) * 1.5;
    ctx.fillStyle = i.state === 'need_human' ? C.red : C.ink; rr(-tw / 2, -bh / 2, tw, bh, 6); ctx.fill();
    text(badge, 0, 0, {size: 26, weight: 600, color: '#fff', align: 'center', base: 'middle'});
    ctx.restore();
  }

  // ---- 팔: 제어기가 작업 중이라고 알리는 동안 정해진 동작을 되풀이해 보인다 (관절 값은 받지 않는다)
  function armTarget(name, now) {
    const s = state && state.stations[name], a = arms[name];
    a.held = null;
    if (!s || !s.arm || s.arm.state !== 'busy') return a.rest;
    const t = s.truck && trucks[s.truck], work = t ? trayPos(t) : zoneMid[name];
    if (name === 'charge') return s.arm.phase === 'removing' ? a.rest : work;
    const m = s.truck && missionOf(s.truck), bins = S.unload.bins || {};
    const store = name === 'load' ? (supply ? [supply[0] + supply[2] / 2, supply[1] + supply[3] / 2] : a.rest)
      : mid(bins[m && m.to] || Object.values(bins)[0]);
    const u = (now / 3000) % 1, from = name === 'load' ? store : work, to = name === 'load' ? work : store;   // 3초에 한 번: 집어서 옮기고 돌아온다
    if (u > 0.1 && u < 0.6) a.held = (m && m.item) || 'general';
    return u < 0.2 || u > 0.8 ? from : to;
  }
  function drawArm(a) {
    const b = a.base, dx = a.tip[0] - b[0], dy = a.tip[1] - b[1], L = ARM_LEN;
    const d = Math.max(2, Math.min(2 * L - 2, Math.hypot(dx, dy))), ang = Math.atan2(dy, dx), bend = Math.acos(Math.max(-1, Math.min(1, d / (2 * L))));
    const ex = b[0] + L * Math.cos(ang - bend), ey = b[1] + L * Math.sin(ang - bend), tx = b[0] + d * Math.cos(ang), ty = b[1] + d * Math.sin(ang), wd = ARM_W;
    ctx.fillStyle = C.building; ctx.strokeStyle = C.arm; ctx.lineWidth = 6;
    rr(b[0] - wd * 1.5, b[1] - wd * 1.5, wd * 3, wd * 3, 8); ctx.fill(); ctx.stroke();
    ctx.lineCap = 'round'; ctx.lineWidth = wd; ctx.beginPath(); ctx.moveTo(b[0], b[1]); ctx.lineTo(ex, ey); ctx.stroke();
    ctx.lineWidth = wd * 0.78; ctx.beginPath(); ctx.moveTo(ex, ey); ctx.lineTo(tx, ty); ctx.stroke(); ctx.lineCap = 'butt';
    ctx.fillStyle = C.joint; [[b[0], b[1], wd * 0.42], [ex, ey, wd * 0.36]].forEach(j => { ctx.beginPath(); ctx.arc(j[0], j[1], j[2], 0, 7); ctx.fill(); });
    if (a.held) cargoBox(tx, ty, a.held);
    ctx.strokeStyle = C.arm; ctx.lineWidth = 6; ctx.strokeRect(tx - 24, ty - 24, 48, 48);
  }
  function drawBins() {                                      // 끝난 임무의 화물을 창고 칸에 (칸마다 최근 4개)
    if (!state) return;
    for (const [k, b] of Object.entries(S.unload.bins || {})) {
      const q = rect(b);
      state.missions.filter(m => m.state === 'done' && m.to === k).slice(-4)
        .forEach((m, n) => cargoBox(q[0] + q[2] / 2 - 22 + (n % 2) * 44, q[1] + q[3] / 2 - 20 + Math.floor(n / 2) * 40, m.item));
    }
  }

  function draw(now) {
    const dt = Math.min(0.1, (now - last) / 1000); last = now;
    scale = canvas.width / W;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    const shown = state ? Object.keys(state.trucks).map((name, i) => [name, place(name, i)]).filter(e => e[1]) : [];
    drawGround(); drawStations();
    shown.forEach(e => drawRoute(...e)); shown.forEach(e => drawTruck(...e));
    drawBins();
    for (const [name, a] of Object.entries(arms)) {
      const to = armTarget(name, now), k = Math.min(1, dt * 5);
      a.tip = [a.tip[0] + (to[0] - a.tip[0]) * k, a.tip[1] + (to[1] - a.tip[1]) * k];
      if (!state || (state.stations[name] && state.stations[name].enabled !== false)) drawArm(a);
    }
    if (state) shown.forEach(e => drawBadge(...e));
    requestAnimationFrame(draw);
  }
  function resize() {
    const w = wrap.clientWidth, dpr = Math.min(2, window.devicePixelRatio || 1);
    if (w) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(w * dpr * H / W); }
  }
  canvas.style.aspectRatio = `${W} / ${H}`;
  resize();
  if (window.ResizeObserver) new ResizeObserver(resize).observe(wrap); else window.addEventListener('resize', resize);
  requestAnimationFrame(draw);
  return {setState(s) { state = s; }, setPoses(p) { poses = p; }};
}

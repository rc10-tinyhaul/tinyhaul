// 관제 화면: 게이트웨이(/api/events)에서 받은 값만 보고 그리고, 입력은 모두 send(명령) 하나로 나간다.
// 받는 값과 명령의 꼴은 /mission/state, /mission/command 와 같다 (기술 요구사항 3.4절).
import { makeMap } from './map.js';

const ITEMS = {hazard: '위험물', cold: '냉장', general: '일반'};
const STATIONS = {load: '적재소', unload: '하역장', charge: '충전소'};
const STAGES = [['to_load', '적재소로'], ['loading', '싣는 중'], ['hauling', '운반'], ['docking', '도크 접안'], ['unloading', '내리는 중'], ['done', '완료']];
const TRUCK_STATE = {idle: '대기', parked: '차고', moving: '이동 중', to_load: '적재소로', loading: '싣는 중', hauling: '운반 중', docking: '도크 접안',
  unloading: '내리는 중', to_charge: '충전소로', at_charge: '충전 자리 도착', charging: '충전 중', released: '충전 끝', returning: '차고로', need_human: '사람 확인 필요'};
const ARM_PHASE = {inserting: '꽂는 중', confirming: '체결 확인', holding: '충전 중', removing: '뽑는 중'};
const PLACE = {load: '적재소', dock: '도크', dock_pass: '도크 앞', charge: '충전 자리', garage_a: '차고 A', garage_b: '차고 B', wait_load: '대기선',
  wait_dock_mid: '대기선', wait_dock_south: '대기선'};

const $ = id => document.getElementById(id);
const html = (id, text) => { const e = $(id); if (e._html !== text) { e._html = text; e.innerHTML = text; } };   // 바뀐 때만 다시 그린다 (누르는 중인 버튼이 사라지지 않게)
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

// 트럭의 화면 이름: 상태에 나오는 순서대로 A, B, ...
const label = (state, name) => '트럭 ' + String.fromCharCode(65 + Object.keys(state.trucks).indexOf(name));
const stageName = k => (STAGES.find(s => s[0] === k) || [0, k])[1];

let state = null;                   // 마지막으로 받은 /mission/state
const link = {gateway: false, mission: false};
const online = () => link.gateway && link.mission;

function render() {
  const on = online();
  $('link').classList.toggle('lost', !on);
  $('link').lastElementChild.textContent = on ? '임무 관리자 연결됨' : !link.gateway ? '화면 서버와 끊김' : '임무 관리자와 끊김';
  $('order').disabled = !on;       // 정지 중에도 주문은 받는다 (배차만 미룬다)
  $('stop').disabled = !on;
  if (!state) { $('note').textContent = on ? '' : '상태를 기다리는 중'; return; }
  document.body.classList.toggle('stopped', !!state.stopped);
  $('stop').textContent = state.stopped ? '정지 풀기' : '전체 정지';
  $('hint').textContent = state.stopped ? '정지 중 · 주문은 받아 두고 정지를 풀면 배차합니다' : '화물 종류와 창고 칸은 주문할 때 고르지 않습니다';

  const trucks = Object.entries(state.trucks);
  const moving = trucks.filter(([, t]) => t.why === 'stop').map(([n]) => label(state, n));
  const queued = state.missions.filter(m => m.state === 'queued').length;   // 풀면 무엇이 움직이는지 미리 알린다
  $('note').textContent = !on ? '연결 끊김 · 현장에서 직접 멈추세요' : !state.stopped ? state.note
    : '전체 정지 · 풀면 ' + ([moving.length ? moving.join(', ') + ' 출발' : '', queued ? `기다리는 임무 ${queued}건 배차` : ''].filter(Boolean).join(', ') || '움직일 트럭 없음');

  const cards = [];
  for (const [name, s] of Object.entries(state.stations)) {
    const busy = s.arm && s.arm.state === 'busy';
    const arm = !s.enabled ? '팔 쓰지 않음' : !s.arm ? '제어기 응답 없음' : busy ? '작업 중' + (ARM_PHASE[s.arm.phase] ? ' · ' + ARM_PHASE[s.arm.phase] : '')
      : s.arm.state === 'idle' ? '쉬는 중' : esc(s.arm.state);
    const t = s.truck && state.trucks[s.truck];
    cards.push(`<div class="card ${!s.enabled ? 'off' : busy ? 'busy' : ''}"><b>${STATIONS[name] || esc(name)}</b>
      <small>팔: ${arm}</small><div class="now">${t ? label(state, s.truck) : '비어 있음'}</div></div>`);
  }
  trucks.forEach(([name, t], i) => {
    cards.push(`<div class="card ${i === 0 ? 'truck-a' : 'truck-b'} ${t.state === 'need_human' ? 'human' : ''}"><b>${label(state, name)}</b>
      <small>${t.ready === false ? '주행 준비 중' : PLACE[t.place] || esc(t.place) || '기지 안'}${t.mission ? ' · <span class="id">' + esc(t.mission) + '</span>' : ''}</small>
      <div class="now">${t.state === 'released' && t.result && t.result !== 'ok' ? '충전 없이 출발' : TRUCK_STATE[t.state] || esc(t.state)}</div></div>`);
  });
  html('cards', cards.join(''));

  // 사람 호출: 되지 않아 멈춘 트럭만. 전체 정지로 멈춘 트럭은 위 띠가 알린다
  const off = state.stopped || !on ? ' disabled' : '';
  const calls = trucks.filter(([, t]) => t.state === 'need_human' && t.why !== 'stop').map(([name, t]) => {
    const m = state.missions.find(m => m.truck === name && m.state === 'need_human');
    const charge = !m && state.stations.charge && state.stations.charge.enabled && t.place === state.stations.charge.place;
    const unload = m && m.stage === 'unloading';
    return `<div class="call"><strong>${label(state, name)} · 사람 확인 필요</strong>
      <p>${esc(t.note) || '이유가 전해지지 않았습니다'}${m ? ` <span class="id">(${esc(m.id)}, ${stageName(m.stage)})</span>` : ''}${charge ? ' 누르기 전에 충전기를 거치대에 돌려놓고 팔이 트럭에서 떨어져 있는지 봅니다.' : ''}${unload ? ' 다시 하기 전에 팔이 쥔 화물을 적재함에 돌려놓고 팔이 트럭에서 떨어져 있는지 봅니다.' : ''}</p>
      <div class="acts"><button class="main" data-cmd="ack" data-truck="${esc(name)}"${off}>${m ? '이 단계부터 다시' : charge ? '충전 다시' : '확인'}</button>
      ${m ? `<button data-cmd="ack" data-skip="1" data-truck="${esc(name)}"${off}>손으로 마쳤음, 다음 단계로</button>
      <button data-cmd="cancel" data-mission="${esc(m.id)}"${off}>임무 취소</button>`
      : charge ? `<button data-cmd="ack" data-skip="1" data-truck="${esc(name)}"${off}>충전 건너뛰고 차고로</button>` : ''}</div></div>`;
  });
  html('calls', calls.join(''));

  const stages = state.stations.unload && state.stations.unload.enabled ? STAGES : STAGES.filter(s => s[0] !== 'unloading');   // 하차를 쓰지 않는 구성이면 단계가 하나 적다
  const rank = m => ({need_human: 0, queued: 2, done: 3, failed: 4}[m.state] ?? 1);
  const list = [...state.missions].sort((a, b) => rank(a) - rank(b) || (rank(a) >= 3 ? b.id.localeCompare(a.id) : a.id.localeCompare(b.id)));
  html('missions', list.length ? list.map(m => {
    const at = stages.findIndex(s => s[0] === (m.state === 'need_human' ? m.stage : m.state));
    const strip = stages.map(([, text], i) => `<div class="stop-pt ${m.state === 'done' || i < at ? 'past' : i === at ? 'at' : ''}">${text}</div>`).join('');
    const who = m.state === 'queued' ? '트럭을 기다림' : m.state === 'failed' ? '취소됨' : state.trucks[m.truck] ? label(state, m.truck) : '';
    const order = parseInt(String(m.order).replace(/\D/g, ''), 10) || esc(m.order);
    return `<article class="mission ${m.state === 'need_human' ? 'human' : m.state}"><header><span class="id">${esc(m.id)}</span>
      <span class="what">주문 ${order} · 화물 ${m.seq}/${m.count}</span>${m.item || m.to ? `<span class="cargo">${m.item ? ITEMS[m.item] || esc(m.item) : ''}${m.to ? ' → 창고 ' + esc(m.to) : ''}</span>` : ''}<span class="who">${who}</span>
      ${m.state === 'queued' && on ? `<button data-cmd="cancel" data-mission="${esc(m.id)}">취소</button>` : ''}</header>
      <div class="strip" style="grid-template-columns: repeat(${stages.length}, 1fr)">${strip}</div></article>`;
  }).join('') : '<p class="empty">임무가 없습니다. 위의 주문 넣기를 누르면 여기에 나타납니다.</p>');
}

// ---- 입력
async function send(command) {
  try {
    const r = await fetch('/api/command', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(command)});
    if (!r.ok) $('note').textContent = '명령을 보내지 못했습니다: ' + ((await r.json()).error || r.status);
  } catch (e) {
    link.gateway = false; render();
  }
}
$('order').onclick = () => send({cmd: 'order'});
$('stop').onclick = () => send({cmd: state && state.stopped ? 'resume' : 'stop'});   // 정지는 묻지 않고 바로 보낸다
document.body.addEventListener('click', e => {
  const d = e.target.dataset;
  if (e.target.disabled) return;
  if (d.cmd === 'ack') send({cmd: 'ack', truck: d.truck, skip: !!d.skip});
  if (d.cmd === 'cancel') send({cmd: 'cancel', mission: d.mission});
});

// ---- 연결
const base = await (await fetch('/api/base')).json();
const map = makeMap($('yard'), $('wrap'), base);
const events = new EventSource('/api/events');      // 끊기면 브라우저가 스스로 다시 붙는다
events.onopen = () => { link.gateway = true; render(); };
events.onerror = () => { link.gateway = false; link.mission = false; render(); };
events.addEventListener('link', e => { link.mission = JSON.parse(e.data).mission; render(); });
events.addEventListener('state', e => { state = JSON.parse(e.data); map.setState(state); render(); });
events.addEventListener('poses', e => map.setPoses(JSON.parse(e.data)));
render();

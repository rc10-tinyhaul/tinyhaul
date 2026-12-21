"""충전 (기능명세 3.9절 CHG). 임무 관리자 본체에 들어 있는 유일한 일이다.

트럭의 충전 상태:

    idle -> to_charge -> at_charge -> charging -> released
                                          \\-> need_human

    to_charge   충전 자리로 가는 중 (go=False 로 부르면 건너뜀)
    at_charge   도착. 정차 구역 안에 멈췄는지 확인하는 중
    charging    충전소 팔이 일하는 중. 팔의 단계가 holding(충전)이면 트럭에 충전 중, 그 뒤 removing(뽑기)이면
                충전 완료를 표시한다. 체결에 실패해 holding 없이 removing 으로 가면 표시하지 않는다
    released    출발 허용. 충전에 실패했어도(failed) 충전 없이 출발을 허용한다 (CHG-4).
                트럭은 다음 이동 명령을 받을 때까지 자리에 그대로 있으므로 자리를 계속 차지한다
    need_human  사람이 봐야 함. 트럭을 출발시키지 않는다. 사람이 확인하면(ack) idle 로 돌아간다

충전하러 갈지 정하는 일과 출발 뒤 차고로 가는 일은 여기에 없다(충전 태스크의 범위 밖).
"""

import threading
import time

from .station_step import FAILED, NEED_HUMAN, OK, Outcome, StationStep

STATES = ('idle', 'to_charge', 'at_charge', 'charging', 'released', 'need_human')
HOLD_PHASE = 'holding'          # 로봇팔 제어기의 /state phase 중 충전 중을 표시하는 단계
DONE_PHASE = 'removing'         # 충전한 뒤(holding 을 지난 뒤) 이 단계면 충전 완료를 표시한다
# 충전 자리를 차지한 것으로 보는 상태. need_human 과 released 인 트럭도 자리에 서 있다.
# 다른 곳으로 이동을 시작하면(상태의 place 가 바뀜) 자리가 풀린다
OCCUPYING = ('to_charge', 'at_charge', 'charging', 'need_human', 'released')


def occupant(trucks, place, name):
    """name 이 아닌 트럭 중 place 를 쓰고 있는 트럭의 이름. 없으면 None.

    trucks 는 트럭 이름 -> 상태(info, ChargeTask 의 on_change 로 받은 값).
    충전 자리에는 한 번에 한 대만 보낸다(기능명세 DSP-3).
    """
    for other, info in trucks.items():
        if other != name and info.get('place') == place and info.get('state') in OCCUPYING:
            return other
    return None


class ChargeTask:
    """station: stations.yaml 의 charge 항목 (kind, place, timeout, stop_wait).

    on_change(truck, info) 는 상태가 바뀔 때마다 불린다. info 는 node.py 가 /mission/state 에 싣는 값이다.
    """

    def __init__(self, truck, arm, record, station, on_change=None, poll=0.5,
                 clock=time.monotonic, sleep=time.sleep):
        self.truck, self.arm, self.record = truck, arm, record
        self.station = station
        self.on_change = on_change or (lambda name, info: None)
        self.poll, self.clock, self.sleep = poll, clock, sleep

    def run(self, name, go=True, cancel=None):
        cancel = cancel or threading.Event()
        place = self.station['place']
        info = {'state': 'idle', 'place': place, 'step': None, 'phase': None, 'job': None,
                'result': None, 'note': ''}
        shown = {'display': 'off', 'held': False}

        def change(**values):
            info.update(values)
            self.on_change(name, dict(info))

        def show(display):
            if shown['display'] != display:
                shown['display'] = display
                self.truck.show(name, display)

        # 충전 자리로
        if go:
            change(state='to_charge')
            started, t0 = time.time(), self.clock()
            ok, note = self.truck.go(name, place, cancel)
            result = OK if ok else (NEED_HUMAN if cancel.is_set() else FAILED)
            self._record(name, 'go', result, started, t0, note=note)
            if not ok:
                return self._finish(name, Outcome(result, 'go', note or '충전 자리에 가지 못했습니다'),
                                    change, show)

        # 자리 작업 순서 (섰는지 → 팔에 요청 → 기다림 → 물러났는지)
        def on_step(step):
            change(step=step, state='at_charge' if step == 'stopped' else 'charging')

        def on_arm(state):
            if state.get('phase') != info['phase'] or state.get('job') != info['job']:
                change(phase=state.get('phase'), job=state.get('job'))
            phase = state.get('phase')
            if phase == HOLD_PHASE:
                shown['held'] = True
                show('charging')
            elif phase == DONE_PHASE and shown['held']:
                show('charged')
            else:
                show('off')

        step = StationStep(place, self.station['kind'], self.arm, self.truck, self.record,
                           timeout=float(self.station['timeout']),
                           stop_wait=float(self.station['stop_wait']), poll=self.poll,
                           on_step=on_step, on_arm=on_arm, clock=self.clock, sleep=self.sleep)
        started, t0 = time.time(), self.clock()
        outcome = step.run(name, {'truck': name}, cancel)
        self._record(name, 'charge', outcome.result, started, t0, outcome.job, outcome.note)
        return self._finish(name, outcome, change, show)

    def _finish(self, name, outcome, change, show):
        if outcome.result == NEED_HUMAN:
            show('need_human')
            change(state='need_human', result=outcome.result, note=outcome.note, phase=None,
                   job=outcome.job)
            return outcome
        show('off')
        self.truck.release(name)                 # ok 이거나, 실패했지만 팔은 물러났다
        note = outcome.note if outcome.result == OK else f'충전 없이 출발: {outcome.note}'
        change(state='released', result=outcome.result, note=note, phase=None, job=outcome.job)
        return outcome

    def _record(self, name, step, result, started, t0, job=None, note=''):
        if self.record is not None:
            self.record.step(truck=name, place=self.station['place'], step=step, result=result,
                             started=started, seconds=self.clock() - t0, job=job, note=note)

"""임무 하나를 트럭 한 대로 진행한다 (기능명세 3.10절 INT-1, UNL-5). ROS 를 쓰지 않는다.

    to_load     적재소가 빌 때까지 기다렸다 적재소로 간다
    loading     자리 작업 순서(StationStep)로 /load. 팔이 물러나면 출발을 허용한다.
                제어기가 /state 에 실은 화물의 item, to 를 알려 주면 임무에 채운다
    hauling     도크가 빌 때까지 기다렸다 도크 앞(stations.yaml 의 route)으로 간다
    docking     도크에 붙인다 (Truck.dock)
    unloading   자리 작업 순서로 /unload. 하차를 쓰지 않으면(unload.enabled: false) 건너뛴다
    done

어느 단계든 되지 않으면 임무를 need_human 으로 두고 트럭을 그 자리에 세운다(INT-5). 다시 시도는
스스로 하지 않는다. 사람이 확인하면(ack) 임무 목록이 멈춘 단계로 되돌리고, 배차가 run() 을 다시
불러 그 단계부터 이어서 한다.

run() 은 끝날 때까지 돌아오지 않으므로 따로 스레드에서 부른다.
"""

import threading
import time

from .mission import STAGES
from .station_step import NEED_HUMAN, OK, Outcome, StationStep


class HaulTask:
    """truck     truck.Truck
    arms      자리 이름 -> arm_client.ArmClient. 쓰지 않는 자리는 없어도 된다
    record    record.Record
    stations  stations.yaml 의 내용 (load, unload)
    board     mission.Board
    change    change(트럭, info): 트럭 상태가 바뀔 때마다 부름. info 는 /mission/state 에 싣는 값
    claim     claim(트럭, 자리): 자리를 잡는다. 다른 트럭이 쓰고 있으면 잡지 않고 그 이름을 돌려준다
    """

    def __init__(self, truck, arms, record, stations, board, change=None, claim=None, poll=0.5,
                 clock=time.monotonic, sleep=time.sleep):
        self.truck, self.arms, self.record = truck, arms, record
        self.stations, self.board = stations, board
        self.change = change or (lambda name, info: None)
        self.claim = claim or (lambda name, place: None)
        self.poll, self.clock, self.sleep = poll, clock, sleep

    @property
    def unloads(self):
        """하차를 쓰는 구성인가 (UNL-5)."""
        return bool(self.stations['unload'].get('enabled', True))

    def end_place(self):
        """임무를 마친 트럭이 서 있는 자리."""
        return self.stations['unload']['place']

    def run(self, mission, name, cancel=None, place=None):
        """place 는 트럭이 지금 차지한 자리다. 이어서 할 때 그 자리를 놓지 않게 넘긴다."""
        cancel = cancel or threading.Event()
        info = {'state': mission.state, 'place': place, 'step': None, 'phase': None, 'job': None,
                'mission': mission.id, 'result': None, 'note': ''}

        def change(**values):
            info.update(values)
            self.change(name, dict(info))

        self.truck.show(name, 'off')
        while True:
            stage = mission.state
            if stage == 'unloading' and not self.unloads:
                self.board.update(mission, state='done')
                continue
            if stage not in STAGES:
                break
            change(state=stage, step=None, phase=None, job=None, note='')
            started, t0 = time.time(), self.clock()
            outcome, place = getattr(self, '_' + stage)(mission, name, cancel, change)
            self._record(mission, name, place, stage, outcome.result, started, t0, outcome)
            if outcome.result != OK:
                return self._call_human(mission, name, stage, outcome, change)
            index = STAGES.index(stage) + 1
            following = STAGES[index] if index < len(STAGES) else 'done'
            if following == 'unloading' and not self.unloads:
                following = 'done'
            self.board.update(mission, state=following, attempts=0, note='')
        return self._done(mission, name, change)

    # ---- 단계. (Outcome, 자리) 를 돌려준다
    def _to_load(self, mission, name, cancel, change):
        return self._drive(name, self.stations['load'], cancel, change, self.truck.go)

    def _loading(self, mission, name, cancel, change):
        body = {'mission': mission.id, 'item': mission.item, 'slot': mission.slot}
        last = {}
        outcome, place = self._station('load', mission, name, body, cancel, change, last)
        if outcome.result == OK:                    # 무엇을 실었는지는 적재소가 안다 (주문에 없었으면 여기서 정해진다)
            note = self.board.fill(mission, last.get('item'), last.get('to'))
            if note:
                change(note=note)
            if self.unloads:                        # 적재소가 칸을 알려 주지 않았으면 기본 칸 (dispatch.yaml 의 default_bins)
                self.board.settle(mission)
        return outcome, place

    def _hauling(self, mission, name, cancel, change):
        station = self.stations['unload']
        return self._drive(name, station, cancel, change, self.truck.go, stops=station.get('route') or [])

    def _docking(self, mission, name, cancel, change):
        return self._drive(name, self.stations['unload'], cancel, change, self.truck.dock)

    def _unloading(self, mission, name, cancel, change):
        self.board.settle(mission)                  # 싣기를 사람이 넘긴 임무는 여기까지 칸이 비어 있다
        body = {'mission': mission.id, 'to': mission.to}
        return self._station('unload', mission, name, body, cancel, change)

    # ---- 도우미
    def _drive(self, name, station, cancel, change, move, stops=None):
        """자리가 빌 때까지 기다렸다 간다. stops 가 있으면 그 자리들까지만 차례로 간다."""
        place = station['place']
        waited = False
        while True:
            other = self.claim(name, place)
            if other is None:
                break
            if cancel.is_set():
                return Outcome(NEED_HUMAN, 'wait', '전체 정지'), place
            if not waited:
                waited = True
                change(note=f'{place} 자리를 {other} 이 쓰고 있어 기다립니다')
            self.sleep(self.poll)
        change(place=place, note='')
        for stop in ([place] if stops is None else stops):
            ok, note = move(name, stop, cancel)
            if not ok:
                return Outcome(NEED_HUMAN, 'go', note or f'{stop} 에 가지 못했습니다'), place
        return Outcome(OK, 'go'), place

    def _station(self, station_name, mission, name, body, cancel, change, last=None):
        """last(dict)를 주면 제어기에서 마지막으로 읽은 /state 를 거기에 담는다."""
        station = self.stations[station_name]
        place = station['place']
        arm = self.arms.get(station_name)
        if arm is None:
            return Outcome(NEED_HUMAN, 'request', f'{station_name} 제어기가 설정되어 있지 않습니다'), place

        seen = {}

        def on_arm(state):                         # 읽을 때마다 불린다. 바뀐 때만 알린다
            if last is not None:
                last.clear()
                last.update(state)
            now = {'phase': state.get('phase'), 'job': state.get('job')}
            if now != seen:
                seen.update(now)
                change(**now)

        step = StationStep(place, station['kind'], arm, self.truck, self.record.tagged(mission.id),
                           timeout=float(station['timeout']), stop_wait=float(station['stop_wait']),
                           poll=self.poll, on_step=lambda s: change(step=s), on_arm=on_arm,
                           clock=self.clock, sleep=self.sleep)
        outcome = step.run(name, body, cancel)
        if outcome.result == OK:
            self.truck.release(name)               # 팔이 물러났다고 확인된 뒤에만 (기술 요구사항 3.3절)
        return outcome, place

    def _call_human(self, mission, name, stage, outcome, change):
        note = outcome.note or f'{stage} 단계가 되지 않았습니다'
        self.board.update(mission, state='need_human', stage=stage, note=note)
        self.truck.show(name, 'need_human')
        change(state='need_human', result=NEED_HUMAN, note=note, phase=None, job=outcome.job)
        self._summary(mission, name, NEED_HUMAN, note)
        return Outcome(NEED_HUMAN, outcome.step, note, outcome.job)

    def _done(self, mission, name, change):
        self._summary(mission, name, OK)
        change(state='idle', place=self.end_place(), step=None, phase=None, job=None, mission=None,
               result=OK, note=f'{mission.id} 끝')
        return Outcome(OK, 'done')

    def _record(self, mission, name, place, stage, result, started, t0, outcome):
        self.record.step(truck=name, place=place, step=stage, result=result, started=started,
                         seconds=self.clock() - t0, job=outcome.job, note=outcome.note,
                         mission=mission.id)

    def _summary(self, mission, name, result, note=''):
        """임무 단위 줄. seconds 는 트럭에 배정된 뒤로 걸린 시간."""
        started = mission.started or time.time()
        self.record.step(truck=name, place=None, step='mission', result=result, started=started,
                         seconds=max(self.board.now() - started, 0.0), note=note, mission=mission.id)

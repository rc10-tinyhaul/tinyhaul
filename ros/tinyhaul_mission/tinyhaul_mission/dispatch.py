"""배차: 비어 있는 트럭이 다음에 할 일을 정한다 (기능명세 3.2절 DSP-1, 3.10절). ROS 를 쓰지 않는다.

트럭 한 대가 다음에 할 일을 이 순서로 고른다.

    1. 맡은 임무가 있으면 이어서 한다 (사람이 확인한 뒤 멈춘 단계부터)
    2. 기다리는 임무가 있고 적재소가 비었으면 그 임무를 맡는다
       적재소를 다른 트럭이 쓰고 있으면, 밖에 나와 있는 트럭은 대기 자리로 비켜서 기다린다
       (차고에 있는 트럭은 차고에서 기다린다)
    3. 기다리는 임무가 없고 임무를 하고 나온 트럭이면 충전하고(설정으로 끌 수 있다) 차고로 돌아간다

충전은 기다리는 임무가 없을 때만 한다. 충전과 차고 복귀는 임무가 아니라 트럭의 상태다
(기술 요구사항 3.1절): to_charge … released, returning, parked.

자리는 한 번에 한 대만 쓴다(DSP-3). next() 는 자리를 확인하고 잡는 일을 한 번에 해야 하므로
부르는 쪽(node.py)이 트럭 상태의 잠금을 쥔 채로 부른다.
"""

import time

from .station_step import NEED_HUMAN, OK


class Dispatcher:
    """board     mission.Board
    haul      haul.HaulTask
    charge    charge.ChargeTask. None 이면 충전하지 않는다
    truck     truck.Truck
    record    record.Record
    stations  stations.yaml 의 내용
    plan      dispatch.yaml 의 내용 (garage, charge_after, wait)
    change    change(트럭, info): 트럭 상태가 바뀔 때마다 부름
    occupant  occupant(자리, 트럭): 그 자리를 쓰는 다른 트럭의 이름. 없으면 None
    """

    def __init__(self, board, haul, charge, truck, record, stations, plan, change, occupant,
                 clock=time.monotonic):
        self.board, self.haul, self.charge, self.truck = board, haul, charge, truck
        self.record, self.stations, self.plan = record, stations, plan
        self.change, self.occupant = change, occupant
        self.clock = clock
        self.away = set()        # 임무를 하고 나와 아직 차고로 돌아가지 않은 트럭
        self.charged = set()     # 나온 뒤로 충전을 마친(또는 해 본) 트럭

    def next(self, name, info, cancel):
        """name 이 다음에 할 일. (시작할 때의 트럭 상태, 스레드에서 돌릴 함수) 나 None(할 일 없음, 기다림).

        info 는 그 트럭의 지금 상태다. 돌려준 상태에는 갈 자리가 들어 있어, 부르는 쪽이 그대로
        적으면 자리를 잡은 것이 된다.
        """
        mission = self.board.of(name)
        if mission is not None:
            return None if mission.state == 'need_human' else self._haul(mission, name, info, cancel)
        if self.board.waiting():
            load = self.stations['load']['place']
            if self.occupant(load, name) is None:
                mission = self.board.take(name)
                return self._haul(mission, name, {**info, 'place': load}, cancel)
            return self._step_aside(name, info, cancel)
        if name in self.away:
            if self._charges() and name not in self.charged:
                place = self.stations['charge']['place']
                if self.occupant(place, name) is not None:
                    return None                    # 앞 트럭의 충전이 끝날 때까지 그 자리에서 기다린다
                return self._charge(name, place, cancel)
            return self._home(name, cancel)
        return None

    def confirm(self, name, skip=False, place=None):
        """사람이 확인함(ack). 그 트럭의 임무가 사람을 기다리고 있었으면 멈춘 단계로 되돌린다.

        skip 이면 그 단계를 된 것으로 본다(사람이 손으로 마쳤을 때). 한 일을 글로 돌려준다.
        place 는 트럭이 선 자리다. 임무 없이 충전 자리에서 멈춘 트럭은 다음 배차에서 충전을 다시 하고,
        skip 이면 충전을 한 것으로 쳐서 차고로 돌아간다(충전기를 손으로 정리했을 때). 손으로 보낸
        충전 명령으로 멈춘 트럭도 차고 밖에 나와 있으므로 같게 다룬다.
        """
        mission = self.board.of(name)
        if mission is None:
            if self._charges() and place == self.stations['charge']['place'] and name not in self.charged:
                self.away.add(name)
                if skip:
                    self.charged.add(name)
                    return '충전을 건너뛰고 차고로 돌아갑니다'
                return '기다리는 임무가 없으면 충전을 다시 합니다'
            return ''
        if mission.state != 'need_human':
            return ''
        stage = mission.stage
        state = self.board.resume(mission, skip)
        if state == 'unloading' and not self.haul.unloads:
            self.board.update(mission, state='done')
            state = 'done'
        if state == 'done':                         # 마지막 단계를 사람이 마쳤다. 돌릴 일이 남지 않는다
            self.haul._summary(mission, name, OK, '사람이 넘김')
            return f'{mission.id} 끝 ({stage} 단계를 사람이 넘김)'
        return f'{mission.id} 을 {state} 단계부터 이어서 합니다' + (f' ({stage} 단계를 넘김)' if skip else '')

    # ---- 할 일
    def _haul(self, mission, name, info, cancel):
        self.away.add(name)
        self.charged.discard(name)
        start = {**_blank(info.get('place')), 'state': mission.state, 'mission': mission.id}
        return start, lambda: self.haul.run(mission, name, cancel, place=start['place'])

    def _charges(self):
        return self.charge is not None and bool(self.plan.get('charge_after', True))

    def _charge(self, name, place, cancel):
        def work():
            outcome = self.charge.run(name, go=True, cancel=cancel)
            if outcome.result != NEED_HUMAN:        # 충전에 실패해도 다시 가지 않고 차고로 돌아간다
                self.charged.add(name)

        return {**_blank(place), 'state': 'to_charge'}, work

    def _home(self, name, cancel):
        garage = self.plan['garage'][name]
        place = garage['place']
        if self.occupant(place, name) is not None:
            return None

        def work():
            started, t0 = time.time(), self.clock()
            ok, note = True, ''
            for stop in garage.get('route') or []:
                ok, note = self.truck.go(name, stop, cancel)
                if not ok:
                    break
            if ok:
                ok, note = self.truck.dock(name, place, cancel)
            self.record.step(truck=name, place=place, step='return', result=OK if ok else NEED_HUMAN,
                             started=started, seconds=self.clock() - t0, note=note)
            if ok:
                self.away.discard(name)
                self.charged.discard(name)
                self.change(name, {**_blank(place), 'state': 'parked', 'result': OK})
            else:
                self.truck.show(name, 'need_human')
                self.change(name, {**_blank(place), 'state': 'need_human', 'result': NEED_HUMAN,
                                   'note': note or '차고에 가지 못했습니다'})

        return {**_blank(place), 'state': 'returning'}, work

    def _step_aside(self, name, info, cancel):
        wait = self.plan.get('wait')
        if not wait or name not in self.away or info.get('place') == wait:
            return None
        if self.occupant(wait, name) is not None:
            return None

        def work():
            ok, note = self.truck.go(name, wait, cancel)
            self.change(name, {**_blank(wait), 'result': OK if ok else 'failed',
                               'note': '적재소가 빌 때까지 기다립니다' if ok else note})

        return {**_blank(wait), 'state': 'moving', 'note': '적재소가 차 있어 대기 자리로'}, work


def _blank(place=None):
    return {'state': 'idle', 'place': place, 'step': None, 'phase': None, 'job': None,
            'mission': None, 'result': None, 'note': ''}

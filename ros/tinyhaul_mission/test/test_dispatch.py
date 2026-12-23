"""배차: 비어 있는 트럭이 다음에 할 일 (가짜 트럭 + 가짜 팔)."""

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(__file__))
from fakes import CHARGE_PHASES, Clock, FakeArm, Yard  # noqa: E402

from tinyhaul_mission.charge import ChargeTask  # noqa: E402
from tinyhaul_mission.dispatch import Dispatcher  # noqa: E402
from tinyhaul_mission.haul import HaulTask  # noqa: E402
from tinyhaul_mission.mission import Board  # noqa: E402
from tinyhaul_mission.record import Record  # noqa: E402
from tinyhaul_mission.truck import FakeTruck  # noqa: E402

COMMON = {'timeout': 60, 'stop_wait': 60, 'yaw_tolerance': 20}
STATIONS = {'load': {'kind': 'load', 'place': 'load', 'zone': 'load', **COMMON},
            'unload': {'kind': 'unload', 'place': 'dock', 'route': ['dock_pass'], 'enabled': False, **COMMON},
            'charge': {'kind': 'charge', 'place': 'charge', 'zone': 'charge', **COMMON}}
FREE = ('idle', 'released', 'parked')


class Setup:
    def __init__(self, charge_after=True, load='ok', charge='ok'):
        self.clock, self.truck, self.record, self.yard = Clock(), FakeTruck(auto=True), Record(), Yard()
        self.cancel = threading.Event()
        self.board = Board({'hazard': 0}, ('A', 'B'))
        self.arms = {'load': FakeArm(load, phases=()), 'charge': FakeArm(charge, phases=CHARGE_PHASES)}
        timing = {'poll': 0.5, 'clock': self.clock, 'sleep': self.clock.sleep}
        haul = HaulTask(self.truck, self.arms, self.record, STATIONS, self.board,
                        change=self.yard.change, claim=self.yard.claim, **timing)
        charge_task = ChargeTask(self.truck, self.arms['charge'], self.record, STATIONS['charge'],
                                 on_change=self.yard.change, **timing)
        plan = {'charge_after': charge_after, 'wait': 'wait_load',
                'garage': {'pinky1': {'place': 'garage_a', 'route': ['garage_a_back']},
                           'pinky2': {'place': 'garage_b', 'route': ['garage_b_back']}}}
        self.dispatcher = Dispatcher(self.board, haul, charge_task, self.truck, self.record, STATIONS,
                                     plan, change=self.yard.change, occupant=self.yard.occupant,
                                     clock=self.clock)

    def tick(self, name='pinky1'):
        """node.py 의 _dispatch 가 트럭 한 대에 하는 일. 일을 주었으면 끝까지 돌리고 처음 상태를 돌려준다."""
        info = self.yard.trucks[name]
        if info['state'] not in FREE:
            return None
        action = self.dispatcher.next(name, info, self.cancel)
        if action is None:
            return None
        start, work = action
        self.yard.trucks[name] = start
        self.arms['charge'].reads = 0                  # 가짜 팔을 다음 충전에 다시 쓴다
        work()
        return start

    def went(self, name='pinky1'):
        return [where for who, what, where in self.truck.events if who == name and what == 'go']


def test_idle_truck_takes_the_waiting_mission_and_claims_the_loading_spot():
    s = Setup()
    assert s.tick() is None                             # 주문이 없으면 할 일이 없다
    s.board.order(1, 'hazard', 'A')
    start = s.tick()
    assert (start['state'], start['place'], start['mission']) == ('to_load', 'load', 'm-0001')
    assert s.board.missions[0].state == 'done' and s.board.missions[0].truck == 'pinky1'


def test_with_no_mission_left_it_charges_then_parks():
    s = Setup()
    s.board.order(1, 'hazard', 'A')
    s.tick()
    assert s.tick()['state'] == 'to_charge'
    assert s.yard.trucks['pinky1']['state'] == 'released' and len(s.arms['charge'].requests) == 1
    assert s.tick()['state'] == 'returning'
    assert s.yard.trucks['pinky1'] == {**s.yard.trucks['pinky1'], 'state': 'parked', 'place': 'garage_a'}
    assert s.went()[-3:] == ['charge', 'garage_a_back', 'garage_a']
    assert s.tick() is None                             # 차고에 서면 더 할 일이 없다
    assert s.record.lines[-1]['step'] == 'return' and s.record.lines[-1]['mission'] is None


def test_waiting_missions_come_before_charging():
    s = Setup()
    s.board.order(2, 'hazard', 'A')
    s.tick()
    assert s.tick()['mission'] == 'm-0002'
    assert s.arms['charge'].requests == []
    assert s.tick()['state'] == 'to_charge'


def test_charging_can_be_turned_off():
    s = Setup(charge_after=False)
    s.board.order(1, 'hazard', 'A')
    s.tick()
    assert s.tick()['state'] == 'returning' and s.arms['charge'].requests == []


def test_failed_charge_still_goes_home_but_a_stuck_one_does_not():
    s = Setup(charge='failed')
    s.board.order(1, 'hazard', 'A')
    s.tick(), s.tick()
    assert s.tick()['state'] == 'returning'
    s = Setup(charge='need_human')
    s.board.order(1, 'hazard', 'A')
    s.tick(), s.tick()
    assert s.yard.trucks['pinky1']['state'] == 'need_human' and s.tick() is None


def test_second_truck_waits_in_the_garage_while_the_loading_spot_is_taken():
    s = Setup()
    s.board.order(2, 'hazard', 'A')
    s.yard.trucks['pinky1'] = {'state': 'loading', 'place': 'load', 'mission': 'm-0001'}
    assert s.tick('pinky2') is None and s.went('pinky2') == []
    assert s.board.missions[1].truck is None            # 임무를 맡지도 않는다
    s.yard.trucks['pinky1'] = {'state': 'released', 'place': 'charge', 'mission': None}
    assert s.tick('pinky2')['mission'] == 'm-0001'      # 자리가 비면 가장 오래 기다린 임무를 맡는다


def test_truck_that_is_out_steps_aside_to_the_waiting_spot():
    s = Setup()
    s.board.order(1, 'hazard', 'A')
    s.tick('pinky2')                                    # pinky2 가 한 바퀴를 돌고 도크에 서 있다
    s.board.order(1, 'hazard', 'B')
    s.yard.trucks['pinky1'] = {'state': 'loading', 'place': 'load', 'mission': None}
    assert s.tick('pinky2')['state'] == 'moving'
    assert s.yard.trucks['pinky2']['place'] == 'wait_load' and s.went('pinky2')[-1] == 'wait_load'
    assert s.tick('pinky2') is None                     # 대기 자리에서는 더 움직이지 않는다


def test_confirm_resumes_the_stuck_mission_on_the_same_truck():
    s = Setup(load='failed')
    s.board.order(1, 'hazard', 'A')
    s.tick()
    mission = s.board.missions[0]
    assert mission.state == 'need_human' and s.tick() is None
    s.arms['load'].result = 'ok'
    assert '이어서' in s.dispatcher.confirm('pinky1')
    s.yard.trucks['pinky1'] = {**s.yard.trucks['pinky1'], 'state': 'idle'}     # node.py 의 ack
    start = s.tick()
    assert (start['state'], start['place']) == ('loading', 'load') and mission.state == 'done'
    assert s.dispatcher.confirm('pinky1') == ''         # 멈춘 임무가 없으면 아무것도 하지 않는다


def test_confirm_with_skip_on_the_last_stage_finishes_the_mission():
    s = Setup()
    s.board.order(1, 'hazard', 'A')
    mission = s.board.take('pinky1')
    s.board.update(mission, state='need_human', stage='docking', note='Nav2 실패')
    assert '끝' in s.dispatcher.confirm('pinky1', skip=True)
    assert mission.state == 'done' and s.record.lines[-1]['step'] == 'mission'


def stuck_at_charge(**kwargs):
    """임무를 마치고 충전하다 팔이 사람을 부른 트럭. 사람이 ack 해 트럭 상태가 idle 로 돌아간 데까지."""
    s = Setup(charge='need_human', **kwargs)
    s.board.order(1, 'hazard', 'A')
    s.tick(), s.tick()
    assert s.yard.trucks['pinky1']['state'] == 'need_human'
    s.yard.trucks['pinky1'] = {**s.yard.trucks['pinky1'], 'state': 'idle'}
    return s


def test_confirm_at_the_charger_charges_again():
    s = stuck_at_charge()
    assert '충전을 다시' in s.dispatcher.confirm('pinky1', place='charge')
    s.arms['charge'].result = 'ok'
    assert s.tick()['state'] == 'to_charge' and len(s.arms['charge'].requests) == 2
    assert s.tick()['state'] == 'returning'


def test_confirm_with_skip_at_the_charger_goes_home_without_charging():
    s = stuck_at_charge()
    assert '건너뛰고' in s.dispatcher.confirm('pinky1', skip=True, place='charge')
    assert s.tick()['state'] == 'returning' and len(s.arms['charge'].requests) == 1


def test_confirm_with_skip_elsewhere_does_not_skip_the_charge():
    s = stuck_at_charge()
    assert s.dispatcher.confirm('pinky1', skip=True, place='garage_a') == ''
    s.arms['charge'].result = 'ok'
    assert s.tick()['state'] == 'to_charge'


def test_truck_stuck_by_a_hand_sent_charge_is_treated_the_same():
    s = Setup()                                        # 임무 없이 손으로 충전을 보냈다가 멈춘 트럭
    s.yard.trucks['pinky1'] = {**s.yard.trucks['pinky1'], 'state': 'idle', 'place': 'charge'}
    assert '건너뛰고' in s.dispatcher.confirm('pinky1', skip=True, place='charge')
    assert s.tick()['state'] == 'returning' and s.arms['charge'].requests == []

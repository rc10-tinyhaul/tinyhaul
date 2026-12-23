"""임무 한 바퀴 (가짜 트럭 + 가짜 팔)."""

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(__file__))
from fakes import Clock, FakeArm, Yard  # noqa: E402

from tinyhaul_mission.haul import HaulTask  # noqa: E402
from tinyhaul_mission.mission import Board  # noqa: E402
from tinyhaul_mission.record import Record  # noqa: E402
from tinyhaul_mission.truck import FakeTruck  # noqa: E402

COMMON = {'timeout': 60, 'stop_wait': 60, 'yaw_tolerance': 20}


def stations(unload=False):
    return {'load': {'kind': 'load', 'place': 'load', 'zone': 'load', **COMMON},
            'unload': {'kind': 'unload', 'place': 'dock', 'route': ['dock_pass'], 'near': 60,
                       'enabled': unload, **COMMON}}


class Setup:
    def __init__(self, load='ok', unload=None, truck=None, names=('pinky1', 'pinky2'), default_bins=()):
        self.clock = Clock()
        self.truck = truck or FakeTruck(auto=True)
        self.record = Record()
        self.yard = Yard(names)
        self.board = Board({'hazard': 0, 'cold': 1}, ('A', 'B'), default_bins=default_bins)
        self.arms = {'load': FakeArm(load, phases=())}
        if unload:
            self.arms['unload'] = FakeArm(unload, phases=())
        self.haul = HaulTask(self.truck, self.arms, self.record, stations(bool(unload)), self.board,
                             change=self.yard.change, claim=self.yard.claim, poll=0.5,
                             clock=self.clock, sleep=self.clock.sleep)

    def run(self, item='cold', to='B', cancel=None):
        self.board.order(1, item, to)
        self.mission = self.board.take('pinky1')
        return self.again(cancel)

    def again(self, cancel=None):
        return self.haul.run(self.mission, 'pinky1', cancel, place=self.yard.trucks['pinky1']['place'])

    def moves(self):
        return [(what, where) for name, what, where in self.truck.events if what != 'show']


def test_lap_without_unloading_ends_at_the_dock():
    s = Setup()
    outcome = s.run()
    assert outcome.result == 'ok' and s.mission.state == 'done' and s.mission.finished
    assert s.moves() == [('go', 'load'), ('release', None), ('go', 'dock_pass'), ('go', 'dock')]
    assert s.arms['load'].requests == [('load', {'mission': 'm-0001', 'item': 'cold', 'slot': 1})]
    assert s.yard.states('pinky1')[-1] == 'idle'
    assert s.yard.trucks['pinky1']['place'] == 'dock' and s.yard.trucks['pinky1']['mission'] is None
    stages = [state for state in s.yard.states('pinky1') if state != 'idle']
    assert list(dict.fromkeys(stages)) == ['to_load', 'loading', 'hauling', 'docking']


def test_lap_with_unloading_asks_the_dock_arm_and_releases_after():
    s = Setup(unload='ok')
    assert s.run(to='A').result == 'ok'
    assert s.arms['unload'].requests == [('unload', {'mission': 'm-0001', 'to': 'A'})]
    assert s.moves()[-2:] == [('go', 'dock'), ('release', None)]


def test_every_line_of_the_record_carries_the_mission():
    s = Setup()
    s.run()
    assert {line['mission'] for line in s.record.lines} == {'m-0001'}
    assert [line['step'] for line in s.record.lines] == [
        'to_load', 'stopped', 'request', 'wait', 'clear', 'loading', 'hauling', 'docking', 'mission']
    assert s.record.lines[-1]['result'] == 'ok' and s.record.lines[-1]['place'] is None


def test_failed_loading_holds_the_truck_and_calls_a_person():
    s = Setup(load='failed')
    outcome = s.run()
    assert outcome.result == 'need_human'
    assert (s.mission.state, s.mission.stage) == ('need_human', 'loading')
    assert s.yard.trucks['pinky1']['state'] == 'need_human' and s.yard.trucks['pinky1']['place'] == 'load'
    assert ('go', 'dock_pass') not in s.moves()
    assert s.truck.displays['pinky1'] == 'need_human'
    assert s.record.lines[-1]['step'] == 'mission' and s.record.lines[-1]['result'] == 'need_human'


def test_after_a_person_confirms_it_loads_again_and_finishes():
    s = Setup(load='failed')
    s.run()
    s.arms['load'].result = 'ok'
    assert s.board.resume(s.mission) == 'loading'
    assert s.again().result == 'ok' and s.mission.state == 'done'
    assert len(s.arms['load'].requests) == 2
    assert s.moves().count(('go', 'load')) == 1         # 적재소로 다시 가지 않는다
    assert s.truck.displays['pinky1'] == 'off'


def test_skipping_the_stage_does_not_ask_the_arm_again():
    s = Setup(load='need_human')
    s.run()
    assert s.board.resume(s.mission, skip=True) == 'hauling'
    assert s.again().result == 'ok'
    assert len(s.arms['load'].requests) == 1 and s.moves()[-1] == ('go', 'dock')


def test_truck_that_cannot_get_there_calls_a_person():
    class Stuck(FakeTruck):
        def go(self, name, place, cancel=None):
            self.events.append((name, 'go', place))
            return False, 'Nav2 실패'

    s = Setup(truck=Stuck())
    assert s.run().result == 'need_human'
    assert (s.mission.stage, s.mission.note) == ('to_load', 'Nav2 실패')
    assert s.arms['load'].requests == []


def test_it_waits_at_the_loading_spot_until_the_dock_is_free():
    s = Setup()
    s.yard.trucks['pinky2'] = {'state': 'idle', 'place': 'dock'}
    seen = []

    def on_request():                                  # 싣는 동안에는 아직 도크에 다른 트럭이 있다
        seen.append(s.yard.trucks['pinky1']['place'])

    s.arms['load'].on_request = on_request
    real_sleep, naps = s.clock.sleep, []

    def sleep(seconds):                                # 세 번 기다린 뒤 도크의 트럭이 떠난다
        naps.append(seconds)
        if len(naps) == 3:
            s.yard.trucks['pinky2'] = {'state': 'moving', 'place': 'wait_load'}
        real_sleep(seconds)

    s.haul.sleep = sleep
    assert s.run().result == 'ok'
    assert seen == ['load'] and len(naps) >= 3
    assert any('dock 자리를 pinky2 이 쓰고 있어' in info['note'] for _, info in s.yard.changes)


def test_emergency_stop_while_waiting_for_a_spot():
    s = Setup()
    s.yard.trucks['pinky2'] = {'state': 'idle', 'place': 'load'}
    cancel = threading.Event()
    cancel.set()
    outcome = s.run(cancel=cancel)
    assert outcome.result == 'need_human' and outcome.note == '전체 정지'
    assert s.truck.events == [('pinky1', 'show', 'off'), ('pinky1', 'show', 'need_human')]


def test_what_was_loaded_comes_from_the_loading_station():
    s = Setup()
    real = s.arms['load'].state
    s.arms['load'].state = lambda: {**real(), 'item': 'hazard', 'to': 'A'}     # 제어기가 실은 화물을 알림
    s.board.order(1)
    s.mission = s.board.take('pinky1')
    assert s.again().result == 'ok'
    assert s.arms['load'].requests == [('load', {'mission': 'm-0001', 'item': None, 'slot': None})]
    assert (s.mission.item, s.mission.slot, s.mission.to) == ('hazard', 0, 'A')


def test_a_mission_without_a_bin_is_unloaded_to_the_default_bins_in_turn():
    s = Setup(unload='ok', default_bins=('A', 'B'))
    assert s.run(item=None, to=None).result == 'ok'
    assert s.run(item=None, to=None).result == 'ok'
    assert s.run(item=None, to='A').result == 'ok'                    # 주문이 정한 칸은 그대로
    assert [body['to'] for kind, body in s.arms['unload'].requests] == ['A', 'B', 'A']
    assert [m.to for m in s.board.missions] == ['A', 'B', 'A']


def test_without_default_bins_the_unload_request_goes_without_a_bin():
    s = Setup(unload='ok')
    assert s.run(item=None, to=None).result == 'ok'
    assert s.arms['unload'].requests == [('unload', {'mission': 'm-0001', 'to': None})]


def test_default_bins_are_not_used_when_unloading_is_off():
    s = Setup(default_bins=('A', 'B'))
    assert s.run(item=None, to=None).result == 'ok'
    assert s.mission.to is None

"""충전 흐름과 자리 작업 순서 (가짜 트럭 + 가짜 팔)."""

import json
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from fakes import Clock, FakeArm  # noqa: E402

from tinyhaul_mission.charge import ChargeTask, occupant  # noqa: E402
from tinyhaul_mission.record import Record  # noqa: E402
from tinyhaul_mission.station_step import StationStep  # noqa: E402
from tinyhaul_mission.truck import FakeTruck  # noqa: E402

STATION = {'kind': 'charge', 'place': 'charge', 'zone': 'charge', 'timeout': 120, 'stop_wait': 60,
           'yaw_tolerance': 20}


def run(arm, truck=None, go=True, cancel=None, record=None):
    clock = Clock()
    truck = truck or FakeTruck(auto=True)
    record = record or Record()
    changes = []
    task = ChargeTask(truck, arm, record, STATION, on_change=lambda n, i: changes.append(i),
                      poll=0.5, clock=clock, sleep=clock.sleep)
    outcome = task.run('pinky1', go=go, cancel=cancel)
    return outcome, truck, record, changes


def kinds(truck):
    return [what for _, what, _ in truck.events]


def test_ok_goes_requests_shows_and_releases():
    arm = FakeArm('ok')
    outcome, truck, record, changes = run(arm)
    assert outcome.result == 'ok' and outcome.job == 'j-1'
    assert arm.requests == [('charge', {'truck': 'pinky1'})]
    # 보냄 -> 충전 중 -> 충전 완료(뽑는 중) -> 표시 끔 -> 출발 허용
    assert kinds(truck) == ['go', 'show', 'show', 'show', 'release']
    assert [d for _, w, d in truck.events if w == 'show'] == ['charging', 'charged', 'off']
    states = [c['state'] for c in changes]
    assert states[0] == 'to_charge' and 'at_charge' in states and 'charging' in states
    assert states[-1] == 'released' and changes[-1]['result'] == 'ok'
    assert [line['step'] for line in record.lines] == ['go', 'stopped', 'request', 'wait', 'clear', 'charge']
    assert all(line['result'] == 'ok' for line in record.lines)


def test_failed_charge_still_releases_without_charging():
    outcome, truck, record, changes = run(FakeArm('failed'))
    assert outcome.result == 'failed'
    assert kinds(truck)[-1] == 'release'
    assert changes[-1]['state'] == 'released' and changes[-1]['note'].startswith('충전 없이 출발')
    assert record.lines[-1] == {**record.lines[-1], 'step': 'charge', 'result': 'failed'}


def test_failed_plug_shows_nothing_and_releases():
    """체결 실패 신호: 팔이 holding 없이 뽑기로 가면 충전 중도 완료도 표시하지 않는다."""
    arm = FakeArm('failed', phases=('inserting', 'confirming', 'removing'))
    outcome, truck, _, changes = run(arm)
    assert outcome.result == 'failed'
    assert [d for _, w, d in truck.events if w == 'show'] == []
    assert kinds(truck)[-1] == 'release' and changes[-1]['state'] == 'released'


def test_stop_while_charged_turns_the_display_to_need_human():
    arm = FakeArm(result='ok', phases=('inserting', 'confirming', 'holding', 'removing'))
    arm.result = None                               # 뽑는 중에 끝나지 않음 -> 시간 제한
    outcome, truck, _, _ = run(arm)
    assert outcome.result == 'need_human'
    assert [d for _, w, d in truck.events if w == 'show'] == ['charging', 'charged', 'need_human']


def test_arm_need_human_holds_the_truck():
    outcome, truck, _, changes = run(FakeArm('need_human'))
    assert outcome.result == 'need_human'
    assert 'release' not in kinds(truck)
    assert truck.displays['pinky1'] == 'need_human'
    assert changes[-1]['state'] == 'need_human'


def test_timeout_sends_stop_and_calls_a_person():
    arm = FakeArm(result=None)                      # 끝나지 않는 팔
    outcome, truck, record, _ = run(arm)
    assert outcome.result == 'need_human' and outcome.step == 'wait'
    assert arm.stops == 1
    assert 'release' not in kinds(truck)
    assert '120초' in record.lines[-1]['note']


def test_no_request_before_the_truck_has_stopped():
    """순서 위반: 트럭이 서지 않았으면 팔에 요청하지 않는다 (INT-2)."""
    arm = FakeArm('ok')
    truck = FakeTruck(auto=False)                   # 아무도 "섰음"을 알리지 않음
    outcome, truck, _, _ = run(arm, truck)
    assert outcome.result == 'failed' and outcome.step == 'stopped'
    assert arm.requests == []
    assert kinds(truck) == ['go', 'release']        # 충전 없이 출발


def test_request_is_sent_only_after_the_person_says_stopped():
    arm, truck = FakeArm('ok'), FakeTruck(auto=False)
    clock = Clock()
    reads = {'n': 0}
    original = truck.stopped

    def stopped(name, place):                      # 세 번째로 물을 때 사람이 "섰음"을 알린다
        reads['n'] += 1
        if reads['n'] == 3:
            truck.mark_stopped(name, place)
        return original(name, place)

    truck.stopped = stopped
    arm.on_request = lambda: truck.events.append(('pinky1', 'request', None))
    ChargeTask(truck, arm, Record(), STATION, clock=clock, sleep=clock.sleep).run('pinky1', go=False)
    assert kinds(truck) == ['mark_stopped', 'request', 'show', 'show', 'show', 'release']


def test_release_only_after_clear():
    """순서 위반: 결과가 ok 여도 팔이 물러나지 않았으면 출발시키지 않는다."""
    outcome, truck, _, _ = run(FakeArm('ok', clear=False))
    assert outcome.result == 'need_human' and outcome.step == 'clear'
    assert 'release' not in kinds(truck)


@pytest.mark.parametrize('code, result', [(409, 'failed'), (500, 'need_human')])
def test_rejected_request(code, result):
    arm = FakeArm('ok', code=code)
    outcome, truck, _, _ = run(arm)
    assert outcome.result == result and outcome.step == 'request'
    assert arm.reads == 0


@pytest.mark.parametrize('refuse, result', [('refused', 'failed'), ('unknown', 'need_human')])
def test_controller_unreachable(refuse, result):
    outcome, _, _, _ = run(FakeArm('ok', refuse=refuse))
    assert outcome.result == result and outcome.step == 'request'


def test_emergency_stop_during_wait():
    arm, cancel = FakeArm(result=None), threading.Event()
    clock = Clock()
    step = StationStep('charge', 'charge', arm, FakeTruck(auto=True), clock=clock, sleep=clock.sleep,
                       on_arm=lambda state: cancel.set() if state['phase'] == 'holding' else None)
    step.truck.go('pinky1', 'charge')
    outcome = step.run('pinky1', {'truck': 'pinky1'}, cancel)
    assert outcome.result == 'need_human' and outcome.note == '전체 정지'
    assert arm.stops == 1


def test_go_failure_skips_the_arm():
    class Stuck(FakeTruck):
        def go(self, name, place, cancel=None):
            self.events.append((name, 'go', place))
            return False, 'Nav2 실패'

    arm = FakeArm('ok')
    outcome, truck, record, changes = run(arm, Stuck())
    assert outcome.result == 'failed' and outcome.step == 'go'
    assert arm.requests == []
    assert changes[-1]['state'] == 'released'
    assert [line['step'] for line in record.lines] == ['go']


def test_record_file_has_one_json_line_per_step(tmp_path):
    path = tmp_path / 'sub' / 'mission.jsonl'
    run(FakeArm('ok'), record=Record(str(path)))
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert [line['step'] for line in lines] == ['go', 'stopped', 'request', 'wait', 'clear', 'charge']
    assert set(lines[0]) == {'time', 'truck', 'place', 'step', 'result', 'seconds', 'job', 'note', 'mission'}
    assert lines[-1]['job'] == 'j-1' and lines[-1]['truck'] == 'pinky1'


def test_occupant_blocks_a_second_truck_at_the_charging_spot():
    def info(state, place='charge'):
        return {'state': state, 'place': place}

    assert occupant({'pinky1': info('idle', None), 'pinky2': info('idle', None)}, 'charge', 'pinky2') is None
    for state in ('to_charge', 'at_charge', 'charging', 'need_human', 'released'):
        assert occupant({'pinky1': info(state), 'pinky2': info('idle', None)}, 'charge', 'pinky2') == 'pinky1'
    assert occupant({'pinky1': info('charging')}, 'charge', 'pinky1') is None       # 자기 자신
    assert occupant({'pinky1': info('moving', 'garage_a_road')}, 'charge', 'pinky2') is None   # 떠나는 중
    assert occupant({'pinky1': info('need_human', 'garage_a_road')}, 'charge', 'pinky2') is None

"""정책 실행기: 가짜 명령(짧은 파이썬)으로 순서, 체결 신호, 그리퍼 확인, 멈춤을 본다. LeRobot 없이 돈다."""
import json
import sys
import threading
import time

import pytest

from omx_loading.policy_executor import ConfigError, PolicyExecutor, gripper_is_open, load_policies
from omx_loading.station import PHASES, Station

PLUG, UNPLUG = 'act_charge_plug_x', 'act_charge_unplug_x'


class FakeCommands:
    """명령마다 log 파일에 한 줄을 남기는 짧은 파이썬. 정책은 seconds 만큼 기다린다(시험에서는 짧게)."""

    def __init__(self, log, gripper=1000, gripper_code=0, codes=None, seconds=None):
        self.log, self.gripper_value, self.gripper_code = str(log), gripper, gripper_code
        self.codes = codes or {}
        self.seconds = seconds

    def _py(self, text, *args):
        return [sys.executable, '-c', text, self.log, *map(str, args)]

    def rollout(self, policy, seconds):
        wait = self.seconds if self.seconds is not None else seconds
        return self._py('import sys, time\n'
                        'open(sys.argv[1], "a").write(f"rollout {sys.argv[2]} {sys.argv[3]}\\n")\n'
                        'time.sleep(float(sys.argv[4]))\n'
                        'sys.exit(int(sys.argv[5]))', policy, f'{seconds:g}', wait, self.codes.get(policy, 0))

    def replay(self, dataset, episode):
        return self._py('import sys\nopen(sys.argv[1], "a").write(f"replay {sys.argv[2]} {sys.argv[3]}\\n")\n'
                        'sys.exit(int(sys.argv[4]))', dataset, episode, self.codes.get(dataset, 0))

    def gripper(self):
        return self._py('import sys\n'
                        'open(sys.argv[1], "a").write("gripper\\n")\n'
                        'print(sys.argv[2]); sys.exit(int(sys.argv[3]))', self.gripper_value, self.gripper_code)

    def park(self):
        return self._py('import sys\nopen(sys.argv[1], "a").write("park\\n")')


def spec(**over):
    base = {'plug': {'policy': PLUG, 'seconds': 20.0}, 'unplug': {'policy': UNPLUG, 'seconds': 20.0},
            'confirm_wait': 0.3, 'hold': 0.2, 'gripper_open_above': 500, 'gripper_open_below': None}
    base.update(over)
    return {'charge': base}


def lines(log):
    return log.read_text().splitlines() if log.exists() else []


def start(executor, kind='charge'):
    station = Station(executor, (kind,))
    station.start(kind, {'truck': 'pinky1'})
    return station


def watch_phases(station, timeout=10.0):
    seen, end = [], time.monotonic() + timeout
    while time.monotonic() < end:
        snap = station.snapshot()
        if snap['phase'] and (not seen or seen[-1] != snap['phase']):
            seen.append(snap['phase'])
        if snap['state'] != 'busy':
            return seen, snap
        time.sleep(0.005)
    raise AssertionError('끝나지 않음')


def wait_phase(station, phase, timeout=5.0):
    end = time.monotonic() + timeout
    while station.snapshot()['phase'] != phase:
        assert time.monotonic() < end, f'{phase} 에 이르지 않음'
        time.sleep(0.005)


def test_charge_runs_phases_in_order_and_parks_once(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(), FakeCommands(log, seconds=0.05), poll=0.01, log=lambda t: None)
    seen, snap = watch_phases(start(executor))
    assert seen == list(PHASES['charge'])
    assert snap == {'state': 'idle', 'job': 'j-1', 'result': 'ok', 'clear': True, 'phase': None}
    assert lines(log) == [f'rollout {PLUG} 20', f'rollout {UNPLUG} 20', 'gripper', 'park']


def test_no_signal_waits_confirm_then_holds(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(confirm_wait=0.4, hold=0.3), FakeCommands(log, seconds=0.0), poll=0.01,
                              log=lambda t: None)
    station = start(executor)
    wait_phase(station, 'confirming')
    t0 = time.monotonic()
    wait_phase(station, 'holding')
    waited = time.monotonic() - t0
    wait_phase(station, 'removing')
    held = time.monotonic() - t0 - waited
    assert 0.3 <= waited < 1.0 and 0.2 <= held < 1.0      # 신호가 없으면 confirm_wait 뒤에, hold 는 따로
    station.wait()
    assert station.snapshot()['result'] == 'ok'


def test_ok_signal_moves_on_at_once(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(confirm_wait=30), FakeCommands(log, seconds=0.0), poll=0.01, log=lambda t: None)
    station = start(executor)
    wait_phase(station, 'confirming')
    assert station.signal({'plug': 'ok'}) is True
    assert station.signal({'plug': 'failed'}) is False      # 이미 받음
    seen, snap = watch_phases(station)
    assert 'holding' in seen and snap['result'] == 'ok'


def test_failed_signal_unplugs_without_holding_and_reports_failed(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(confirm_wait=30), FakeCommands(log, seconds=0.0), poll=0.01, log=lambda t: None)
    station = start(executor)
    wait_phase(station, 'confirming')
    station.signal({'plug': 'failed'})
    seen, snap = watch_phases(station)
    assert 'holding' not in seen and seen[-1] == 'removing'
    assert snap['result'] == 'failed' and snap['clear'] is True
    assert lines(log) == [f'rollout {PLUG} 20', f'rollout {UNPLUG} 20', 'gripper', 'park']


def test_signal_outside_confirming_is_dropped(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(confirm_wait=0.2), FakeCommands(log, seconds=0.3), poll=0.01,
                              log=lambda t: None)
    station = start(executor)
    wait_phase(station, 'inserting')
    assert station.signal({'plug': 'failed'}) is False      # 꽂는 중에 온 신호는 버림
    seen, snap = watch_phases(station)
    assert 'holding' in seen and snap['result'] == 'ok'
    assert station.signal({'plug': 'failed'}) is False      # 끝난 뒤에도
    with pytest.raises(ValueError):
        station.signal({'plug': 'maybe'})


def test_gripper_closed_does_not_park_and_calls_a_person(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(), FakeCommands(log, gripper=100, seconds=0.0), poll=0.01, log=lambda t: None)
    station = start(executor)
    station.wait()
    assert station.snapshot()['result'] == 'need_human' and station.snapshot()['clear'] is False
    assert 'park' not in lines(log)


def test_gripper_unreadable_does_not_park(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(), FakeCommands(log, gripper_code=1, seconds=0.0), poll=0.01,
                              log=lambda t: None)
    station = start(executor)
    station.wait()
    assert station.snapshot()['result'] == 'need_human'
    assert lines(log)[-1] == 'gripper'


def test_without_gripper_threshold_parks_without_reading(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(gripper_open_above=None), FakeCommands(log, seconds=0.0), poll=0.01,
                              log=lambda t: None)
    station = start(executor)
    station.wait()
    assert station.snapshot()['result'] == 'ok'
    assert 'gripper' not in lines(log) and lines(log)[-1] == 'park'


def test_stop_kills_the_policy_and_does_not_park(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(), FakeCommands(log, seconds=30), poll=0.01, log=lambda t: None)
    station = start(executor)
    wait_phase(station, 'inserting')
    end = time.monotonic() + 5
    while not lines(log):                                   # 정책 프로세스가 떴을 때
        assert time.monotonic() < end
        time.sleep(0.01)
    proc = executor._proc
    t0 = time.monotonic()
    assert station.stop() == {'state': 'stopped'}
    assert time.monotonic() - t0 < 4 and proc.poll() is not None
    station.wait()
    snap = station.snapshot()
    assert snap['state'] == 'stopped' and snap['result'] == 'need_human' and snap['phase'] == 'inserting'
    time.sleep(0.1)
    assert lines(log) == [f'rollout {PLUG} 20']             # 뽑기, 그리퍼, 내리기 없음


def test_stop_while_holding(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(hold=30), FakeCommands(log, seconds=0.0), poll=0.01, log=lambda t: None)
    station = start(executor)
    wait_phase(station, 'holding')
    station.stop()
    station.wait()
    assert station.snapshot()['state'] == 'stopped'
    assert lines(log) == [f'rollout {PLUG} 20']


def test_policy_failure_is_an_error(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(spec(), FakeCommands(log, codes={PLUG: 1}, seconds=0.0), poll=0.01,
                              log=lambda t: None)
    station = start(executor)
    station.wait()
    snap = station.snapshot()
    assert snap['state'] == 'error' and snap['result'] == 'need_human' and snap['clear'] is False
    assert lines(log) == [f'rollout {PLUG} 20']


def test_single_policy_kind_runs_once_then_finishes(tmp_path):
    log = tmp_path / 'log'
    policies = {'load': {'policy': 'act_load_x', 'seconds': 30.0, 'gripper_open_above': None,
                         'gripper_open_below': None}}
    executor = PolicyExecutor(policies, FakeCommands(log, seconds=0.0), poll=0.01, log=lambda t: None)
    station = start(executor, 'load')
    station.wait()
    assert station.snapshot()['result'] == 'ok' and station.snapshot()['phase'] is None
    assert lines(log) == ['rollout act_load_x 30', 'park']


def test_rollout_children_get_omx_park_0(tmp_path):
    log = tmp_path / 'log'

    class EnvCommands(FakeCommands):
        def rollout(self, policy, seconds):
            return [sys.executable, '-c',
                    'import os, sys; open(sys.argv[1], "a").write(os.environ.get("OMX_PARK", "-") + "\\n")',
                    self.log]

    executor = PolicyExecutor(spec(gripper_open_above=None), EnvCommands(log), poll=0.01, log=lambda t: None)
    station = start(executor)
    station.wait()
    assert lines(log)[:2] == ['0', '0']


def test_only_the_unplug_policy_keeps_the_motor_config(tmp_path):
    # 뽑기 정책은 팔이 쥔 채 버티는 자세에서 이어 시작한다. 연결할 때 힘이 풀리지 않게 OMX_KEEP_CONFIG=1 로 띄운다
    log = tmp_path / 'log'

    class EnvCommands(FakeCommands):
        def rollout(self, policy, seconds):
            return [sys.executable, '-c',
                    'import os, sys\n'
                    'open(sys.argv[1], "a").write(sys.argv[2] + " " + os.environ.get("OMX_KEEP_CONFIG", "-") + "\\n")',
                    self.log, policy]

    executor = PolicyExecutor(spec(gripper_open_above=None), EnvCommands(log), poll=0.01, log=lambda t: None)
    station = start(executor)
    station.wait()
    assert lines(log)[:2] == [f'{PLUG} 0', f'{UNPLUG} 1']


def test_children_stop_on_sigint_even_if_the_station_ignores_it(tmp_path):
    import signal
    log = tmp_path / 'log'

    class Reports(FakeCommands):
        def rollout(self, policy, seconds):
            return [sys.executable, '-c',
                    'import signal, sys\n'
                    'open(sys.argv[1], "a").write(str(signal.getsignal(signal.SIGINT) is signal.SIG_IGN) + "\\n")',
                    self.log]

    before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        executor = PolicyExecutor(spec(gripper_open_above=None), Reports(log), poll=0.01, log=lambda t: None)
        station = start(executor)
        station.wait()
    finally:
        signal.signal(signal.SIGINT, before)
    assert lines(log)[:2] == ['False', 'False']


def test_load_policies_reads_the_repo_file_and_checks_fields(tmp_path):
    policies = load_policies()                                  # 저장소의 config/policies.yaml
    charge = policies['charge']
    assert charge['plug']['policy'].startswith('act_charge_plug_')
    assert charge['confirm_wait'] == 5 and charge['hold'] == 10
    bad = tmp_path / 'p.yaml'
    bad.write_text('charge: {plug: {policy: a, seconds: 1}, confirm_wait: 5, hold: 10}\n')
    with pytest.raises(ConfigError):
        load_policies(str(bad))
    bad.write_text('load: {policy: a, seconds: 1, gripper_open_above: 1, gripper_open_below: 2}\n')
    with pytest.raises(ConfigError):
        load_policies(str(bad))


def test_gripper_threshold_direction():
    assert gripper_is_open(600, {'gripper_open_above': 500}) is True
    assert gripper_is_open(400, {'gripper_open_above': 500}) is False
    assert gripper_is_open(400, {'gripper_open_below': 500}) is True
    assert gripper_is_open(400, {}) is None


def test_dry_run_station_main_serves_signal(tmp_path):
    """omx-station --executor policy --dry-run 이 뜨고 /signal 을 받는다."""
    import urllib.request

    from omx_loading.policy_executor import DryRunCommands
    policies = spec(confirm_wait=30)
    policies['charge']['plug']['seconds'] = 0.05
    policies['charge']['unplug']['seconds'] = 0.05
    executor = PolicyExecutor(policies, DryRunCommands(open_value=501), poll=0.01, log=lambda t: None)
    from omx_loading.station import serve
    station = Station(executor, ('charge',))
    httpd = serve(station, '127.0.0.1', 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        station.start('charge', {})
        wait_phase(station, 'confirming')
        request = urllib.request.Request(url + '/signal', data=json.dumps({'plug': 'failed'}).encode(), method='POST')
        with urllib.request.urlopen(request, timeout=5) as response:
            assert json.loads(response.read()) == {'accepted': True, 'phase': 'confirming'}
        station.wait()
        assert station.snapshot()['result'] == 'failed'
    finally:
        httpd.shutdown()
        httpd.server_close()


# ---- 하차: 요청의 "to" 로 창고 칸의 정책을 고른다
def unload_spec(**over):
    base = {'to': {'A': {'policy': 'act_unload_a_x', 'seconds': 30.0}, 'B': {'policy': 'act_unload_b_x', 'seconds': 25.0}},
            'gripper_open_above': 500, 'gripper_open_below': None}
    base.update(over)
    return {'unload': base}


@pytest.mark.parametrize('to, expected', [('A', 'rollout act_unload_a_x 30'), ('B', 'rollout act_unload_b_x 25')])
def test_unload_runs_the_policy_of_the_requested_bin(tmp_path, to, expected):
    log = tmp_path / 'log'
    executor = PolicyExecutor(unload_spec(), FakeCommands(log, seconds=0.05), poll=0.01, log=lambda t: None)
    station = Station(executor, ('unload',))
    station.start('unload', {'mission': 'm-0001', 'to': to})
    assert station.wait()
    assert lines(log) == [expected, 'gripper', 'park']
    assert station.snapshot() == {'state': 'idle', 'job': 'j-1', 'result': 'ok', 'clear': True, 'phase': None}


@pytest.mark.parametrize('request_body', [{'mission': 'm-0001'}, {'to': None}, {'to': 'C'}, []])
def test_unload_without_a_known_bin_is_refused_before_the_arm_moves(tmp_path, request_body):
    log = tmp_path / 'log'
    executor = PolicyExecutor(unload_spec(), FakeCommands(log, seconds=0.05), poll=0.01, log=lambda t: None)
    station = Station(executor, ('unload',))
    with pytest.raises(ValueError, match='A, B'):
        station.start('unload', request_body)
    assert lines(log) == []
    assert station.snapshot() == {'state': 'idle', 'job': None, 'result': None, 'clear': True, 'phase': None}


def test_unload_with_one_policy_ignores_the_bin(tmp_path):
    log = tmp_path / 'log'
    policies = {'unload': {'policy': 'act_unload_x', 'seconds': 30.0, 'gripper_open_above': None, 'gripper_open_below': None}}
    executor = PolicyExecutor(policies, FakeCommands(log, seconds=0.05), poll=0.01, log=lambda t: None)
    station = Station(executor, ('unload',))
    station.start('unload', {'mission': 'm-0001', 'to': None})
    assert station.wait()
    assert lines(log) == ['rollout act_unload_x 30', 'park']


def test_unload_held_gripper_calls_a_human(tmp_path):
    log = tmp_path / 'log'
    executor = PolicyExecutor(unload_spec(), FakeCommands(log, gripper=100, seconds=0.05), poll=0.01, log=lambda t: None)
    station = Station(executor, ('unload',))
    station.start('unload', {'to': 'A'})
    assert station.wait()
    assert lines(log) == ['rollout act_unload_a_x 30', 'gripper']          # 내리지 않는다
    assert station.snapshot()['result'] == 'need_human' and station.snapshot()['clear'] is False


def test_unload_refusal_is_http_400(tmp_path):
    import urllib.error
    import urllib.request

    from omx_loading.station import serve
    executor = PolicyExecutor(unload_spec(), FakeCommands(tmp_path / 'log', seconds=0.05), poll=0.01, log=lambda t: None)
    station = Station(executor, ('unload',))
    httpd = serve(station, '127.0.0.1', 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{httpd.server_address[1]}/unload'
    try:
        request = urllib.request.Request(url, data=json.dumps({'mission': 'm-0001', 'to': 'C'}).encode(), method='POST')
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(request, timeout=5)
        assert refused.value.code == 400 and 'C' in json.loads(refused.value.read())['error']
        request = urllib.request.Request(url, data=json.dumps({'mission': 'm-0001', 'to': 'B'}).encode(), method='POST')
        with urllib.request.urlopen(request, timeout=5) as response:
            assert json.loads(response.read()) == {'job': 'j-1'}
        assert station.wait()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_load_policies_reads_bins(tmp_path):
    unload = load_policies()['unload']                          # 저장소의 config/policies.yaml
    assert sorted(unload['to']) == ['A', 'B'] and unload['to']['A']['seconds'] > 0
    bad = tmp_path / 'p.yaml'
    for text in ('unload: {to: {}}\n', 'unload: {to: [A, B]}\n', 'unload: {to: {A: {policy: a}}}\n'):
        bad.write_text(text)
        with pytest.raises(ConfigError):
            load_policies(str(bad))


# ---- 정해진 동작 재생: 정책 자리에 {replay, episode}
def test_replay_spec_replays_a_recorded_episode_instead_of_a_policy(tmp_path):
    log, config = tmp_path / 'log', tmp_path / 'p.yaml'
    config.write_text('unload:\n  to:\n    A: {replay: unload_a_x, episode: 3}\n    B: {policy: act_unload_b_x, seconds: 25}\n')
    executor = PolicyExecutor(load_policies(str(config)), FakeCommands(log, seconds=0.05), poll=0.01, log=lambda t: None)
    station = Station(executor, ('unload',))
    station.start('unload', {'to': 'A'})
    assert station.wait()
    station.start('unload', {'to': 'B'})
    assert station.wait()
    assert lines(log) == ['replay unload_a_x 3', 'park', 'rollout act_unload_b_x 25', 'park']
    assert station.snapshot()['result'] == 'ok'


def test_replay_that_fails_is_an_error(tmp_path):
    log = tmp_path / 'log'
    policies = {'unload': {'replay': 'unload_a_x', 'episode': 0, 'gripper_open_above': None, 'gripper_open_below': None}}
    executor = PolicyExecutor(policies, FakeCommands(log, codes={'unload_a_x': 1}), poll=0.01, log=lambda t: None)
    station = Station(executor, ('unload',))
    station.start('unload', {})
    assert station.wait()
    assert station.snapshot()['state'] == 'error' and station.snapshot()['clear'] is False
    assert lines(log) == ['replay unload_a_x 0']


@pytest.mark.parametrize('text', ['unload: {replay: d, policy: p, seconds: 1}\n', 'unload: {replay: d, episode: -1}\n',
                                  'unload: {replay: d, episode: first}\n'])
def test_replay_spec_is_checked(tmp_path, text):
    bad = tmp_path / 'p.yaml'
    bad.write_text(text)
    with pytest.raises(ConfigError):
        load_policies(str(bad))


def test_dry_run_replay_waits_without_moving(tmp_path):
    from omx_loading.policy_executor import DryRunCommands
    policies = {'unload': {'replay': 'unload_a_x', 'episode': 0, 'gripper_open_above': None, 'gripper_open_below': None}}
    executor = PolicyExecutor(policies, DryRunCommands(replay_seconds=0.05), poll=0.01, log=lambda t: None)
    station = Station(executor, ('unload',))
    station.start('unload', {})
    assert station.wait()
    assert station.snapshot()['result'] == 'ok'

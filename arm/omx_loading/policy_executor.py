"""정책 실행기. 로봇팔 제어기(station.py)가 학습한 정책으로 실물 팔을 움직일 때 쓴다. **팔이 움직입니다.**

LeRobot 을 불러오지 않는다. 정책 하나는 scripts/rollout.sh 를 따로 띄워 돌린다(쌍 인식, 작업 문장,
시작할 때 천천히 따라붙기를 그대로 씀). 어느 작업에 어느 정책을 몇 초 돌릴지는 config/policies.yaml 에 있다.

충전(/charge)의 순서 (docs/trd.md 3.2절):

    inserting   꽂기 정책. 끝나도 팔은 충전기를 쥔 채 버틴다(OMX_PARK=0)
    confirming  체결 신호(POST /signal)를 confirm_wait 초 기다린다.
                성공 신호나 신호 없음 → holding, 실패 신호 → removing (결과 failed)
    holding     hold 초 동안 충전한다. 팔은 그대로 버틴다
    removing    뽑기 정책. 거치대에 놓고 원위치까지. 팔이 쥔 채 버티는 자세에서 이어 시작하므로
                OMX_KEEP_CONFIG=1 로 띄워 연결할 때 힘이 풀리지 않게 한다(soft_start.py)
    끝          그리퍼를 읽어 열려 있으면 팔을 쉬는 자세로 내리고(park.py) 결과를 알린다.
                쥐고 있거나 읽지 못하면 내리지 않고 need_human

- 멈추면(/stop) 띄운 프로세스 묶음에 SIGINT 를 보내고(3초 뒤 SIGKILL) 팔을 내리지 않는다. 팔은 그 자리에서 버틴다.
- 정책이 비정상으로 끝나면(정책 폴더가 없을 때도) 예외를 올려 제어기가 error 로 알린다.
- 충전처럼 나뉘지 않은 작업은 정책 하나({policy, seconds})만 돌리고 끝 순서로 간다.
- 창고 칸마다 정책이 다른 작업(하차)은 요청의 "to" 로 정책을 고른다({to: {A: {policy, seconds}, B: ...}}).
  "to" 가 없거나 그 칸의 정책이 없으면 팔을 움직이기 전에 요청을 거절한다(check, 제어기는 HTTP 400).
- 정책 자리에 {replay: 데이터셋, episode: 번호} 를 적으면 정책 대신 기록한 시연 하나를 그대로 재생한다
  (scripts/replay.sh). 정책과 정해진 동작 재생의 성공률을 같은 제어기로 비교할 때 쓴다(LOD-4, UNL-4).
"""
import os
import signal
import subprocess
import sys
import threading
import time

import yaml

POLICIES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'config', 'policies.yaml')
SCRIPTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts')
PLUG_SIGNALS = ('ok', 'failed')
KILL_WAIT = 3.0                   # SIGINT 뒤 SIGKILL 까지 [초]


# 제어기가 SIGINT 를 무시하는 채로 떠도(셸의 뒤에서 띄움) 정책 프로세스는 SIGINT 로 멈추게, 띄울 명령 앞에 붙인다.
# 스레드가 있는 프로그램에서 Popen 의 preexec_fn 은 드물게 멈출 수 있어 쓰지 않는다.
_DEFAULT_SIGINT = [sys.executable, '-c',
                   'import os, signal, sys\n'
                   'signal.signal(signal.SIGINT, signal.SIG_DFL)\n'
                   'os.execvp(sys.argv[1], sys.argv[1:])']


class ExecutorError(Exception):
    """정책을 돌리지 못했다. 제어기는 error(사람 호출)로 알린다."""


class ConfigError(ExecutorError):
    """policies.yaml 이 잘못됐다."""


def _policy_spec(where, spec):
    """움직임 하나: 정책 {policy, seconds} 또는 시연 재생 {replay, episode}."""
    if isinstance(spec, dict) and spec.get('replay'):
        if spec.get('policy'):
            raise ConfigError(f'{where}: policy 와 replay 중 하나만 씁니다.')
        episode = spec.get('episode', 0)
        if isinstance(episode, bool) or not isinstance(episode, int) or episode < 0:
            raise ConfigError(f'{where}: episode(시연 번호)는 0 이상의 정수입니다.')
        return {'replay': str(spec['replay']), 'episode': episode}
    if not isinstance(spec, dict) or not spec.get('policy') or not spec.get('seconds'):
        raise ConfigError(f'{where}: policy(학습 이름)와 seconds(초), 또는 replay(데이터셋 이름)가 있어야 합니다.')
    return {'policy': str(spec['policy']), 'seconds': float(spec['seconds'])}


def load_policies(path=POLICIES_FILE):
    """작업 종류 -> 설정. 형식은 config/policies.yaml 의 주석에 있다."""
    with open(path, encoding='utf-8') as f:
        data = yaml.safe_load(f) or {}
    policies = {}
    for kind, spec in data.items():
        if not isinstance(spec, dict):
            raise ConfigError(f'{path}: {kind} 의 값이 표가 아닙니다.')
        if 'plug' in spec:
            for key in ('unplug', 'confirm_wait', 'hold'):
                if spec.get(key) is None:
                    raise ConfigError(f'{path}: {kind} 에 {key} 가 없습니다.')
            entry = {'plug': _policy_spec(f'{path}: {kind}.plug', spec['plug']),
                     'unplug': _policy_spec(f'{path}: {kind}.unplug', spec['unplug']),
                     'confirm_wait': float(spec['confirm_wait']), 'hold': float(spec['hold'])}
        elif 'to' in spec:
            if not isinstance(spec['to'], dict) or not spec['to']:
                raise ConfigError(f'{path}: {kind}.to 는 창고 칸 이름 -> {{policy, seconds}} 표여야 합니다.')
            entry = {'to': {str(name): _policy_spec(f'{path}: {kind}.to.{name}', one)
                            for name, one in spec['to'].items()}}
        else:
            entry = _policy_spec(f'{path}: {kind}', spec)
        above, below = spec.get('gripper_open_above'), spec.get('gripper_open_below')
        if above is not None and below is not None:
            raise ConfigError(f'{path}: {kind} 에 gripper_open_above 와 gripper_open_below 중 하나만 씁니다.')
        entry['gripper_open_above'] = None if above is None else int(above)
        entry['gripper_open_below'] = None if below is None else int(below)
        policies[kind] = entry
    return policies


def gripper_is_open(value, spec):
    """그리퍼 원값이 열림인가. 기준값이 없으면 None(확인하지 않음)."""
    if spec.get('gripper_open_above') is not None:
        return value > spec['gripper_open_above']
    if spec.get('gripper_open_below') is not None:
        return value < spec['gripper_open_below']
    return None


class ScriptCommands:
    """실물: scripts/ 의 스크립트로 정책을 돌리고, 그리퍼를 읽고, 팔을 내린다."""

    def __init__(self, scripts_dir=SCRIPTS_DIR):
        self.dir = os.path.abspath(scripts_dir)

    def rollout(self, policy, seconds):
        return ['bash', os.path.join(self.dir, 'rollout.sh'), policy, f'{seconds:g}']

    def replay(self, dataset, episode):
        return ['bash', os.path.join(self.dir, 'replay.sh'), dataset, str(episode)]

    def gripper(self):
        return [sys.executable, os.path.join(self.dir, 'gripper.py')]

    def park(self):
        return [sys.executable, os.path.join(self.dir, 'park.py')]


class DryRunCommands:
    """팔 없이 순서만 본다. 정책은 그 시간만큼(재생은 replay_seconds 만큼) 기다리고, 그리퍼는 열림 값(open_value)을 내고,
    내리기는 하지 않는다."""

    def __init__(self, open_value=None, replay_seconds=2.0):
        self.open_value = open_value
        self.replay_seconds = replay_seconds

    def replay(self, dataset, episode):
        return self.rollout(dataset, self.replay_seconds)

    def rollout(self, policy, seconds):
        return [sys.executable, '-c', 'import sys, time; time.sleep(float(sys.argv[1]))', f'{seconds:g}']

    def gripper(self):
        return [sys.executable, '-c', 'import sys; print(sys.argv[1])', str(self.open_value)]

    def park(self):
        return [sys.executable, '-c', 'pass']


class PolicyExecutor:
    """station.FakeExecutor 와 같은 꼴: run(), stop(), 그리고 체결 신호를 받는 signal()."""

    def __init__(self, policies, commands=None, poll=0.1, log=None, clock=time.monotonic):
        self.policies = policies
        self.commands = commands or ScriptCommands()
        self.poll = poll
        self.log = log or (lambda text: print(f'[실행기] {text}', flush=True))
        self.clock = clock
        self._lock = threading.Lock()
        self._proc = None
        self._confirming = False
        self._verdict = None
        self._got = threading.Event()

    # ---- 제어기가 부르는 것
    def run(self, kind, request, stop_event, set_phase):
        """작업을 한 번 하고 'ok', 'failed', 'need_human' 중 하나를 돌려준다. 멈추면 None."""
        spec = self.policies.get(kind)
        if spec is None:
            raise ExecutorError(f'policies.yaml 에 {kind} 가 없습니다.')
        if 'plug' in spec:
            result = self._plug_hold_unplug(spec, stop_event, set_phase)
        else:
            try:
                chosen = self._choose(kind, spec, request)
            except ValueError as error:
                raise ExecutorError(str(error)) from None
            result = 'ok' if self._policy(chosen, stop_event) else None
        if result is None:
            self.log('멈췄습니다. 팔은 그 자리에서 버팁니다.')
            return None
        return self._finish(spec, result, stop_event)

    def check(self, kind, request):
        """시작하기 전에 요청을 본다. 돌릴 정책을 고를 수 없으면 ValueError(제어기는 HTTP 400 으로 거절)."""
        spec = self.policies.get(kind)
        if spec is not None and 'plug' not in spec:
            self._choose(kind, spec, request)

    @staticmethod
    def _choose(kind, spec, request):
        """이 요청에 돌릴 정책({policy, seconds}). 창고 칸마다 다른 작업은 요청의 "to" 로 고른다."""
        if 'to' not in spec:
            return spec
        to = request.get('to') if isinstance(request, dict) else None
        names = ', '.join(spec['to'])
        if to is None:
            raise ValueError(f'{kind} 요청에 창고 칸("to")이 없습니다. 정책이 있는 칸: {names}')
        if str(to) not in spec['to']:
            raise ValueError(f'{kind}: 창고 칸 {to} 의 정책이 없습니다. 정책이 있는 칸: {names}')
        return spec['to'][str(to)]

    def signal(self, body):
        """체결 신호 {"plug": "ok" | "failed"}. 기다리는 중(confirming)에 온 것만 쓰고 True 를 돌려준다."""
        value = body.get('plug') if isinstance(body, dict) else None
        if value not in PLUG_SIGNALS:
            raise ValueError('본문은 {"plug": "ok"} 또는 {"plug": "failed"} 입니다.')
        with self._lock:
            if not self._confirming or self._got.is_set():
                return False
            self._verdict = value
            self._got.set()
        self.log(f'체결 신호: {value}')
        return True

    def stop(self):
        """띄운 프로세스 묶음을 끝낸다. 팔은 내리지 않는다(힘을 유지한 채 그 자리에서 버팀)."""
        with self._lock:
            proc = self._proc
        if proc is None or proc.poll() is not None:
            return
        self._kill(proc, signal.SIGINT)
        try:
            proc.wait(KILL_WAIT)
        except subprocess.TimeoutExpired:
            self._kill(proc, signal.SIGKILL)
            proc.wait()

    # ---- 순서
    def _plug_hold_unplug(self, spec, stop, set_phase):
        set_phase('inserting')
        if not self._policy(spec['plug'], stop):
            return None
        set_phase('confirming')
        verdict = self._confirm(spec['confirm_wait'], stop)
        if verdict is None:
            return None
        result = 'failed' if verdict == 'failed' else 'ok'
        if result == 'ok':
            set_phase('holding')
            self.log(f"충전 {spec['hold']:g}초")
            if stop.wait(spec['hold']):
                return None
        set_phase('removing')
        if not self._policy(spec['unplug'], stop, keep_config=True):
            return None
        return result

    def _confirm(self, seconds, stop):
        """'ok', 'failed', 신호가 없으면 'none'. 멈추면 None."""
        with self._lock:
            self._verdict = None
            self._got.clear()
            self._confirming = True
        try:
            deadline = self.clock() + seconds
            while True:
                remaining = deadline - self.clock()
                if remaining <= 0:
                    self.log(f'{seconds:g}초 동안 체결 신호가 없어 체결로 봅니다.')
                    return 'none'
                if self._got.wait(min(remaining, self.poll)):
                    return self._verdict
                if stop.is_set():
                    return None
        finally:
            with self._lock:
                self._confirming = False

    def _finish(self, spec, result, stop):
        """그리퍼를 확인하고 팔을 내린다. 쥐고 있으면 내리지 않고 need_human."""
        if spec.get('gripper_open_above') is None and spec.get('gripper_open_below') is None:
            self.log('그리퍼 기준값(gripper_open_above/below)이 없어 그리퍼를 확인하지 않습니다.')
        else:
            done = self._launch(self.commands.gripper(), stop, capture=True)
            if done is None:
                return None
            code, out = done
            value = _last_int(out)
            if code != 0 or value is None:
                self.log('그리퍼를 읽지 못했습니다. 팔을 내리지 않고 사람을 부릅니다.')
                return 'need_human'
            if not gripper_is_open(value, spec):
                self.log(f'그리퍼가 닫혀 있습니다(원값 {value}). 물건을 쥐고 있을 수 있어 팔을 내리지 않고 사람을 부릅니다.')
                return 'need_human'
            self.log(f'그리퍼 열림(원값 {value}).')
        done = self._launch(self.commands.park(), stop)
        if done is None:
            return None
        if done[0] != 0:
            self.log('팔을 쉬는 자세로 내리지 못했습니다. 사람을 부릅니다.')
            return 'need_human'
        self.log(f'끝: {result}')
        return result

    def _policy(self, spec, stop, keep_config=False):
        """정책 하나를 돌린다(또는 시연 하나를 재생한다). 끝나면 True, 멈추면 None. 비정상 종료는 예외.

        keep_config 면 팔이 버티는 자세에서 이어 시작한다: 연결할 때 모터 설정을 다시 쓰지 않아 힘이 풀리지 않는다.
        """
        if 'replay' in spec:
            what = f"재생 {spec['replay']} 의 {spec['episode']}번 시연"
            argv = self.commands.replay(spec['replay'], spec['episode'])
        else:
            what = f"정책 {spec['policy']} {spec['seconds']:g}초"
            argv = self.commands.rollout(spec['policy'], spec['seconds'])
        self.log(what)
        done = self._launch(argv, stop, extra_env={'OMX_KEEP_CONFIG': '1'} if keep_config else None)
        if done is None:
            return None
        if done[0] != 0:
            raise ExecutorError(f'{what} 이 비정상으로 끝났습니다(종료 코드 {done[0]}).')
        return True

    # ---- 프로세스
    def _launch(self, argv, stop, capture=False, extra_env=None):
        """명령을 따로 띄워 끝날 때까지 기다린다. (종료 코드, 출력) 또는 멈추면 None."""
        env = {**os.environ, 'OMX_PARK': '0', 'OMX_KEEP_CONFIG': '0', **(extra_env or {})}
        with self._lock:                      # 멈춘 뒤에는 새로 띄우지 않는다(stop() 과 같은 잠금)
            if stop.is_set():
                return None
            proc = subprocess.Popen(_DEFAULT_SIGINT + list(argv), env=env, start_new_session=True,
                                    stdout=subprocess.PIPE if capture else None, text=capture)
            self._proc = proc
        try:
            while proc.poll() is None:
                if stop.wait(self.poll):
                    return None               # 프로세스는 stop() 이 끝낸다
            out = proc.stdout.read() if capture else ''
            return proc.returncode, out
        finally:
            with self._lock:                  # 아직 살아 있으면(멈춘 경우) stop() 이 끝내도록 남겨 둔다
                if self._proc is proc and proc.poll() is not None:
                    self._proc = None

    @staticmethod
    def _kill(proc, sig):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            pass


def _last_int(text):
    for line in reversed((text or '').strip().splitlines()):
        try:
            return int(line.strip())
        except ValueError:
            continue
    return None

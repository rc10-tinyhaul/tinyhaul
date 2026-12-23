"""로봇팔 제어기. 적재소, 하역장, 충전소가 같은 프로그램을 자리만 바꿔 띄운다.

최종 프로젝트(tinyhaul)의 로봇팔 API 를 그대로 구현한다 (docs/trd.md 3.2절).
POST /<작업 종류> 로 작업을 시작하고, GET /state 로 상태를 묻고, POST /stop 으로 멈춘다.
POST /signal 은 충전의 체결 신호를 실행기에 넘긴다.

    omx-station --place load      적재소: /sort, /load (포트 8091)
    omx-station --place unload    하역장: /unload      (포트 8092)
    omx-station --place charge    충전소: /charge      (포트 8093)

실제로 팔을 움직이는 부분은 "실행기"로 따로 둔다.

    --executor fake               가짜 실행기(기본). 팔 없이 몇 초 뒤 정해진 결과
    --executor policy             정책 실행기(policy_executor.py). config/policies.yaml 의 정책을 돌린다. **팔이 움직입니다**
    --executor policy --dry-run   정책 실행기의 순서만 본다. 정책 대신 그 시간만큼 기다리고 팔을 움직이지 않는다
"""
import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .policy_executor import POLICIES_FILE, DryRunCommands, ExecutorError, PolicyExecutor, load_policies

# 자리마다 받는 작업 종류와 포트 (docs/trd.md 3.2절)
PLACES = {
    'load': (('sort', 'load'), 8091),
    'unload': (('unload',), 8092),
    'charge': (('charge',), 8093),
}

# 작업 중의 단계(/state 의 phase). docs/trd.md 3.2절.
#   inserting  집어서 꽂기 (꽂기 정책)       confirming  체결 신호를 기다림
#   holding    충전 (팔은 쥔 채 버팀)       removing    뽑아서 거치대에 놓기 (뽑기 정책)
# 임무 관리자는 holding 에 충전 중, 그 뒤 removing 에 충전 완료를 트럭에 표시한다.
# 단계가 정해지지 않은 작업은 phase 가 null 이다.
PHASES = {
    'charge': ('inserting', 'confirming', 'holding', 'removing'),
}


class FakeExecutor:
    """팔 없이 정해진 시간 뒤에 정해진 결과를 돌려준다. 시험과 뼈대 확인에 쓴다.

    단계(PHASES)가 있는 작업은 시간을 단계 수로 나눠 차례로 알린다.
    """

    def __init__(self, seconds=2.0, result='ok'):
        self.seconds = seconds
        self.result = result

    def run(self, kind, request, stop_event, set_phase):
        """작업을 한 번 수행하고 'ok', 'failed', 'need_human' 중 하나를 돌려준다.

        단계가 바뀔 때마다 set_phase(단계) 를 부른다.
        stop_event 가 켜지면 바로 멈추고 None 을 돌려준다.
        """
        phases = PHASES.get(kind) or (None,)
        for phase in phases:
            if phase:
                set_phase(phase)
            if stop_event.wait(self.seconds / len(phases)):
                return None
        return self.result

    def stop(self):
        """팔을 그 자리에 멈춘다."""


class Station:
    """요청을 받아 실행기를 한 번에 하나씩 돌리고 상태를 기억한다."""

    def __init__(self, executor, kinds=('load',)):
        self.executor = executor
        self.kinds = tuple(kinds)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._count = 0
        self.state = 'idle'
        self.job = None
        self.result = None
        self.clear = True
        self.phase = None

    def snapshot(self):
        with self._lock:
            return {'state': self.state, 'job': self.job, 'result': self.result, 'clear': self.clear,
                    'phase': self.phase}

    def start(self, kind, request):
        """작업을 시작한다. 이미 하는 중이면 None 을 돌려준다.

        실행기가 요청을 받을 수 없다고 하면(check 가 있는 실행기) ValueError. 팔은 움직이지 않고 상태도 그대로다.
        """
        check = getattr(self.executor, 'check', None)
        if check is not None:
            check(kind, request)
        with self._lock:
            if self.state == 'busy':
                return None
            self._count += 1
            job = f'j-{self._count}'
            self.state, self.job, self.result, self.clear, self.phase = 'busy', job, None, False, None
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, args=(job, kind, request), daemon=True)
            self._thread.start()
            return job

    def load(self, request):
        """싣기를 시작한다. 이미 하는 중이면 None 을 돌려준다."""
        return self.start('load', request)

    def _set_phase(self, job, phase):
        with self._lock:
            if self.job == job and self.state == 'busy':
                self.phase = phase

    def _run(self, job, kind, request):
        try:
            result = self.executor.run(kind, request, self._stop,
                                       lambda phase: self._set_phase(job, phase))
        except Exception as error:  # 실행기의 어떤 오류든 상태로 알리고, 사람이 보게 한다
            print(f'[제어기] {kind} {job} 오류: {error}', flush=True)
            result = 'error'
        with self._lock:
            if self.job != job:
                return
            if result is None:                      # /stop 으로 멈춤. 팔이 어디 있는지 모른다(phase 는 멈춘 단계로 남김)
                self.state, self.result, self.clear = 'stopped', 'need_human', False
            elif result == 'error':
                self.state, self.result, self.clear = 'error', 'need_human', False
            else:
                self.state, self.result, self.phase = 'idle', result, None
                self.clear = result != 'need_human'

    def signal(self, body):
        """체결 신호를 실행기에 넘긴다. 실행기가 기다리는 중이라 받았으면 True.

        본문이 틀리면 ValueError. 신호를 받지 않는 실행기(가짜)는 늘 False.
        """
        handler = getattr(self.executor, 'signal', None)
        if handler is None:
            if not isinstance(body, dict) or body.get('plug') not in ('ok', 'failed'):
                raise ValueError('본문은 {"plug": "ok"} 또는 {"plug": "failed"} 입니다.')
            return False
        return bool(handler(body))

    def stop(self):
        self._stop.set()
        self.executor.stop()
        thread = self._thread
        if thread:
            thread.join(timeout=2.0)
        with self._lock:
            if self.state != 'error':               # 멈춘 뒤에는 사람이 확인하고 다시 요청한다
                self.state = 'stopped'
            return {'state': self.state}

    def wait(self, timeout=10.0):
        """작업이 끝날 때까지 기다린다 (시험용)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.snapshot()['state'] != 'busy':
                return True
            time.sleep(0.01)
        return False


def make_handler(station):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body):
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            length = int(self.headers.get('Content-Length') or 0)
            if not length:
                return {}
            try:
                return json.loads(self.rfile.read(length))
            except ValueError:
                return None

        def do_GET(self):
            if self.path == '/state':
                self._send(200, station.snapshot())
            else:
                self._send(404, {'error': 'not found'})

        def do_POST(self):
            kind = self.path.lstrip('/')
            if kind in station.kinds:
                request = self._body()
                if request is None:
                    self._send(400, {'error': 'bad json'})
                    return
                try:
                    job = station.start(kind, request)
                except ValueError as error:
                    self._send(400, {'error': str(error)})
                    return
                if job is None:
                    self._send(409, {'error': 'busy', **station.snapshot()})
                else:
                    self._send(200, {'job': job})
            elif self.path == '/stop':
                self._send(200, station.stop())
            elif self.path == '/signal':
                try:
                    accepted = station.signal(self._body())
                except ValueError as error:
                    self._send(400, {'error': str(error)})
                    return
                self._send(200, {'accepted': accepted, 'phase': station.snapshot()['phase']})
            else:
                self._send(404, {'error': 'not found'})

        def log_message(self, *args):
            pass

    return Handler


def serve(station, host='0.0.0.0', port=8091):
    return ThreadingHTTPServer((host, port), make_handler(station))


def main(argv=None):
    parser = argparse.ArgumentParser(description='로봇팔 제어기')
    parser.add_argument('--place', choices=sorted(PLACES), default='load',
                        help='자리. 받는 작업 종류와 기본 포트가 정해진다 (load 8091, unload 8092, charge 8093)')
    parser.add_argument('--port', type=int, help='포트. 비우면 자리의 기본 포트')
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--executor', choices=['fake', 'policy'], default='fake',
                        help='팔을 움직이는 방식. fake: 팔 없이 몇 초 뒤 정해진 결과. '
                             'policy: --policies 의 정책을 돌림(팔이 움직입니다)')
    parser.add_argument('--fake-seconds', type=float, default=2.0)
    parser.add_argument('--fake-result', choices=['ok', 'failed', 'need_human'], default='ok')
    parser.add_argument('--policies', default=POLICIES_FILE, help='정책 실행기의 설정 (기본 config/policies.yaml)')
    parser.add_argument('--dry-run', action='store_true',
                        help='정책 실행기의 순서만 봄. 정책 대신 그 시간만큼 기다리고 팔을 움직이지 않음')
    args = parser.parse_args(argv)
    kinds, port = PLACES[args.place]
    port = args.port or port
    if args.executor == 'policy':
        try:
            policies = load_policies(args.policies)
        except (OSError, ExecutorError) as error:
            parser.error(str(error))
        missing = [kind for kind in kinds if kind not in policies]
        if missing:
            print(f"{args.policies} 에 {', '.join(missing)} 가 없습니다. 그 요청은 error 로 끝납니다.", flush=True)
        # 순서만 볼 때는 그리퍼를 늘 열림으로 낸다(기준값보다 하나 크게 또는 작게)
        commands = None
        if args.dry_run:
            spec = policies.get(kinds[0], {})
            above, below = spec.get('gripper_open_above'), spec.get('gripper_open_below')
            commands = DryRunCommands(above + 1 if above is not None else (below - 1 if below is not None else 0))
        executor = PolicyExecutor(policies, commands)
    else:
        executor = FakeExecutor(args.fake_seconds, args.fake_result)
    station = Station(executor, kinds)
    server = serve(station, args.host, port)
    print(f"로봇팔 제어기 ({args.place}): http://{args.host}:{port} "
          f"/{', /'.join(kinds)} (실행기 {args.executor}{' dry-run' if args.dry_run else ''})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        station.stop()
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

"""시험에 쓰는 가짜 팔과 가짜 시계."""

from tinyhaul_mission.arm_client import ArmError

CHARGE_PHASES = ('inserting', 'confirming', 'holding', 'removing')


class Clock:
    """sleep 하면 시간만 흐르는 시계. 시험이 기다리지 않는다."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += max(seconds, 0.01)


class FakeArm:
    """로봇팔 제어기 흉내. state() 를 부를 때마다 단계가 하나씩 넘어간다.

    result   끝난 뒤의 결과 (ok, failed, need_human). None 이면 끝나지 않는다
    clear    끝난 뒤의 clear. None 이면 제어기 규칙대로 (need_human 이 아니면 True)
    code     /<kind> 요청의 HTTP 코드 (200, 409, 500)
    refuse   요청할 때 연결 거절 (reached=False) / 'unknown' 이면 닿았는지 모름
    """

    def __init__(self, result='ok', clear=None, code=200, refuse=None, phases=CHARGE_PHASES):
        self.result, self.clear, self.code, self.refuse = result, clear, code, refuse
        self.phases = list(phases)
        self.requests, self.stops, self.reads = [], 0, 0
        self.job = None
        self.on_request = None

    def request(self, kind, body):
        if self.refuse:
            raise ArmError('연결 안 됨', reached=self.refuse != 'refused')
        self.requests.append((kind, body))
        if self.on_request:
            self.on_request()
        if self.code != 200:
            return self.code, {'error': 'busy' if self.code == 409 else 'boom'}
        self.job = f'j-{len(self.requests)}'
        return 200, {'job': self.job}

    def state(self):
        self.reads += 1
        if self.stops:
            return {'state': 'stopped', 'job': self.job, 'result': 'need_human', 'clear': False,
                    'phase': None}
        if self.reads <= len(self.phases) or self.result is None:
            phase = self.phases[min(self.reads, len(self.phases)) - 1] if self.phases else None
            return {'state': 'busy', 'job': self.job, 'result': None, 'clear': False, 'phase': phase}
        clear = self.result != 'need_human' if self.clear is None else self.clear
        return {'state': 'idle', 'job': self.job, 'result': self.result, 'clear': clear, 'phase': None}

    def stop(self):
        self.stops += 1
        return {'state': 'stopped'}


class Yard:
    """노드 없이 트럭 상태와 자리 점유를 들고 있는 것. node.py 가 하는 일의 시험용 흉내다."""

    def __init__(self, names=('pinky1', 'pinky2')):
        self.trucks = {name: {'state': 'idle', 'place': None, 'mission': None} for name in names}
        self.changes = []

    def change(self, name, info):
        self.trucks[name] = info
        self.changes.append((name, dict(info)))

    def occupant(self, place, name):
        from tinyhaul_mission.truck import occupant
        return occupant(self.trucks, place, name)

    def claim(self, name, place):
        other = self.occupant(place, name)
        if other is None:
            self.trucks[name] = {**self.trucks[name], 'place': place}
        return other

    def states(self, name):
        return [info['state'] for who, info in self.changes if who == name]

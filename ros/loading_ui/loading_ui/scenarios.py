"""Scenarios: a fixed list of steps run one after another.

Steps (tuples):
    ('drive', pinky, linear m/s, angular rad/s, seconds)   then stops that Pinky
    ('trailer', pinky, attach: bool)
    ('arm', [j1..j5], seconds)                               waits the move time
    ('gripper', position)                                    0.0 closed .. 1.1 open
    ('wait', seconds)

Scenario contents are not decided yet; fill the steps below.
"""

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

SCENARIOS = {
    1: {'name': '시나리오 1', 'steps': []},
    2: {'name': '시나리오 2', 'steps': []},
    3: {'name': '시나리오 3', 'steps': []},
}


class ScenarioRunner(QObject):
    status = pyqtSignal(str)

    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next)
        self._steps, self._i, self._name = [], 0, ''
        self._after = None

    @property
    def running(self):
        return bool(self._steps) and self._i <= len(self._steps)

    def start(self, number):
        sc = SCENARIOS[number]
        if not sc['steps']:
            self.status.emit(f"{sc['name']}: 아직 단계가 정해지지 않았습니다 (scenarios.py)")
            return
        self.stop(quiet=True)
        self._steps, self._i, self._name = list(sc['steps']), 0, sc['name']
        self._next()

    def stop(self, quiet=False):
        was = self.running
        self._timer.stop()
        if self._after:
            self._after()
            self._after = None
        self._steps, self._i = [], 0
        if was and not quiet:
            self.status.emit(f'{self._name}: 멈춤')

    def _next(self):
        if self._after:
            self._after()
            self._after = None
        if self._i >= len(self._steps):
            self.status.emit(f'{self._name}: 끝')
            self._steps, self._i = [], 0
            return
        step = self._steps[self._i]
        self._i += 1
        self.status.emit(f'{self._name}: {self._i}/{len(self._steps)} {step[0]}')
        kind, args = step[0], step[1:]
        wait = 0.0
        if kind == 'drive':
            name, lin, ang, wait = args
            self.backend.drive(name, lin, ang)
            self._after = lambda n=name: self.backend.drive(n, 0.0, 0.0)
        elif kind == 'trailer':
            self.backend.trailer(args[0], args[1])
            wait = 0.5
        elif kind == 'arm':
            self.backend.move_arm(args[0], args[1])
            wait = args[1]
        elif kind == 'gripper':
            self.backend.set_gripper(args[0])
            wait = 1.0
        elif kind == 'wait':
            wait = args[0]
        else:
            self.status.emit(f'{self._name}: 모르는 단계 {kind}')
            self.stop(quiet=True)
            return
        self._timer.start(int(wait * 1000))

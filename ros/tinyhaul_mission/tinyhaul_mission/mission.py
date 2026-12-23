"""임무와 임무 목록 (기술 요구사항 3.1절, 기능명세 ORD-1·2). ROS 를 쓰지 않는다.

주문 하나는 화물 수만큼의 임무로 나뉜다. 임무는 화물 하나를 창고 칸 하나로 보내는 일이다.
화물 종류와 창고 칸은 주문할 때 정하지 않아도 된다. 비워 두면 적재소 제어기가 실은 화물에 대해
알려 준 값으로 채운다(fill).

    queued -> to_load -> loading -> hauling -> docking -> (unloading) -> done
                  \\________ 어느 단계에서든 ________/-> need_human -> (사람이 확인) 그 단계부터 다시
                                                                   \\-> (취소) failed

    queued      트럭을 기다림
    to_load     적재소로 가는 중
    loading     적재소 팔이 싣는 중
    hauling     하역장 도크 앞으로 가는 중
    docking     도크에 붙이는 중
    unloading   하역장 팔이 내리는 중. 하차를 쓰지 않는 구성에서는 건너뛴다 (UNL-5)
    done        끝
    failed      사람이 취소함
    need_human  사람이 봐야 함. stage 에 멈춘 단계가 남는다
"""

import threading
import time
from dataclasses import asdict, dataclass

STAGES = ('to_load', 'loading', 'hauling', 'docking', 'unloading')
STATES = ('queued',) + STAGES + ('done', 'failed', 'need_human')
OPEN = ('queued',) + STAGES + ('need_human',)        # 아직 끝나지 않은 상태
MAX_COUNT = 10                                       # 한 주문의 화물 수. 잘못 누른 큰 수를 막는다


class OrderError(ValueError):
    """받을 수 없는 주문이나 취소."""


@dataclass
class Mission:
    id: str
    order: str               # 이 임무를 만든 주문 번호
    seq: int = 1             # 그 주문의 화물 가운데 몇 번째인지 (1부터)
    count: int = 1           # 그 주문의 화물 수
    item: str = None         # 화물 종류. 정해지기 전에는 None
    slot: int = None         # 그 종류의 종류별 칸 번호
    to: str = None           # 창고 칸. 정해지기 전에는 None
    truck: str = None        # 배정된 트럭. 배정 전에는 None
    state: str = 'queued'
    stage: str = None        # need_human 일 때 멈춘 단계 (STAGES)
    attempts: int = 0        # 지금 단계에서 다시 시도한 횟수
    note: str = ''
    created: float = 0.0     # 주문한 시각 (time.time)
    started: float = None    # 트럭에 배정된 시각
    finished: float = None   # done, failed 가 된 시각


class Board:
    """임무 목록. 여러 스레드(명령, 배차, 트럭마다의 일)가 함께 쓴다.

    items      화물 종류 -> 종류별 칸 번호
    bins       창고 칸 이름들
    on_change  임무가 바뀔 때마다 부름 (인자 없음)
    """

    def __init__(self, items, bins, on_change=None, now=time.time, default_bins=()):
        self.items, self.bins = dict(items), tuple(bins)
        if isinstance(default_bins, str):                  # 설정에 목록 대신 이름 하나를 적은 경우
            default_bins = (default_bins,)
        self.default_bins = tuple(default_bins or ())      # 창고 칸을 모르는 임무를 보낼 칸. 차례로 돌아가며 쓴다
        unknown = [b for b in self.default_bins if b not in self.bins]
        if unknown:
            raise ValueError(f'default_bins 에 모르는 창고 칸이 있습니다: {", ".join(map(str, unknown))} ({", ".join(self.bins)})')
        self._defaults = 0
        self.on_change = on_change or (lambda: None)
        self.now = now
        self.missions = []
        self._orders = 0
        self._lock = threading.Lock()

    # ---- 주문
    def order(self, count=1, item=None, to=None):
        """주문을 임무 count 개로 나눠 목록에 넣고, 만든 임무들을 돌려준다.

        item 과 to 는 비워도 된다. 비우면 실은 뒤에 fill() 로 채운다.
        """
        if item is not None and item not in self.items:
            raise OrderError(f'모르는 화물 종류입니다: {item} ({", ".join(self.items)})')
        if to is not None and to not in self.bins:
            raise OrderError(f'모르는 창고 칸입니다: {to} ({", ".join(self.bins)})')
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_COUNT:
            raise OrderError(f'개수는 1~{MAX_COUNT} 입니다: {count}')
        with self._lock:
            self._orders += 1
            made = [Mission(id=f'm-{len(self.missions) + i + 1:04d}', order=f'o-{self._orders:04d}',
                            seq=i + 1, count=count,
                            item=item, slot=self.items.get(item), to=to, created=self.now())
                    for i in range(count)]
            self.missions.extend(made)
        self.on_change()
        return made

    def cancel(self, mission_id):
        """기다리는 임무나 사람을 기다리는 임무를 취소한다(failed). 진행 중인 임무는 취소하지 못한다."""
        with self._lock:
            mission = self._find(mission_id)
            if mission is None:
                raise OrderError(f'모르는 임무입니다: {mission_id}')
            if mission.state not in ('queued', 'need_human'):
                raise OrderError(f'{mission_id} 은 {mission.state} 상태라 취소할 수 없습니다 '
                                 '(기다리는 임무나 사람을 기다리는 임무만)')
            mission.state, mission.stage, mission.finished = 'failed', None, self.now()
            mission.note = '사람이 취소함' + (f' ({mission.note})' if mission.note else '')
        self.on_change()
        return mission

    # ---- 배차
    def take(self, truck):
        """가장 먼저 주문한 기다리는 임무를 truck 에 배정해 돌려준다. 없으면 None."""
        with self._lock:
            mission = next((m for m in self.missions if m.state == 'queued'), None)
            if mission is None:
                return None
            mission.truck, mission.state, mission.started = truck, STAGES[0], self.now()
        self.on_change()
        return mission

    def waiting(self):
        """기다리는 임무가 있는가."""
        with self._lock:
            return any(m.state == 'queued' for m in self.missions)

    def of(self, truck):
        """truck 이 맡은, 끝나지 않은 임무. 없으면 None."""
        with self._lock:
            return next((m for m in self.missions
                         if m.truck == truck and m.state in OPEN and m.state != 'queued'), None)

    # ---- 진행
    def update(self, mission, **values):
        with self._lock:
            for key, value in values.items():
                setattr(mission, key, value)
            if mission.state in ('done', 'failed') and mission.finished is None:
                mission.finished = self.now()
        self.on_change()

    def fill(self, mission, item=None, to=None):
        """적재소가 알려 준 화물 종류와 창고 칸을 임무에 채운다. 모르는 값은 버리고 그 이유를 돌려준다."""
        values, ignored = {}, []
        if item is not None:
            if item in self.items:
                values.update(item=item, slot=self.items[item])
            else:
                ignored.append(f'화물 종류 {item}')
        if to is not None:
            if to in self.bins:
                values['to'] = to
            else:
                ignored.append(f'창고 칸 {to}')
        if values:
            self.update(mission, **values)
        return f"적재소가 알려 준 값을 모릅니다: {', '.join(ignored)}" if ignored else ''

    def settle(self, mission):
        """창고 칸이 아직 없는 임무에 기본 칸(default_bins)을 차례로 돌아가며 채운다. 채운 칸을 돌려준다.

        주문이나 적재소가 칸을 정했으면 건드리지 않는다. 기본 칸이 없으면 비워 둔다. 둘 다 None 을 돌려준다.
        """
        with self._lock:
            if mission.to is not None or not self.default_bins:
                return None
            mission.to = self.default_bins[self._defaults % len(self.default_bins)]
            self._defaults += 1
            to = mission.to
        self.on_change()
        return to

    def resume(self, mission, skip=False):
        """사람이 확인함. 멈춘 단계부터 다시 한다. skip 이면 그 단계를 된 것으로 보고 다음 단계부터.

        다음 단계의 이름을 돌려준다. 마지막 단계를 건너뛰면 'done'.
        """
        with self._lock:
            if mission.state != 'need_human' or mission.stage not in STAGES:
                return mission.state
            index = STAGES.index(mission.stage) + (1 if skip else 0)
            mission.state = STAGES[index] if index < len(STAGES) else 'done'
            mission.stage, mission.note = None, '사람이 넘김' if skip else ''
            mission.attempts += 0 if skip else 1
            if mission.state == 'done':
                mission.finished = self.now()
            state = mission.state
        self.on_change()
        return state

    def snapshot(self, last=50):
        """/mission/state 에 싣는 목록. 끝나지 않은 것 모두와 끝난 것 가운데 최근 것까지 last 개."""
        with self._lock:
            keep = [m for m in self.missions if m.state in OPEN]
            closed = [m for m in self.missions if m.state not in OPEN]
            keep += closed[-max(last - len(keep), 0):] if last > len(keep) else []
            return [asdict(m) for m in sorted(keep, key=lambda m: m.id)]

    def _find(self, mission_id):
        return next((m for m in self.missions if m.id == mission_id), None)

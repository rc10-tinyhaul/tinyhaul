"""트럭에게 시키는 일의 틀과 가짜 트럭, 기지 배치를 읽는 도우미. ROS 를 쓰지 않는다.

Nav2 로 움직이는 트럭은 ros_truck.py 에 있다. 둘은 같은 메서드를 가진다.
"""

import math
import threading

import yaml

# 트럭 화면과 불로 보이는 표시 (기능명세 CHG-2). 실물에서 어떻게 보일지는 ros_truck.py 에 있다
DISPLAYS = ('off', 'charging', 'charged', 'need_human')


class Truck:
    """임무 관리자가 트럭에게 시키는 일."""

    def ready(self, name):
        """트럭을 보낼 수 있는가. 아니면 임무 관리자가 일을 시작하지 않고 명령을 거절한다. 바로 답한다."""
        raise NotImplementedError

    def go(self, name, place, cancel=None):
        """자리(base.yaml 의 places)로 보내고 도착하거나 실패할 때까지 기다린다. (성공, 이유) 를 돌려준다."""
        raise NotImplementedError

    def dock(self, name, place, cancel=None):
        """자리에 후진으로 붙인다(하역장 도크, 차고). go 와 같은 값을 돌려준다.

        후진 접안이 만들어지기 전에는 go 로 대신한다. 접안을 만드는 쪽이 이 메서드를 채운다.
        """
        return self.go(name, place, cancel)

    def park(self, name, place, cancel=None):
        """차고 칸에 후진으로 넣고 반듯하게 세운다. 따로 만들지 않으면 dock 과 같다."""
        return self.dock(name, place, cancel)

    def stopped(self, name, place):
        """트럭이 그 자리의 정차 구역 안에 멈춰 있는가."""
        raise NotImplementedError

    def release(self, name):
        """출발을 허용한다. 팔이 물러났다고 확인된 뒤에만 부른다(기술 요구사항 3.3절)."""
        raise NotImplementedError

    def show(self, name, display):
        """트럭에 상태를 표시한다. display 는 DISPLAYS 중 하나."""
        raise NotImplementedError

    def halt(self):
        """모든 트럭을 그 자리에 세운다(전체 정지)."""
        raise NotImplementedError


class FakeTruck(Truck):
    """로봇 없이 쓰는 트럭.

    auto=True  보내면 바로 그 자리에 선 것으로 한다 (시험)
    auto=False 사람이 mark_stopped() 로 "섰음"을 알려야 선 것으로 한다
    """

    def __init__(self, auto=True, log=None):
        self.auto = auto
        self.log = log or (lambda text: None)
        self.where = {}           # 트럭 -> 선 자리
        self.displays = {}        # 트럭 -> 마지막 표시
        self.events = []          # (트럭, 일, 값) 순서 기록. 시험이 순서를 확인한다
        self.not_ready = set()    # 준비되지 않은 것으로 할 트럭 (시험)
        self._lock = threading.Lock()

    def ready(self, name):
        return name not in self.not_ready

    def go(self, name, place, cancel=None):
        with self._lock:
            self.events.append((name, 'go', place))
            self.where.pop(name, None)
            if self.auto:
                self.where[name] = place
        return True, ''

    def mark_stopped(self, name, place):
        with self._lock:
            self.events.append((name, 'mark_stopped', place))
            self.where[name] = place

    def stopped(self, name, place):
        with self._lock:
            return self.where.get(name) == place

    def release(self, name):
        with self._lock:
            self.events.append((name, 'release', None))
            self.where.pop(name, None)
        self.log(f'{name}: 출발 허용')

    def show(self, name, display):
        with self._lock:
            self.events.append((name, 'show', display))
            self.displays[name] = display
        self.log(f'{name}: 표시 {display}')

    def halt(self):
        with self._lock:
            self.events.append((None, 'halt', None))


# ---- 자리 점유
def occupant(trucks, place, name):
    """name 이 아닌 트럭 중 place 를 쓰고 있는 트럭의 이름. 없으면 None.

    trucks 는 트럭 이름 -> 상태(info). info 의 place 는 그 트럭이 서 있거나 가고 있는 자리다.
    다른 곳으로 이동을 시작하면(place 가 바뀜) 자리가 풀린다. 사람을 기다리는 트럭(need_human)과
    일을 마치고 그대로 서 있는 트럭도 자리를 차지한다. 자리에는 한 번에 한 대만 보낸다(기능명세 DSP-3).
    """
    if place is None:
        return None
    for other, info in trucks.items():
        if other != name and info.get('place') == place:
            return other
    return None


# ---- 기지 배치 (ros/loading_sim/config/base.yaml)
def load_base(path):
    with open(path) as f:
        return yaml.safe_load(f)


def place_pose(base, place):
    """places 의 [x mm, y mm, 방향 도] -> (x m, y m, 방향 rad)."""
    x, y, yaw = base['places'][place]
    return x / 1000.0, y / 1000.0, math.radians(yaw)


def zone_box(base, station):
    """stations.<station>.zone {x: [a, b], y: [c, d]} mm -> (x 최소, x 최대, y 최소, y 최대) m."""
    zone = base['stations'][station]['zone']
    return (zone['x'][0] / 1000.0, zone['x'][1] / 1000.0, zone['y'][0] / 1000.0, zone['y'][1] / 1000.0)


def near(pose, target, distance, yaw_tolerance=None):
    """pose (x, y, 방향) 가 target 에서 distance(m) 안이고, 방향이 yaw_tolerance(rad) 안인가."""
    if math.hypot(pose[0] - target[0], pose[1] - target[1]) > distance:
        return False
    if yaw_tolerance is None:
        return True
    diff = math.atan2(math.sin(pose[2] - target[2]), math.cos(pose[2] - target[2]))
    return abs(diff) <= yaw_tolerance


def in_zone(pose, box, yaw=None, yaw_tolerance=None):
    """pose (x, y, 방향) 가 상자 안이고, yaw 가 주어지면 그 방향에서 yaw_tolerance(rad) 안인가."""
    x, y, heading = pose
    if not (box[0] <= x <= box[1] and box[2] <= y <= box[3]):
        return False
    if yaw is None or yaw_tolerance is None:
        return True
    diff = math.atan2(math.sin(heading - yaw), math.cos(heading - yaw))
    return abs(diff) <= yaw_tolerance

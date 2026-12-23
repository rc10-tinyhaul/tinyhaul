"""정해진 길을 만들고 따라간다. ROS 를 쓰지 않는다.

기지의 도로는 한 방향으로 도는 고리 하나와 가운데 도로다(base.yaml 의 roads). 길을 찾지 않고
도로 중심선을 이어 경로를 만든다. 장애물을 피하지 않는다: 자리와 대기선으로 트럭 사이를 띄우는 것은
배차(dispatch.py)의 일이고, 사람 앞에서 서는 것은 속도 명령을 막는 쪽의 일이다.

    plan(base, pose, place)        지금 자세에서 자리까지 앞으로 가는 경로
    Follower(path).step(pose)      한 번의 속도 명령 (pure pursuit)
    plan_back(base, pose, trailer, place)   자리에 뒤로 붙이는 경로 (도크, 차고). 트레일러 바퀴 축이 지나갈 선
    Backer(path, ...).step(pose, trailer)   트레일러를 앞세워 뒤로 가는 속도 명령
    trail(before, trailer, after, ...)      트럭이 움직인 만큼 트레일러의 방향을 따라 계산

단위는 m, rad. 경로는 (x, y) 점의 목록이다.
"""

import math

from .truck import place_pose

RADIUS = 0.15        # [가정] 모퉁이를 도는 반지름. 도로 폭 320 mm 안에서 트럭(폭 130 mm)이 도는 값
STEP = 0.01          # 경로 점 사이의 거리
ON_ROAD = 0.08       # 중심선에서 이 안이고 방향이 맞으면 도로 위에 있는 것으로 본다
ARRIVED = 0.03       # 이미 자리에 있는 것으로 보는 거리
JOIN_ROOM = RADIUS   # 도로에 올라선 곳에서 구간 끝(다음 모퉁이)까지 남겨야 하는 거리. 모자라면 다음으로 가까운 도로에 올라선다
PAST = 0.25          # 도로 끝을 곧장 지나친 자리로 봐 주는 거리 (후진을 시작하는 자리)
JOIN = 1.3           # 도로 밖에서 올라설 때 옆 거리의 몇 배를 나아가며 붙는가


def _unit(a, b):
    d = math.hypot(b[0] - a[0], b[1] - a[1])
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d), d


def _turn(a, b):
    """방향 a 에서 b 까지의 각 (-pi, pi]."""
    return math.atan2(math.sin(b - a), math.cos(b - a))


def network(base):
    """도로 중심선의 구간들 [(시작, 끝)]. 진행 방향대로: 서쪽 도로는 남으로, 남쪽·가운데 도로는 동으로,
    동쪽 도로는 북으로, 북쪽 도로는 서로."""
    r = base['roads']
    w, e = r['west']['x'] / 1000.0, r['east']['x'] / 1000.0
    s, m, n = r['south']['y'] / 1000.0, r['mid']['y'] / 1000.0, r['north']['y'] / 1000.0
    nw, wm, sw, se, em, ne = (w, n), (w, m), (w, s), (e, s), (e, m), (e, n)
    return [(nw, wm), (wm, sw), (sw, se), (se, em), (em, ne), (ne, nw), (wm, em)]


def _project(edge, point):
    """point 를 구간에 내린 발: (구간 위 거리, 구간까지의 거리, 구간 밖으로 늘인 직선 위 거리, 직선까지의 거리)."""
    (u, length) = _unit(*edge)
    dx, dy = point[0] - edge[0][0], point[1] - edge[0][1]
    raw = dx * u[0] + dy * u[1]
    s = min(max(raw, 0.0), length)
    foot = (edge[0][0] + u[0] * s, edge[0][1] + u[1] * s)
    return s, math.hypot(point[0] - foot[0], point[1] - foot[1]), raw, abs(dx * u[1] - dy * u[0])


def _at(edge, s):
    (u, _) = _unit(*edge)
    return edge[0][0] + u[0] * s, edge[0][1] + u[1] * s


def _heading(edge):
    return math.atan2(edge[1][1] - edge[0][1], edge[1][0] - edge[0][0])


def _snap(net, pose, max_dist, max_yaw):
    """pose 가 놓인 구간과 그 위의 거리. 방향이 맞는 가장 가까운 구간. 없으면 None."""
    best = None
    for i, edge in enumerate(net):
        if abs(_turn(_heading(edge), pose[2])) > max_yaw:
            continue
        s, dist, _, _ = _project(edge, pose)
        if dist <= max_dist and (best is None or dist < best[2]):
            best = (i, s, dist)
    return best and best[:2]


def _past(net, pose):
    """도로 끝을 곧장 지나친 자리(모퉁이에서 꺾지 않고 더 나아간 곳): (구간, 그 자리). 아니면 None.

    후진을 시작하는 자리가 이렇다. 모퉁이를 돌고 나서 후진하면 트레일러가 꺾인 채라 들어가는 길이 그때그때 달라진다.
    """
    for i, edge in enumerate(net):
        (u, length) = _unit(*edge)
        _, _, raw, side = _project(edge, pose)
        if (abs(_turn(_heading(edge), pose[2])) <= math.radians(10) and side <= ON_ROAD
                and length < raw <= length + PAST):
            return i, (edge[0][0] + u[0] * raw, edge[0][1] + u[1] * raw)
    return None


def _join(net, pose):
    """도로 밖(차고, 도크)에서 도로에 올라설 곳: (구간, 거리).

    가까운 구간부터 본다. 발에서 옆 거리의 1.3 배만큼 앞으로 나간 곳에 올라서고, 그 곳이 구간을
    벗어나면 다음으로 가까운 구간을 본다(차고 B 는 북쪽 도로가 모자라 서쪽 도로로 돌아 올라선다).
    """
    found = []
    for i, edge in enumerate(net):
        if abs(_turn(_heading(edge), pose[2])) > math.radians(100):
            continue
        (_, length) = _unit(*edge)
        _, dist, raw, side = _project(edge, pose)
        s = raw + max(JOIN * side, 0.15)
        found.append((not 0.0 <= s <= length - JOIN_ROOM, dist, i, min(max(s, 0.0), length)))
    if not found:
        return None
    _, _, i, s = min(found)
    return i, s


def _walk(net, start, goal):
    """(구간, 거리) 에서 (구간, 거리) 까지 진행 방향으로 이은 꺾은선의 꼭짓점들."""
    (se, ss), (ge, gs) = start, goal
    if se == ge and gs >= ss - 1e-6:
        return [_at(net[se], ss), _at(net[ge], gs)]
    paths = [[se]]
    while paths:
        path = paths.pop(0)
        for i, edge in enumerate(net):
            if edge[0] != net[path[-1]][1] or i in path[1:]:
                continue
            if i == ge:
                return [_at(net[se], ss)] + [net[j][1] for j in path] + [_at(net[ge], gs)]
            paths.append(path + [i])
    return None


def _fillet(points, radius):
    """꺾은선의 꼭짓점을 원호로 둥글린 선."""
    points = [p for k, p in enumerate(points) if k == 0 or math.dist(p, points[k - 1]) > 1e-6]
    # 곧게 이어지는 꼭짓점(가운데 도로가 갈라지는 곳)은 뺀다. 남겨 두면 그 구간을 모퉁이 둘이 나눠 쓴 것으로 봐
    # 반지름이 줄어든다
    points = [p for k, p in enumerate(points) if k in (0, len(points) - 1) or abs(_turn(
        math.atan2(p[1] - points[k - 1][1], p[0] - points[k - 1][0]),
        math.atan2(points[k + 1][1] - p[1], points[k + 1][0] - p[0]))) > 1e-3]
    if len(points) < 3:
        return points
    out = [points[0]]
    last = len(points) - 2
    for k in range(1, len(points) - 1):
        a, b, c = points[k - 1], points[k], points[k + 1]
        (u, before), (v, after) = _unit(a, b), _unit(b, c)
        angle = _turn(math.atan2(u[1], u[0]), math.atan2(v[1], v[0]))
        if abs(angle) < 1e-3:
            continue
        # 양쪽 구간을 이웃 모퉁이와 나눠 쓴다 (경로의 처음과 끝 구간은 혼자 쓴다)
        room = min(before if k == 1 else before / 2, after if k == last else after / 2)
        tangent = min(radius * math.tan(abs(angle) / 2), room)
        r = tangent / math.tan(abs(angle) / 2)
        side = 1.0 if angle > 0 else -1.0
        centre = (b[0] - u[0] * tangent - u[1] * r * side, b[1] - u[1] * tangent + u[0] * r * side)
        first = math.atan2(u[1], u[0]) - side * math.pi / 2
        count = max(2, int(abs(angle) * r / STEP))
        for n in range(count + 1):
            t = first + angle * n / count
            out.append((centre[0] + r * math.cos(t), centre[1] + r * math.sin(t)))
    out.append(points[-1])
    return out


def _curve(start, heading, end, end_heading):
    """두 자세를 잇는 곡선(3차 베지어). 방향은 그 점을 지나는 진행 방향이다."""
    h = 0.42 * math.dist(start, end)
    p1 = (start[0] + h * math.cos(heading), start[1] + h * math.sin(heading))
    p2 = (end[0] - h * math.cos(end_heading), end[1] - h * math.sin(end_heading))
    out = []
    for n in range(41):
        t = n / 40.0
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        out.append((a * start[0] + b * p1[0] + c * p2[0] + d * end[0],
                    a * start[1] + b * p1[1] + c * p2[1] + d * end[1]))
    return out


def _resample(points, step=STEP):
    """점 사이가 step 인 선으로 다시 찍는다. 끝점은 그대로 둔다."""
    points = [p for k, p in enumerate(points) if k == 0 or math.dist(p, points[k - 1]) > 1e-6]
    if len(points) < 2:
        return points
    out, carry = [points[0]], 0.0
    for a, b in zip(points, points[1:]):
        d = math.dist(a, b)
        s = step - carry
        while s <= d:
            out.append((a[0] + (b[0] - a[0]) * s / d, a[1] + (b[1] - a[1]) * s / d))
            s += step
        carry = d - (s - step)
    if math.dist(out[-1], points[-1]) > 1e-6:
        out.append(points[-1])
    return out


def plan(base, pose, place, radius=RADIUS):
    """pose (x, y, 방향) 에서 place 까지 앞으로 가는 경로. 이미 그 자리면 []. 만들 수 없으면 ValueError.

    place 는 도로 위의 자리여야 한다(도크와 차고 칸은 plan_back 으로 붙인다).
    """
    net = network(base)
    goal = place_pose(base, place)
    if math.dist(pose[:2], goal[:2]) <= ARRIVED:
        return []
    end = _snap(net, goal, ON_ROAD, math.radians(60))
    past = _past(net, goal) if end is None else None
    if past is not None:
        end = (past[0], _unit(*net[past[0]])[1])
    if end is None:
        raise ValueError(f'{place} 는 도로 위의 자리가 아닙니다')
    start = _snap(net, pose, ON_ROAD, math.radians(60))
    lead = []
    if start is None:
        start = _join(net, pose)
        if start is None:
            raise ValueError('올라설 도로를 찾지 못했습니다')
        lead = _curve(pose[:2], pose[2], _at(net[start[0]], start[1]), _heading(net[start[0]]))
    corners = _walk(net, start, end)
    if corners is None:
        raise ValueError(f'{place} 까지 이어지는 도로가 없습니다')
    return _resample(lead + _fillet(corners, radius) + ([past[1]] if past else []))


def rig(base):
    """트럭의 연결 치수 (Pinky 바퀴 축에서 연결 고리까지, 연결 고리에서 트레일러 바퀴 축까지) m."""
    truck = base['truck']
    return -truck['hitch'] / 1000.0, -truck['trailer']['axle'] / 1000.0


def axle(pose, trailer, hitch, length):
    """트레일러 바퀴 축의 가운데. trailer 는 트레일러가 보는 방향(곧게 섰을 때 트럭과 같다)."""
    return (pose[0] - hitch * math.cos(pose[2]) - length * math.cos(trailer),
            pose[1] - hitch * math.sin(pose[2]) - length * math.sin(trailer))


def trail(before, trailer, after, hitch, length):
    """트럭이 before 에서 after 로 조금 움직였을 때 트레일러가 보는 방향.

    트레일러 바퀴는 옆으로 미끄러지지 않으므로 바퀴 축은 제자리에서 새 연결 고리 쪽을 본다.
    꺾인 각도를 재는 장치가 없어 트럭이 움직인 것으로 따라 계산한다. 앞으로 갈 때는 처음 값이 틀려도
    참값으로 모이고, 뒤로 갈 때는 틀린 만큼 커진다(뒤로 가는 거리가 짧아야 한다).
    """
    centre = axle(before, trailer, hitch, length)
    hx, hy = after[0] - hitch * math.cos(after[2]), after[1] - hitch * math.sin(after[2])
    return math.atan2(hy - centre[1], hx - centre[0])


def plan_back(base, pose, trailer, place, run_out=None):
    """place 에 뒤로 붙이는 경로. 트럭이 아니라 트레일러 바퀴 축이 지나갈 선이다(뒤로 갈 때는 트레일러가 앞장선다).

    끝의 run_out 은 곧게 들어가 트럭과 트레일러가 펴지는 구간이다. 주지 않으면 거리의 0.35 배(0.3 m 까지).
    """
    hitch, length = rig(base)
    goal = place_pose(base, place)
    if math.dist(pose[:2], goal[:2]) <= ARRIVED:
        return []
    start = axle(pose, trailer, hitch, length)
    end = axle(goal, goal[2], hitch, length)
    if run_out is None:
        run_out = min(0.3, 0.35 * math.dist(start, end))
    back = goal[2] + math.pi                         # 끝에서 뒤로 가는 방향
    near = (end[0] - run_out * math.cos(back), end[1] - run_out * math.sin(back))
    return _resample(_curve(start, trailer + math.pi, near, back) + [end])


class Backer:
    """트레일러를 앞세워 뒤로 가는 속도 명령을 낸다.

    step(pose, trailer) -> (앞 속도 m/s, 도는 속도 rad/s, 끝났는가, 실패 이유).
    트레일러 바퀴 축이 경로를 따라가게 꺾인 각도의 목표를 정하고(pure pursuit), 트럭을 돌려 그 각도를 맞춘다.
    뒤로 밀면 꺾인 각도는 저절로 커지므로(접힘) 그만큼을 늘 되돌린다. 값은 [가정].
    """

    def __init__(self, path, hitch, length, speed=0.06, lookahead=0.12, gain=20.0, bend=math.radians(50),
                 fold=math.radians(70), turn=0.7, creep=0.02, stop=0.008, off=0.12):
        self.path, self.hitch, self.length = path, hitch, length
        self.speed, self.lookahead, self.gain, self.bend, self.fold = speed, lookahead, gain, bend, fold
        self.turn, self.creep, self.stop, self.off = turn, creep, stop, off
        self.index = 0
        self.distance = [0.0]
        for a, b in zip(path, path[1:]):
            self.distance.append(self.distance[-1] + math.dist(a, b))

    @property
    def remaining(self):
        return self.distance[-1] - self.distance[self.index] if self.path else 0.0

    def ahead(self):
        return self.path[self.index:]

    def _target(self):
        want = self.distance[self.index] + self.lookahead
        for k in range(self.index, len(self.path)):
            if self.distance[k] >= want:
                return self.path[k]
        (u, _) = _unit(self.path[-2], self.path[-1])
        over = want - self.distance[-1]
        return self.path[-1][0] + u[0] * over, self.path[-1][1] + u[1] * over

    def step(self, pose, trailer):
        if len(self.path) < 2:
            return 0.0, 0.0, True, ''
        x, y = axle(pose, trailer, self.hitch, self.length)
        window = range(self.index, min(len(self.path), self.index + 8))
        self.index = min(window, key=lambda k: math.hypot(self.path[k][0] - x, self.path[k][1] - y))
        if math.dist(self.path[self.index], (x, y)) > self.off:
            return 0.0, 0.0, False, '트레일러가 경로에서 벗어났습니다'
        (u, _) = _unit(self.path[-2], self.path[-1])
        short = (self.path[-1][0] - x) * u[0] + (self.path[-1][1] - y) * u[1]
        # 끝 점까지 남은 거리는 길을 따라 잰다. 옆으로 조금 비켜 들어오면 가장 가까운 점이 끝 점이 되지 않아
        # 남은 거리가 줄지 않고, 그대로 두면 끝을 지나서도 계속 민다 (도크에서는 팔까지 밀고 들어간다)
        if self.remaining <= self.stop or short <= self.stop:
            return 0.0, 0.0, True, ''
        angle = _turn(trailer, pose[2])                  # 꺾인 각도: 트럭 방향 - 트레일러 방향
        if abs(angle) > self.fold:
            return 0.0, 0.0, False, '트레일러가 접혔습니다'
        tx, ty = self._target()
        alpha = _turn(trailer + math.pi, math.atan2(ty - y, tx - x))
        bend = 2.0 * math.sin(alpha) / max(math.hypot(tx - x, ty - y), 1e-3)   # 트레일러가 그릴 곡률
        want = 0.0
        for _ in range(4):                               # 그 곡률로 돌 때의 꺾인 각도
            want = -math.asin(max(-1.0, min(1.0, bend * (self.length + self.hitch * math.cos(want)))))
        want = max(-self.bend, min(self.bend, want))
        speed = min(self.speed, max(self.creep, self.remaining))
        ratio = self.hitch / self.length
        spin = speed * (self.gain * (want - angle) - math.sin(angle) / self.length) / (1.0 + ratio * math.cos(angle))
        if abs(spin) > self.turn:
            speed *= self.turn / abs(spin)
            spin = math.copysign(self.turn, spin)
        return -speed, spin, False, ''


class Follower:
    """경로를 따라가는 속도 명령을 낸다 (pure pursuit).

    step(pose) -> (앞 속도 m/s, 도는 속도 rad/s, 끝났는가, 실패 이유). 끝나거나 실패하면 속도는 0 이다.
    앞으로만 간다(뒤로 가는 것은 Backer). 값은 Pinky 를 시뮬레이션에서 굴려 본 것이고 실물에서는 다시 잡는다 [가정].
    """

    def __init__(self, path, speed=0.12, lookahead=0.10, turn=1.5, creep=0.03,
                 stop=0.008, off=0.15):
        self.path = path
        self.speed, self.lookahead, self.turn, self.creep = speed, lookahead, turn, creep
        self.stop, self.off = stop, off
        self.index = 0                      # 지나온 곳. 앞으로만 찾아 겹치는 길에서 되돌아가지 않는다
        self.length = [0.0]
        for a, b in zip(path, path[1:]):
            self.length.append(self.length[-1] + math.dist(a, b))

    @property
    def remaining(self):
        return self.length[-1] - self.length[self.index] if self.path else 0.0

    def ahead(self):
        """아직 가지 않은 경로 (관제 화면에 그린다)."""
        return self.path[self.index:]

    def _target(self):
        want = self.length[self.index] + self.lookahead
        for k in range(self.index, len(self.path)):
            if self.length[k] >= want:
                return self.path[k]
        if len(self.path) < 2:
            return self.path[-1]
        (u, _) = _unit(self.path[-2], self.path[-1])          # 끝을 지나서는 끝의 방향으로 곧게
        over = want - self.length[-1]
        return self.path[-1][0] + u[0] * over, self.path[-1][1] + u[1] * over

    def step(self, pose):
        if len(self.path) < 2:
            return 0.0, 0.0, True, ''
        x, y, yaw = pose
        window = range(self.index, min(len(self.path), self.index + 40))
        self.index = min(window, key=lambda k: math.hypot(self.path[k][0] - x, self.path[k][1] - y))
        if math.dist(self.path[self.index], (x, y)) > self.off:
            return 0.0, 0.0, False, '경로에서 벗어났습니다'
        if self.remaining <= self.stop:
            return 0.0, 0.0, True, ''
        tx, ty = self._target()
        alpha = _turn(yaw, math.atan2(ty - y, tx - x))
        distance = max(math.hypot(tx - x, ty - y), 1e-3)
        speed = min(self.speed, max(self.creep, self.remaining))       # 끝에서 천천히
        speed *= max(0.3, math.cos(alpha))                             # 많이 꺾을 때 천천히
        spin = 2.0 * speed * math.sin(alpha) / distance
        if abs(spin) > self.turn:
            speed *= self.turn / abs(spin)
            spin = math.copysign(self.turn, spin)
        return speed, spin, False, ''

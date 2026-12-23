"""정해진 길을 따라 움직이는 트럭 (임시 주행, 시뮬레이션). truck.Truck 과 같은 메서드를 가진다.

관제 화면과 배차를 주행 담당자의 자율주행보다 먼저 돌려 보려고 만든 것이다. 기본은 Nav2 로 가는
ros_truck.py 이고, 이 트럭은 `drive:=route` (임무 관리자의 truck:=route) 로 고를 때만 쓴다.

길은 route.py 가 도로 중심선으로 만들고, 여기서 위치를 읽어 속도 명령을 낸다. Nav2 는 위치 추정(AMCL)만
쓴다: 길 찾기, 장애물 지도, 충돌 예측은 쓰지 않는다. 트럭 사이는 배차가 자리와 대기선으로 띄운다.

트럭마다 (N = 1, 2):
    /pinkyN/cmd_vel            geometry_msgs/Twist               속도 명령
    /pinkyN/plan               nav_msgs/Path                     남은 길 (관제 화면이 그린다)
    /pinkyN/odom               nav_msgs/Odometry                 멈췄는지 (속도)
    /pinkyN/amcl/get_state                                       위치 추정이 켜졌는지 (lifecycle)
    TF world -> pinkyN/base_footprint                            어디에 있는지 (기지 좌표)
    /pinkyN/trailer/joint_state  sensor_msgs/JointState          트레일러가 꺾인 각도 (hitch_joint)

뒤로 붙일 때(도크, 차고)는 트레일러가 꺾인 각도를 읽어 트레일러를 앞세워 민다(route.Backer). 이 각도를 모르면
뒤로 가지 않는다: 트럭이 움직인 것으로 따라 계산하는 값은 뒤로 갈 때 0.5 도의 오차가 수백 mm 로 커진다.
시뮬레이션은 트레일러 모델이 각도를 내보낸다. 실물에는 같은 토픽을 내는 장치가 있어야 한다 [확인 필요].
    /pinkyN/set_emotion, /pinkyN/set_led                         표시 (pinky_pro 의 서비스)

표시는 pinky_pro 의 pinky_interfaces 가 설치돼 있고 트럭에서 서비스가 떠 있을 때만 보낸다.
시뮬레이션에는 이 서비스가 없어 기록만 남긴다. 실물에서 뜨는지는 아직 확인하지 않았다 [확인 필요].
"""

import math
import time

from lifecycle_msgs.msg import State
from lifecycle_msgs.srv import GetState
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped, Twist
from nav_msgs.msg import Odometry, Path
from sensor_msgs.msg import JointState
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener

from .route import Backer, Follower, _resample, _turn, axle, plan, plan_back, rig
from .truck import Truck, in_zone, near, place_pose, zone_box

try:
    from pinky_interfaces.srv import Emotion, SetLed
except ImportError:                        # 이미지에 pinky_interfaces 가 빌드되어 있지 않음
    Emotion = SetLed = None

# 표시 -> (화면 표정, LED 색). 표정 이름은 pinky_emotion 의 그림 파일 이름이다
DISPLAY = {
    'off': ('basic', None),
    'charging': ('happy', (255, 160, 0)),       # 충전 중: 주황
    'charged': ('fun', (0, 255, 0)),            # 충전 완료(뽑는 중): 초록
    'need_human': ('sad', (255, 0, 0)),
}
NAV_NODES = ('amcl',)                       # active 여야 위치를 안다 (위치 추정)
RATE = 30.0                                 # 속도 명령을 내는 주기 [Hz]
SETTLE = 1.5                                # [가정] 초. 뒤로 가기 전에 서서 위치 추정이 가라앉기를 기다린다
STRAIGHT = math.radians(4)                  # [가정] 뒤로 붙인 뒤 트럭과 트레일러가 이 안으로 반듯하면 그대로 둔다
PULL = 0.15                                 # [가정] m. 비스듬할 때 앞으로 빼는 거리. 칸 앞 끝을 넘지 않게 줄여 쓴다
AGAIN = 3                                   # 다시 넣어 보는 횟수
HITCH = 'hitch_joint'                       # 트레일러 연결부 관절의 이름 (models/trailer.sdf)
LOST = 2.0                                  # 위치를 이만큼 [s] 읽지 못하면 세운다
STUCK = (0.02, 20.0)                        # 이만큼 [m] 나아가지 못한 채 이 시간 [s, 트럭의 시계] 이 지나면 세운다


def _flat(t):
    """TF 변환의 (x, y, 방향)."""
    q = t.transform.rotation
    yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
    return t.transform.translation.x, t.transform.translation.y, yaw


def _onto(a, b):
    """평면 변환 a 뒤에 b 를 이은 것."""
    c, s = math.cos(a[2]), math.sin(a[2])
    return a[0] + c * b[0] - s * b[1], a[1] + s * b[0] + c * b[1], a[2] + b[2]


class RouteTruck(Truck):
    """node 는 다른 스레드에서 돌고 있어야 한다(node.py 가 executor 로 돌린다)."""

    def __init__(self, node, names, base, stations, stop_speed=0.01, settle=1.0, frame='world',
                 warm=3.0):
        self.node, self.base, self.stations = node, base, stations
        self.stop_speed, self.settle, self.frame = stop_speed, settle, frame
        # 위치 추정이 켜진(active) 뒤 이만큼 지나야 준비된 것으로 본다 (첫 위치가 TF 에 실릴 때까지)
        self.warm = warm
        self.tf = Buffer()
        self._tf_listener = TransformListener(self.tf, node)
        self.trucks = {}
        for name in names:
            entry = {'cmd': node.create_publisher(Twist, f'/{name}/cmd_vel', 10),
                     'plan': node.create_publisher(Path, f'/{name}/plan', 1),
                     'seed': node.create_publisher(PoseWithCovarianceStamped, f'/{name}/initialpose', 1),
                     'moved': time.monotonic(), 'odom': 0.0, 'stamp': None,
                     'bend': None, 'bend_at': 0.0,       # 트레일러가 꺾인 각도 (트럭 방향 - 트레일러 방향) 와 읽은 때
                     'active': {n: False for n in NAV_NODES}, 'since': None,
                     'state': {n: node.create_client(GetState, f'/{name}/{n}/get_state')
                               for n in NAV_NODES}}
            node.create_subscription(Odometry, f'/{name}/odom',
                                     lambda m, e=entry: self._on_odom(e, m), 10)
            node.create_subscription(JointState, f'/{name}/trailer/joint_state',
                                     lambda m, e=entry: self._on_hitch(e, m), 10)
            if Emotion is not None:
                entry['emotion'] = node.create_client(Emotion, f'/{name}/set_emotion')
                entry['led'] = node.create_client(SetLed, f'/{name}/set_led')
            self.trucks[name] = entry
        # 위치 추정은 트럭마다 차례로 켜지고 느린 PC 에서는 시간이 걸린다. 켜졌는지를 주기적으로
        # 물어 둔다 (ready 가 바로 답하도록)
        node.create_timer(2.0, self._ask_nav)
        self.rig = rig(base)

    def _ask_nav(self):
        for entry in self.trucks.values():
            if not all(entry['active'].values()):
                entry['since'] = None
            elif entry['since'] is None:
                entry['since'] = time.monotonic()
            for name, client in entry['state'].items():
                if not client.service_is_ready():      # Nav2 가 없거나 꺼짐
                    entry['active'][name] = False
                    continue
                client.call_async(GetState.Request()).add_done_callback(
                    lambda f, e=entry, n=name: self._on_nav_state(e, n, f))

    @staticmethod
    def _on_nav_state(entry, name, future):
        try:
            entry['active'][name] = future.result().current_state.id == State.PRIMARY_STATE_ACTIVE
        except Exception:                               # 묻는 중에 Nav2 가 꺼짐
            entry['active'][name] = False

    def _on_odom(self, entry, msg):
        twist = msg.twist.twist
        stamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        if entry['stamp'] is not None and stamp < entry['stamp'] - 1.0:
            # 시뮬레이션을 다시 띄워 시간이 0 으로 돌아감. TF 는 전의 값보다 과거인 새 값을 버리므로
            # (TF_OLD_DATA) 기억을 비워야 위치를 다시 읽는다
            self.tf.clear()
            self.node.get_logger().info('시뮬레이션 시간이 되돌아가 위치 기억을 비웠습니다')
        entry['stamp'] = stamp
        entry['odom'] = time.monotonic()
        if abs(twist.linear.x) > self.stop_speed or abs(twist.angular.z) > 5 * self.stop_speed:
            entry['moved'] = entry['odom']

    @staticmethod
    def _on_hitch(entry, msg):
        if HITCH in msg.name:
            # 관절은 트레일러가 연결 고리에 대해 돈 각도다. 꺾인 각도(트럭 - 트레일러)는 그 반대 부호
            entry['bend'] = -msg.position[msg.name.index(HITCH)]
            entry['bend_at'] = time.monotonic()

    def trailer(self, name, pose):
        """트레일러가 보는 방향 (기지 좌표). pose 는 그 트럭의 자세. 꺾인 각도를 모르면 None."""
        entry = self.trucks[name]
        if entry['bend'] is None or time.monotonic() - entry['bend_at'] > LOST:
            return None
        return pose[2] - entry['bend']

    def pose(self, name):
        """기지 좌표의 (x, y, 방향). 모르면 None."""
        try:
            t = self.tf.lookup_transform(self.frame, f'{name}/base_footprint', Time())
        except TransformException:
            return None
        return _flat(t)

    def _steady(self, name, fix):
        """뒤로 갈 때 쓰는 자세: 후진을 시작할 때의 위치 추정 보정(fix)에 바퀴 주행 기록(odom)을 얹은 것.

        위치 추정(AMCL)은 트럭이 도는 동안 방향이 앞서 나간다(0.45 rad/s 로 돌 때 3~8°, 끝에서는 25° [시뮬레이션 측정]).
        후진 제어는 방향이 13° 만 틀려도 트럭을 한껏 돌리므로, 서 있을 때 읽은 보정만 쓰고 후진하는 0.5 m 동안은
        바퀴 주행 기록으로 간다. fix 는 [보정] 이고 처음 부를 때 채운다.
        """
        try:
            if fix[0] is None:
                fix[0] = _flat(self.tf.lookup_transform(self.frame, f'{name}/odom', Time()))
            odom = _flat(self.tf.lookup_transform(f'{name}/odom', f'{name}/base_footprint', Time()))
        except TransformException:
            return None
        return _onto(fix[0], odom)

    # ---- Truck
    def ready(self, name):
        entry = self.trucks[name]
        since = entry['since']
        return (all(entry['active'].values()) and since is not None
                and time.monotonic() - since >= self.warm)

    def go(self, name, place, cancel=None):
        return self._follow(name, place, cancel, False)

    def dock(self, name, place, cancel=None):
        """트레일러를 앞세워 뒤로 붙인다(route.plan_back, Backer)."""
        return self._follow(name, place, cancel, True, [None])

    def park(self, name, place, cancel=None):
        """뒤로 붙인 뒤, 트럭이나 트레일러가 비스듬하면 자리의 방향으로 앞으로 조금 뺐다가 곧게 다시 넣는다.

        차고 칸은 짧아 한 번의 후진으로는 끝에서 펴질 거리가 모자란다. 앞에 빈 자리(PULL)가 있는 곳에서만 쓴다.
        """
        fix = [None]
        ok, note = self._follow(name, place, cancel, True, fix)
        goal = place_pose(self.base, place)
        pull = min(PULL, self._room(place, goal))
        for _ in range(AGAIN):
            if not ok:
                break
            pose = self._steady(name, fix)
            heading = self.trailer(name, pose) if pose else None
            if heading is None or max(abs(_turn(goal[2], pose[2])), abs(_turn(goal[2], heading))) <= STRAIGHT:
                break
            if pull < 0.03:
                break
            ok, note = self._follow(name, place, cancel, False, fix, pull)
            if ok:
                ok, note = self._follow(name, place, cancel, True, fix, pull)
        return ok, note

    def _room(self, place, goal):
        """차고 칸 안에서 트럭이 앞으로 나올 수 있는 거리 [m]. 칸 밖으로 나가면 앞 칸에 선 트럭의 트레일러를 민다."""
        bay = self.base.get('garage', {}).get('bays', {}).get(place.replace('garage_', '', 1))
        if bay is None:
            return 0.0
        nose = self.base['truck']['pinky']['front'] / 1000.0
        room = 0.0
        while room < PULL:                               # 트럭 앞 끝이 칸 안에 있는 동안
            x = (goal[0] + (nose + room + 0.01) * math.cos(goal[2])) * 1000.0
            y = (goal[1] + (nose + room + 0.01) * math.sin(goal[2])) * 1000.0
            if not (bay['x'][0] <= x <= bay['x'][1] and bay['y'][0] <= y <= bay['y'][1]):
                break
            room += 0.01
        return room

    def _follow(self, name, place, cancel, back, fix=None, pull=0.0):
        """place 로 간다. fix 를 주면 위치 추정을 한 번만 읽고 그 뒤는 바퀴 주행 기록으로 간다(뒤로 붙일 때).

        pull 을 주면 place 로 가지 않고 그 자리에서 자리의 방향으로 pull [m] 앞선 곳까지 곧게 나온다.
        """
        entry = self.trucks[name]
        entry['parked'] = None
        steady = fix is not None
        if steady and fix[0] is None:
            time.sleep(SETTLE)
        pose = self._steady(name, fix) if steady else self.pose(name)
        if pose is None:
            return False, f'{name} 의 위치를 모릅니다 (nav:=true 로 실행)'
        try:
            if pull and not back:
                goal = place_pose(self.base, place)
                out = (goal[0] + pull * math.cos(goal[2]), goal[1] + pull * math.sin(goal[2]))
                follower = Follower(_resample([pose[:2], out]))
            elif back:
                heading = self.trailer(name, pose)
                if heading is None:
                    return False, f'{place} 에 붙이지 못했습니다: 트레일러가 꺾인 각도를 읽지 못합니다'
                path = plan_back(self.base, pose, heading, place)
                if pull:                                 # 다시 넣을 때는 지금 선 줄 그대로 곧게 (옆으로 맞추려다 다시 꺾이지 않게)
                    goal = place_pose(self.base, place)
                    start, end = axle(pose, heading, *self.rig), axle(goal, goal[2], *self.rig)
                    deep = (start[0] - end[0]) * math.cos(goal[2]) + (start[1] - end[1]) * math.sin(goal[2])
                    path = _resample([start, (start[0] - deep * math.cos(goal[2]),
                                              start[1] - deep * math.sin(goal[2]))]) if deep > 0.01 else []
                follower = Backer(path, *self.rig)
            else:
                follower = Follower(plan(self.base, pose, place))
        except ValueError as e:
            return False, f'{place} 로 가는 길을 만들지 못했습니다: {e}'
        clock = self.node.get_clock()
        seen = time.monotonic()
        mark = (follower.remaining, clock.now().nanoseconds * 1e-9)
        shown, note = None, ''
        try:
            while True:
                if cancel is not None and cancel.is_set():
                    note = '전체 정지'
                    break
                pose = self._steady(name, fix) if steady else self.pose(name)
                now = time.monotonic()
                if pose is None or now - entry['odom'] > LOST:
                    if now - seen > LOST:
                        note = '위치를 읽지 못합니다'
                        break
                    entry['cmd'].publish(Twist())
                    time.sleep(1.0 / RATE)
                    continue
                seen = now
                if back:
                    heading = self.trailer(name, pose)
                    if heading is None:
                        note = '트레일러가 꺾인 각도를 읽지 못합니다'
                        break
                    speed, spin, done, note = follower.step(pose, heading)
                else:
                    speed, spin, done, note = follower.step(pose)
                if done:
                    if back:
                        entry['parked'] = (place, fix[0])
                        self._seed(entry, pose)
                    return True, ''
                if note:
                    break
                tick = clock.now().nanoseconds * 1e-9
                if tick < mark[1] or mark[0] - follower.remaining >= STUCK[0]:
                    mark = (follower.remaining, tick)
                elif tick - mark[1] > STUCK[1]:
                    note = '움직이지 않습니다'
                    break
                if shown is None or shown - follower.remaining >= 0.1:
                    shown = follower.remaining
                    self._show_plan(entry, follower.ahead())
                command = Twist()
                command.linear.x, command.angular.z = speed, spin
                entry['cmd'].publish(command)
                time.sleep(1.0 / RATE)
        finally:
            entry['cmd'].publish(Twist())
            self._show_plan(entry, [])
        pose = self.pose(name)                 # 어디서 멈췄는지 남긴다 (기지 좌표 mm)
        where = f', 위치 ({pose[0] * 1000:.0f}, {pose[1] * 1000:.0f})' if pose else ''
        return False, f'{place} 로 가지 못했습니다: {note}{where}'

    def _seed(self, entry, pose):
        """뒤로 붙인 자리를 위치 추정(AMCL)에 알려 준다.

        뒤로 가는 동안은 위치 추정을 쓰지 않는데(바퀴 주행 기록으로 간다), 그사이 위치 추정은 수백 mm 까지
        어긋난다 [시뮬레이션에서 220~360 mm]. 그대로 두면 관제 화면의 트럭이 다른 곳에 그려지고 다음 출발이 틀린 자리에서 시작한다.
        """
        msg = PoseWithCovarianceStamped()
        msg.header.frame_id = 'map'
        msg.header.stamp = self.node.get_clock().now().to_msg()
        msg.pose.pose.position.x, msg.pose.pose.position.y = pose[0], pose[1]
        msg.pose.pose.orientation.z, msg.pose.pose.orientation.w = math.sin(pose[2] / 2.0), math.cos(pose[2] / 2.0)
        msg.pose.covariance[0] = msg.pose.covariance[7] = 0.02 ** 2
        msg.pose.covariance[35] = math.radians(3.0) ** 2
        entry['seed'].publish(msg)

    def _show_plan(self, entry, points):
        path = Path()
        path.header.frame_id = self.frame
        path.header.stamp = self.node.get_clock().now().to_msg()
        for x, y in points[::5] + points[-1:]:
            pose = PoseStamped()
            pose.header = path.header
            pose.pose.position.x, pose.pose.position.y = x, y
            pose.pose.orientation.w = 1.0
            path.poses.append(pose)
        entry['plan'].publish(path)

    def stopped(self, name, place):
        entry = self.trucks[name]
        now = time.monotonic()
        if now - entry['odom'] > 1.0 or now - entry['moved'] < self.settle:
            return False                      # odom 이 끊겼거나 아직 움직이는 중
        pose = self.pose(name)
        parked = entry.get('parked')
        if parked and parked[0] == place:      # 뒤로 붙인 자리: 후진을 끝낸 그 자세로 본다 (_steady 와 같은 이유)
            pose = self._steady(name, [parked[1]])
        if pose is None:
            return False
        station = next(s for s in self.stations.values() if s['place'] == place)
        target = place_pose(self.base, place)
        tolerance = math.radians(float(station['yaw_tolerance']))
        if 'zone' not in station:              # 정차 구역이 상자로 없는 자리 (하역장 도크): 팔이 닿는 것은
            # 트레일러이므로 트럭이 아니라 트레일러 바퀴 축이 제자리에 왔는지 본다
            heading = self.trailer(name, pose)
            if heading is None:
                return False
            bed = (*axle(pose, heading, *self.rig), heading)
            want = (*axle(target, target[2], *self.rig), target[2])
            return near(bed, want, float(station['near']) / 1000.0, tolerance)
        return in_zone(pose, zone_box(self.base, station['zone']), target[2], tolerance)

    def release(self, name):
        self.node.get_logger().info(f'{name}: 출발 허용')

    def show(self, name, display):
        entry = self.trucks[name]
        emotion, colour = DISPLAY[display]
        self.node.get_logger().info(f'{name}: 표시 {display}')
        if 'emotion' not in entry:
            return
        if entry['emotion'].service_is_ready():
            entry['emotion'].call_async(Emotion.Request(emotion=emotion))
        if entry['led'].service_is_ready():
            if colour is None:
                entry['led'].call_async(SetLed.Request(command='clear'))
            else:
                entry['led'].call_async(SetLed.Request(command='fill', r=colour[0], g=colour[1], b=colour[2]))

    def halt(self):
        """가는 중인 트럭은 cancel 을 보고 스스로 선다. 여기서는 멈춤 명령을 한 번 더 보낸다."""
        for entry in self.trucks.values():
            entry['cmd'].publish(Twist())

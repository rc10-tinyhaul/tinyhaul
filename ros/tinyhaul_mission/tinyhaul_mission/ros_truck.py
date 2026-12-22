"""Nav2 로 움직이는 트럭 (시뮬레이션, 나중에 실물). truck.Truck 과 같은 메서드를 가진다.

트럭마다 (N = 1, 2):
    /pinkyN/navigate_to_pose   nav2_msgs/NavigateToPose (액션)   자리로 보내기
    /pinkyN/odom               nav_msgs/Odometry                 멈췄는지 (속도)
    /pinkyN/amcl/get_state, /pinkyN/bt_navigator/get_state       Nav2 가 켜졌는지 (lifecycle)
    TF world -> pinkyN/base_footprint                            어디에 섰는지 (기지 좌표)
    /pinkyN/set_emotion, /pinkyN/set_led                         표시 (pinky_pro 의 서비스)

표시는 pinky_pro 의 pinky_interfaces 가 설치돼 있고 트럭에서 서비스가 떠 있을 때만 보낸다.
시뮬레이션에는 이 서비스가 없어 기록만 남긴다. 실물에서 뜨는지는 아직 확인하지 않았다 [확인 필요].
"""

import math
import threading
import time

from lifecycle_msgs.msg import State
from lifecycle_msgs.srv import GetState
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener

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
SUCCEEDED, CANCELED = 4, 5                 # action_msgs/GoalStatus
NAV_NODES = ('amcl', 'bt_navigator')        # 둘 다 active 여야 목표를 받는다 (위치 추정, 주행)


class RosTruck(Truck):
    """node 는 다른 스레드에서 돌고 있어야 한다(node.py 가 executor 로 돌린다)."""

    def __init__(self, node, names, base, stations, stop_speed=0.01, settle=1.0, frame='world',
                 warm=10.0):
        self.node, self.base, self.stations = node, base, stations
        self.stop_speed, self.settle, self.frame = stop_speed, settle, frame
        # Nav2 가 켜진(active) 뒤 이만큼 지나야 준비된 것으로 본다 [이 PC 의 시뮬레이션에서 확인]:
        # 켜진 바로 그때 보낸 목표는 경로 계획기가 아직 응답하지 못해 몇 초 만에 실패했다
        self.warm = warm
        self.tf = Buffer()
        self._tf_listener = TransformListener(self.tf, node)
        self.trucks = {}
        for name in names:
            entry = {'nav': ActionClient(node, NavigateToPose, f'/{name}/navigate_to_pose'),
                     'goal': None, 'moved': time.monotonic(), 'odom': 0.0, 'stamp': None,
                     'active': {n: False for n in NAV_NODES}, 'since': None,
                     'state': {n: node.create_client(GetState, f'/{name}/{n}/get_state')
                               for n in NAV_NODES}}
            node.create_subscription(Odometry, f'/{name}/odom',
                                     lambda m, e=entry: self._on_odom(e, m), 10)
            if Emotion is not None:
                entry['emotion'] = node.create_client(Emotion, f'/{name}/set_emotion')
                entry['led'] = node.create_client(SetLed, f'/{name}/set_led')
            self.trucks[name] = entry
        # Nav2 는 트럭마다 차례로 켜지고 느린 PC 에서는 몇 분 걸린다. 켜지기 전의 목표는 거절되므로
        # 켜졌는지를 주기적으로 물어 둔다 (ready 가 바로 답하도록)
        node.create_timer(2.0, self._ask_nav)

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

    def pose(self, name):
        """기지 좌표의 (x, y, 방향). 모르면 None."""
        try:
            t = self.tf.lookup_transform(self.frame, f'{name}/base_footprint', Time())
        except TransformException:
            return None
        q = t.transform.rotation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        return t.transform.translation.x, t.transform.translation.y, yaw

    # ---- Truck
    def ready(self, name):
        entry = self.trucks[name]
        since = entry['since']
        return (all(entry['active'].values()) and since is not None
                and time.monotonic() - since >= self.warm)

    def go(self, name, place, cancel=None):
        entry = self.trucks[name]
        if not entry['nav'].wait_for_server(timeout_sec=5.0):
            return False, f'{name} 의 Nav2 가 없습니다 (nav:=true 로 실행)'
        x, y, yaw = place_pose(self.base, place)
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = 'map'
        goal.pose.header.stamp = self.node.get_clock().now().to_msg()
        goal.pose.pose.position.x, goal.pose.pose.position.y = x, y
        goal.pose.pose.orientation.z, goal.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        done, box = threading.Event(), {}

        def accepted(future):
            handle = future.result()
            if not handle.accepted:
                box['status'] = None
                done.set()
                return
            entry['goal'] = handle
            handle.get_result_async().add_done_callback(
                lambda f: (box.update(status=f.result().status), done.set()))

        entry['nav'].send_goal_async(goal).add_done_callback(accepted)
        while not done.wait(0.2):
            if cancel is not None and cancel.is_set():
                self._cancel(entry)
                return False, '전체 정지'
        entry['goal'] = None
        status = box.get('status')
        if status == SUCCEEDED:
            return True, ''
        note = {None: 'Nav2 가 목표를 거절했습니다', CANCELED: '취소됨'}.get(
            status, f'Nav2 실패 (상태 {status})')
        pose = self.pose(name)                 # 어디서 멈췄는지 남긴다 (기지 좌표 mm)
        where = f', 위치 ({pose[0] * 1000:.0f}, {pose[1] * 1000:.0f})' if pose else ''
        return False, f'{place} 로 가지 못했습니다: {note}{where}'

    def stopped(self, name, place):
        entry = self.trucks[name]
        now = time.monotonic()
        if now - entry['odom'] > 1.0 or now - entry['moved'] < self.settle:
            return False                      # odom 이 끊겼거나 아직 움직이는 중
        pose = self.pose(name)
        if pose is None:
            return False
        station = next(s for s in self.stations.values() if s['place'] == place)
        target = place_pose(self.base, place)
        tolerance = math.radians(float(station['yaw_tolerance']))
        if 'zone' not in station:              # 정차 구역이 상자로 없는 자리 (하역장 도크)
            return near(pose, target, float(station['near']) / 1000.0, tolerance)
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
        for entry in self.trucks.values():
            self._cancel(entry)

    @staticmethod
    def _cancel(entry):
        handle = entry.get('goal')
        if handle is not None:
            handle.cancel_goal_async()
            entry['goal'] = None


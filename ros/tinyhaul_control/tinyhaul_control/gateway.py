"""관제 화면 게이트웨이 노드. 임무 관리자의 상태와 트럭의 위치를 브라우저로 보내고, 화면의 명령을 임무 관리자에게 넘긴다.

    ros2 run tinyhaul_control control                 # http://localhost:8080
    ros2 run tinyhaul_control control --ros-args -p port:=8081

    /mission/state    in   그대로 화면에 보낸다 (기술 요구사항 3.4절)
    /mission/command  out  화면의 명령 (order, cancel, stop, resume, ack)
    TF world -> <트럭>/base_footprint   in   트럭의 위치. 없으면 화면이 상태의 자리(place)에 그린다
    /<트럭>/plan      in   트럭이 갈 경로
    /<트럭>/trailer/joint_state  in   트레일러가 꺾인 각도 (시뮬레이션에만 있다)

매개변수:
    port, host   화면을 여는 주소. host 의 기본값은 모든 주소(0.0.0.0)다
    trucks       트럭 이름 목록
    trailers     트레일러를 끄는 트럭. 비우면 모든 트럭. 없으면 [none]. 화면이 트레일러를 그릴지 정한다
    frame        기지 좌표의 TF 이름
    rate         트럭 위치를 보내는 횟수 [Hz]
    base         기지 배치 파일. 비우면 loading_sim 의 config/base.yaml
    web          화면 파일 폴더. 비우면 이 패키지의 web
"""

import json
import math
import os
import threading
import time

import rclpy
import yaml
from ament_index_python.packages import get_package_share_directory
from nav_msgs.msg import Path
from sensor_msgs.msg import JointState
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from rclpy.time import Time
from std_msgs.msg import String
from tf2_ros import Buffer, TransformException, TransformListener

from .hub import Hub, serve

LATCHED = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
STALE = 3.0            # 임무 관리자는 1초마다 상태를 낸다. 이만큼 오지 않으면 끊긴 것으로 본다 [초]
PLAN_POINTS = 60       # 화면에 보내는 경로의 점 수
HITCH = 'hitch_joint'  # 트레일러 연결부 관절의 이름 (loading_sim 의 models/trailer.sdf)


def thin(points, limit=PLAN_POINTS):
    """경로의 점을 limit 개쯤으로 줄인다. 처음과 끝은 남긴다."""
    if len(points) <= limit:
        return points
    step = (len(points) - 1) / (limit - 1)
    return [points[round(i * step)] for i in range(limit)]


class Gateway(Node):
    def __init__(self, **kwargs):
        super().__init__('tinyhaul_control', **kwargs)
        port = int(self.declare_parameter('port', 8080).value)
        host = self.declare_parameter('host', '0.0.0.0').value
        self.names = list(self.declare_parameter('trucks', ['pinky1', 'pinky2']).value)
        self.frame = self.declare_parameter('frame', 'world').value
        rate = float(self.declare_parameter('rate', 10.0).value)
        base = self.declare_parameter('base', '').value or os.path.join(
            get_package_share_directory('loading_sim'), 'config', 'base.yaml')
        web = self.declare_parameter('web', '').value or os.path.join(
            get_package_share_directory('tinyhaul_control'), 'web')
        trailers = [n for n in self.declare_parameter('trailers', self.names).value if n in self.names]
        with open(base) as f:
            layout = yaml.safe_load(f)
        layout['control'] = {'trucks': self.names, 'trailers': trailers}   # 화면이 함께 받는 이 노드의 설정

        self.hub = Hub()
        self.bends = {}                            # 트럭 -> (트레일러가 꺾인 각도: 트럭 방향 - 트레일러 방향, 읽은 때)
        self.plans = {}                            # 트럭 -> [[x, y], ...]
        self.seen = None                           # 마지막으로 상태를 받은 때
        self.linked = None
        self.tf = Buffer()
        self.tf_listener = TransformListener(self.tf, self)
        self.command_pub = self.create_publisher(String, '/mission/command', 10)
        self.create_subscription(String, '/mission/state', self._on_state, LATCHED)
        for name in self.names:
            self.create_subscription(Path, f'/{name}/plan', lambda msg, n=name: self._on_plan(n, msg), 1)
            self.create_subscription(JointState, f'/{name}/trailer/joint_state',
                                     lambda msg, n=name: self._on_hitch(n, msg), 10)
        self.create_timer(1.0 / rate, self._poses)
        self.create_timer(1.0, self._link)
        self._link()

        self.server = serve(self.hub, self._send, web, layout, host, port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.get_logger().info(f'관제 화면: http://localhost:{port} (트럭 {self.names})')

    def destroy_node(self):
        self.server.shutdown()
        self.server.server_close()
        return super().destroy_node()

    def _send(self, command):
        self.command_pub.publish(String(data=json.dumps(command, ensure_ascii=False)))
        self.get_logger().info(f'화면의 명령: {command}')

    def _on_state(self, msg):
        self.seen = time.monotonic()
        self.hub.publish('state', msg.data)
        self._link()

    def _link(self):
        linked = self.seen is not None and time.monotonic() - self.seen < STALE
        if linked != self.linked:
            self.linked = linked
            self.hub.publish('link', {'mission': linked})

    def _on_plan(self, name, msg):
        self.plans[name] = thin([[round(p.pose.position.x, 3), round(p.pose.position.y, 3)]
                                 for p in msg.poses])

    def _on_hitch(self, name, msg):
        if HITCH in msg.name:                      # 관절은 트레일러가 연결 고리에 대해 돈 각도라 부호가 반대다
            self.bends[name] = (-msg.position[msg.name.index(HITCH)], time.monotonic())

    def _poses(self):
        poses = {}
        for name in self.names:
            try:
                t = self.tf.lookup_transform(self.frame, f'{name}/base_footprint', Time()).transform
            except TransformException:
                continue
            q = t.rotation
            yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
            poses[name] = {'x': round(t.translation.x, 4), 'y': round(t.translation.y, 4),
                           'yaw': round(yaw, 4), 'plan': self.plans.get(name, [])}
            bend = self.bends.get(name)
            if bend and time.monotonic() - bend[1] < STALE:    # 읽은 값이 있으면 화면이 트레일러를 어림하지 않고 이대로 그린다
                poses[name]['trailer'] = round(yaw - bend[0], 4)
        if poses:
            self.hub.publish('poses', poses)


def main(args=None):
    rclpy.init(args=args)
    node = Gateway()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

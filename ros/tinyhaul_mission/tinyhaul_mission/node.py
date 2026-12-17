"""임무 관리자 노드 (창 없음). 지금은 충전 한 가지만 돌린다.

    ros2 run tinyhaul_mission mission                                  # 가짜 트럭, 충전소 http://localhost:8093
    ros2 run tinyhaul_mission mission --ros-args -p truck:=nav -p charge_url:=http://arm:8093

화면(또는 터미널)과 주고받는 것 (기술 요구사항 3.4절):
    /mission/command  std_msgs/String (JSON)  in   명령. mission_cmd 로 보낼 수 있다
    /mission/state    std_msgs/String (JSON)  out  트럭별 상태. 바뀔 때와 1초마다. 늦게 붙어도 마지막 값을 받는다

명령:
    {"cmd": "charge", "truck": "pinky1", "go": true}   충전. go=false 면 이미 충전 자리에 있는 것으로 한다
    {"cmd": "stopped", "truck": "pinky1"}               가짜 트럭이 충전 자리에 섰다고 사람이 알림
    {"cmd": "go", "truck": "pinky1", "place": "garage_a_road"}   자리(base.yaml places)로 보냄
    {"cmd": "stop"}                                     전체 정지: 하던 일을 멈추고 모든 팔에 /stop
    {"cmd": "ack", "truck": "pinky1"}                   사람이 확인함. need_human 을 idle 로

매개변수:
    truck       fake (사람이 "섰음"을 알림) | nav (Nav2, 시뮬레이션의 nav:=true)
    trucks      트럭 이름 목록
    <자리>_url  로봇팔 제어기 주소. 자리는 config/stations.yaml 의 이름 (charge_url)
    only_one    시작할 때 다른 임무 관리자가 있는지 기다려 보는 시간 [초]. 있으면 띄우지 않는다
    record      단계 기록 파일 (JSON 한 줄씩). 비우면 남기지 않는다
    stations    자리별 값 파일. 비우면 이 패키지의 config/stations.yaml
    base        기지 배치 파일. 비우면 loading_sim 의 config/base.yaml
"""

import json
import os
import threading
import time

import rclpy
import yaml
from ament_index_python.packages import get_package_share_directory
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import String

from .arm_client import ArmClient, ArmError
from .charge import ChargeTask, occupant
from .record import Record
from .truck import FakeTruck, load_base

LATCHED = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)


def idle(place=None):
    return {'state': 'idle', 'place': place, 'step': None, 'phase': None, 'job': None,
            'result': None, 'note': ''}


class AlreadyRunning(Exception):
    """임무 관리자가 이미 떠 있다."""


class MissionNode(Node):
    def __init__(self, **kwargs):
        super().__init__('tinyhaul_mission', **kwargs)
        # 둘이 뜨면 같은 명령을 둘 다 받아 트럭과 팔에 두 번 보낸다. 먼저 뜬 것이 있으면 물러난다
        end = time.monotonic() + float(self.declare_parameter('only_one', 2.0).value)
        while time.monotonic() < end:
            if self.count_publishers('/mission/state'):
                raise AlreadyRunning('임무 관리자가 이미 떠 있습니다 (/mission/state 를 내는 노드가 있음)')
            time.sleep(0.1)
        mode = self.declare_parameter('truck', 'fake').value
        names = list(self.declare_parameter('trucks', ['pinky1', 'pinky2']).value)
        record = self.declare_parameter('record', '').value
        stations = self.declare_parameter('stations', '').value or os.path.join(
            get_package_share_directory('tinyhaul_mission'), 'config', 'stations.yaml')
        base = self.declare_parameter('base', '').value or os.path.join(
            get_package_share_directory('loading_sim'), 'config', 'base.yaml')
        self.poll = float(self.declare_parameter('poll', 0.5).value)

        with open(stations) as f:
            self.stations = yaml.safe_load(f)
        self.arms = {}
        for station in self.stations:
            port = self.stations[station]['port']
            url = self.declare_parameter(f'{station}_url', f'http://localhost:{port}').value
            self.arms[station] = ArmClient(url)
        self.base = load_base(base)
        self.record = Record(record)
        if mode == 'nav':
            from .ros_truck import RosTruck       # rclpy 의 액션, TF 가 필요할 때만 불러온다
            self.truck = RosTruck(self, names, self.base, self.stations)
        elif mode == 'fake':
            self.truck = FakeTruck(auto=False, log=self.get_logger().info)
        else:
            raise ValueError(f'truck 은 fake 나 nav 입니다: {mode}')

        self._lock = threading.Lock()
        self.trucks = {name: idle() for name in names}
        self.busy = {}                             # 트럭 -> 일하는 스레드
        self.cancel = threading.Event()            # 전체 정지
        self.note = ''
        self.state_pub = self.create_publisher(String, '/mission/state', LATCHED)
        self.create_subscription(String, '/mission/command', self._on_command, 10)
        self.create_timer(1.0, self._publish)
        self.get_logger().info(
            f"임무 관리자: 트럭 {mode} {names}, 충전소 {self.arms['charge'].url}"
            + (f', 기록 {self.record.path}' if self.record.path else ', 기록 없음'))
        self._publish()

    # ---- 상태
    def _publish(self):
        with self._lock:
            trucks = {name: {**info, 'ready': self.truck.ready(name)}
                      for name, info in self.trucks.items()}
            body = {'trucks': trucks, 'stopped': self.cancel.is_set(), 'note': self.note}
            self.state_pub.publish(String(data=json.dumps(body, ensure_ascii=False)))

    def _change(self, name, info):
        with self._lock:
            self.trucks[name] = info
        self.get_logger().info(f"{name}: {info['state']}"
                               + (f" ({info['step']}, {info['phase']})" if info['step'] else '')
                               + (f" - {info['note']}" if info['note'] else ''))
        self._publish()

    def _say(self, text, warn=False):
        if warn:                                   # rclpy 는 한 호출 자리에서 수준을 바꾸지 못한다
            self.get_logger().warning(text)
        else:
            self.get_logger().info(text)
        with self._lock:
            self.note = text
        self._publish()

    # ---- 명령
    def _on_command(self, msg):
        try:
            command = json.loads(msg.data)
            cmd = command['cmd']
        except (ValueError, KeyError, TypeError):
            self._say(f'명령을 읽지 못했습니다: {msg.data}', warn=True)
            return
        name = command.get('truck')
        if cmd != 'stop' and name not in self.trucks:
            self._say(f'모르는 트럭입니다: {name}', warn=True)
            return
        handler = {'charge': self._charge, 'stopped': self._stopped, 'go': self._go,
                   'stop': self._stop, 'ack': self._ack}.get(cmd)
        if handler is None:
            self._say(f'모르는 명령입니다: {cmd}', warn=True)
            return
        handler(name, command)

    def _start(self, name, work, check=None, moves=True):
        """트럭 한 대에 일 하나. 하던 일이 있거나 전체 정지 중이면 거절한다.

        moves 가 참이면 트럭을 보내는 일이다. 트럭이 준비되지 않았으면(Nav2 가 켜지는 중) 시작하지
        않고 거절한다. 시작한 뒤 거절당하면 가지도 않은 트럭이 그 자리를 차지한 것으로 남기 때문이다.

        check() 가 이유(글)를 돌려주면 거절한다. 같은 잠금 안에서 불러, 확인과 등록 사이에
        다른 명령이 끼어들지 못한다.
        """
        with self._lock:
            if self.cancel.is_set():
                reason = '전체 정지 중입니다. ack 로 확인한 뒤 다시 보냅니다'
            elif name in self.busy and self.busy[name].is_alive():
                reason = f'{name} 은 다른 일을 하는 중입니다'
            elif self.trucks[name]['state'] == 'need_human':
                reason = f'{name} 은 사람의 확인을 기다립니다 (ack)'
            elif moves and not self.truck.ready(name):
                reason = f'{name} 은 아직 준비되지 않았습니다 (Nav2 가 켜지는 중). 잠시 뒤 다시 보냅니다'
            else:
                reason = check() if check else None   # 앞의 조건을 모두 통과한 뒤에만 부른다
            if reason is None:
                thread = threading.Thread(target=work, daemon=True)
                self.busy[name] = thread
        if reason:
            self._say(reason, warn=True)
            return
        thread.start()

    def _charge(self, name, command):
        station = self.stations['charge']
        task = ChargeTask(self.truck, self.arms['charge'], self.record, station,
                          on_change=self._change, poll=self.poll)

        def check():                                # self._lock 안에서 불린다
            other = occupant(self.trucks, station['place'], name)
            return f'충전 자리를 {other} 이 쓰는 중입니다' if other else None

        go = bool(command.get('go', True))

        def work():
            task.run(name, go=go, cancel=self.cancel)

        # 스레드가 처음 상태를 알리기 전에 들어온 다음 명령도 막도록, 등록과 함께 자리를 잡는다
        def claim():
            reason = check()
            if reason is None:
                self.trucks[name] = {**idle(station['place']), 'state': 'to_charge'}
            return reason

        self._start(name, work, claim, moves=go)

    def _go(self, name, command):
        place = command.get('place')
        if place not in self.base['places']:
            self._say(f'모르는 자리입니다: {place}', warn=True)
            return

        def work():
            self._change(name, {**idle(place), 'state': 'moving'})
            ok, note = self.truck.go(name, place, self.cancel)
            self._change(name, {**idle(place), 'result': 'ok' if ok else 'failed', 'note': note})

        self._start(name, work)

    def _stopped(self, name, command):
        if not isinstance(self.truck, FakeTruck):
            self._say('stopped 는 가짜 트럭(truck:=fake)에서만 씁니다', warn=True)
            return
        place = command.get('place') or self.stations['charge']['place']
        self.truck.mark_stopped(name, place)
        self._say(f'{name}: {place} 에 섰음 (사람이 알림)')

    def _stop(self, name, command):
        self.cancel.set()
        self.truck.halt()
        for station, arm in self.arms.items():
            try:
                arm.stop()
            except ArmError as e:
                self.get_logger().warn(f'{station} 제어기에 정지를 보내지 못했습니다: {e}')
        self._say('전체 정지. 사람이 확인한 뒤 ack 로 풉니다', warn=True)

    def _ack(self, name, command):
        """기다리지 않는다. 그 트럭의 일이 아직 멈추는 중이면 거절하고, 사람이 잠시 뒤 다시 보낸다."""
        with self._lock:
            working = name in self.busy and self.busy[name].is_alive()
        if working:
            self._say(f'{name} 은 일하는 중이라 ack 할 것이 없습니다' if not self.cancel.is_set()
                      else f'{name} 의 일이 아직 멈추는 중입니다. 잠시 뒤 다시 ack 합니다', warn=True)
            return
        with self._lock:
            still = any(t.is_alive() for t in self.busy.values())
            if not still:
                self.cancel.clear()
            self.trucks[name] = idle()
        self._say(f'{name}: 사람이 확인함' + (' (아직 멈추는 중인 일이 있어 전체 정지는 유지)' if still else ''))


def main(args=None):
    rclpy.init(args=args)
    try:
        node = MissionNode()
    except AlreadyRunning as error:
        print(f'{error}. 이 임무 관리자는 띄우지 않습니다.', flush=True)
        rclpy.shutdown()
        return 1
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

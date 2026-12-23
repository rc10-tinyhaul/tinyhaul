"""임무 관리자 노드 (창 없음). 주문을 임무로 나눠 트럭에 배정하고, 한 바퀴와 충전을 돌린다.

    ros2 run tinyhaul_mission mission                                  # 가짜 트럭, 충전소 http://localhost:8093
    ros2 run tinyhaul_mission mission --ros-args -p truck:=nav -p charge_url:=http://arm:8093

화면(또는 터미널)과 주고받는 것 (기술 요구사항 3.4절):
    /mission/command  std_msgs/String (JSON)  in   명령. mission_cmd 로 보낼 수 있다
    /mission/state    std_msgs/String (JSON)  out  트럭별 상태. 바뀔 때와 1초마다. 늦게 붙어도 마지막 값을 받는다

명령:
    {"cmd": "order"}                                    주문. 정해진 개수(dispatch.yaml 의 order_count)의 임무가 된다.
                                                        "count", "item", "to" 를 넣어 개수, 화물 종류, 창고 칸을 정할 수 있다
    {"cmd": "cancel", "mission": "m-0001"}              기다리는 임무나 사람을 기다리는 임무를 취소
    {"cmd": "charge", "truck": "pinky1", "go": true}   충전. go=false 면 이미 충전 자리에 있는 것으로 한다
    {"cmd": "stopped", "truck": "pinky1"}               가짜 트럭이 가던 자리에 섰다고 사람이 알림
    {"cmd": "go", "truck": "pinky1", "place": "garage_a_road"}   자리(base.yaml places)로 보냄
    {"cmd": "stop"}                                     전체 정지: 하던 일을 멈추고 모든 팔에 /stop
    {"cmd": "resume"}                                   전체 정지를 푼다. 정지로 멈춘 트럭만 멈춘 단계부터 이어 간다.
                                                        선 자리의 팔이 물러나지 않은 트럭은 풀지 않고 사람의 확인(ack)을 기다린다
    {"cmd": "ack", "truck": "pinky1", "skip": false}    사람을 부른 트럭을 사람이 확인함(그 자리의 팔이 물러나 있는 것까지).
                                                        멈춘 임무는 그 단계부터 다시 한다. skip=true 면 그 단계를 된 것으로
                                                        보고 다음 단계부터. 충전에서 멈췄으면 다시 충전하고, skip=true 면
                                                        충전을 건너뛰고 차고로 돌아간다. 팔이 움직이는 중이면 받지 않는다

전체 정지 중에도 주문은 받는다(배차만 미룬다). 트럭이 사람을 기다리는 이유는 상태의 why 에 있다:
stop(전체 정지로 멈춤, resume 으로 풂) 또는 fault(되지 않아 멈춤, ack 로 풂).

배차(dispatch.py)는 1초마다 비어 있는 트럭에게 다음 일을 준다: 맡은 임무, 기다리는 임무, 충전과 차고 복귀.

매개변수:
    truck       fake (사람이 "섰음"을 알림) | auto (보내면 바로 선 것으로 함) | nav (Nav2, 시뮬레이션의 nav:=true)
    trucks      트럭 이름 목록
    dispatch    임무를 맡길 트럭 이름 목록. 비우지 못하므로 아무에게도 맡기지 않으려면 [none]
    plan        주문과 배차의 값 파일. 비우면 이 패키지의 config/dispatch.yaml
    arm_poll    화면에 보일 로봇팔 제어기 상태를 읽는 간격 [초]. 0 이면 읽지 않는다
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
from .charge import ChargeTask
from .dispatch import Dispatcher
from .haul import HaulTask
from .mission import Board, OrderError
from .record import Record
from .truck import FakeTruck, load_base, occupant

LATCHED = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)


FREE = ('idle', 'released', 'parked')            # 배차가 다음 일을 줄 수 있는 트럭 상태
NO_TRUCK = ('stop', 'resume', 'order', 'cancel')            # 트럭 이름이 없는 명령


def idle(place=None):
    return {'state': 'idle', 'place': place, 'step': None, 'phase': None, 'job': None,
            'mission': None, 'result': None, 'note': '', 'why': None}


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
        plan = self.declare_parameter('plan', '').value or os.path.join(
            get_package_share_directory('tinyhaul_mission'), 'config', 'dispatch.yaml')
        self.poll = float(self.declare_parameter('poll', 0.5).value)
        arm_poll = float(self.declare_parameter('arm_poll', 1.0).value)
        self.dispatch = [n for n in self.declare_parameter('dispatch', names).value if n in names]

        with open(stations) as f:
            self.stations = yaml.safe_load(f)
        with open(plan) as f:
            self.plan = yaml.safe_load(f)
        self.arms = {}                             # 쓰는 자리만. enabled: false 인 자리의 팔에는 아무것도 보내지 않는다
        for station, values in self.stations.items():
            url = self.declare_parameter(f'{station}_url', f"http://localhost:{values['port']}").value
            if values.get('enabled', True):
                self.arms[station] = ArmClient(url)
        self.base = load_base(base)
        self.record = Record(record)
        if mode == 'nav':
            from .ros_truck import RosTruck       # rclpy 의 액션, TF 가 필요할 때만 불러온다
            self.truck = RosTruck(self, names, self.base, self.stations)
        elif mode in ('fake', 'auto'):
            self.truck = FakeTruck(auto=mode == 'auto', log=self.get_logger().info)
        else:
            raise ValueError(f'truck 은 fake, auto, nav 중 하나입니다: {mode}')

        # 다시 들어갈 수 있는 잠금: 배차가 잠금을 쥔 채 자리 점유를 묻고 임무 목록이 상태를 알린다
        self._lock = threading.RLock()
        self.trucks = {name: idle() for name in names}
        self.busy = {}                             # 트럭 -> 일하는 스레드
        self.cancel = threading.Event()            # 전체 정지
        self.note = ''
        self.arm_states = {}                       # 자리 -> 마지막으로 읽은 /state. 닿지 않으면 None
        self.board = Board(self.plan['items'], self.plan['bins'], on_change=self._publish,
                           default_bins=self.plan.get('default_bins'))
        self.charge = ChargeTask(self.truck, self.arms['charge'], self.record, self.stations['charge'],
                                 on_change=self._change, poll=self.poll) if 'charge' in self.arms else None
        self.haul = HaulTask(self.truck, self.arms, self.record, self.stations, self.board,
                             change=self._change, claim=self._claim, poll=self.poll)
        self.dispatcher = Dispatcher(self.board, self.haul, self.charge, self.truck, self.record,
                                     self.stations, self.plan, change=self._change,
                                     occupant=lambda place, name: occupant(self.trucks, place, name))
        self.state_pub = self.create_publisher(String, '/mission/state', LATCHED)
        self.create_subscription(String, '/mission/command', self._on_command, 10)
        self.create_timer(1.0, self._publish)
        self.create_timer(1.0, self._dispatch)
        self._closing = threading.Event()
        if arm_poll > 0:
            threading.Thread(target=self._watch_arms, args=(arm_poll,), daemon=True).start()
        self.get_logger().info(
            f'임무 관리자: 트럭 {mode} {names}, 배차 {self.dispatch}, 제어기 '
            + ', '.join(f'{station} {arm.url}' for station, arm in self.arms.items())
            + (f', 기록 {self.record.path}' if self.record.path else ', 기록 없음'))
        self._publish()

    def destroy_node(self):
        self._closing.set()
        return super().destroy_node()

    # ---- 상태
    def _publish(self):
        with self._lock:
            trucks = {name: {**info, 'ready': self.truck.ready(name)}
                      for name, info in self.trucks.items()}
            stations = {station: {'place': values['place'], 'enabled': station in self.arms,
                                  'truck': occupant(self.trucks, values['place'], None),
                                  'arm': self.arm_states.get(station)}
                        for station, values in self.stations.items()}
            body = {'trucks': trucks, 'missions': self.board.snapshot(), 'stations': stations,
                    'stopped': self.cancel.is_set(), 'note': self.note}
            self.state_pub.publish(String(data=json.dumps(body, ensure_ascii=False)))

    def _watch_arms(self, period):
        """화면에 보일 로봇팔 제어기의 상태를 읽어 둔다. 순서를 진행하는 데에는 쓰지 않는다."""
        while not self._closing.wait(period):
            for station, arm in self.arms.items():
                try:
                    state = arm.state()
                except ArmError:
                    state = None
                with self._lock:
                    self.arm_states[station] = state

    def _claim(self, name, place):
        """name 이 place 를 잡는다. 다른 트럭이 쓰고 있으면 잡지 않고 그 이름을 돌려준다."""
        with self._lock:
            other = occupant(self.trucks, place, name)
            if other is None:
                self.trucks[name] = {**self.trucks[name], 'place': place}
            return other

    def _read_arms(self, names):
        """names 의 트럭이 선 자리에 있는 팔의 지금 상태. {트럭: (자리 이름, /state 나 None)}. 팔이 없는 자리는 빠진다.

        제어기에 묻느라 시간이 걸릴 수 있어(닿지 않으면 2초) 잠금을 쥐지 않고 부른다.
        """
        with self._lock:
            places = {n: self.trucks[n].get('place') for n in names}
        found = {}
        for n, place in places.items():
            for station, values in self.stations.items():
                if place is not None and values['place'] == place and station in self.arms:
                    try:
                        found[n] = (station, self.arms[station].state())
                    except ArmError:
                        found[n] = (station, None)
        return found

    # ---- 배차
    def _dispatch(self):
        """비어 있는 트럭에게 다음 일을 준다. 자리를 확인하고 잡는 것까지 한 잠금 안에서 한다."""
        if self.cancel.is_set():
            return
        started = []
        with self._lock:
            for name in self.dispatch:
                info = self.trucks[name]
                if (name in self.busy and self.busy[name].is_alive()) or info['state'] not in FREE:
                    continue
                if not self.truck.ready(name):
                    continue
                action = self.dispatcher.next(name, info, self.cancel)
                if action is None:
                    continue
                self.trucks[name], work = action
                self.busy[name] = threading.Thread(target=work, daemon=True)
                started.append(self.busy[name])
        for thread in started:
            thread.start()
        if started:
            self._publish()

    def _change(self, name, info):
        with self._lock:
            # 사람을 기다리게 된 이유: 전체 정지 중에 멈췄으면 stop, 아니면 fault. 이미 기다리던 트럭의 이유는 바꾸지 않는다
            before = self.trucks[name]
            why = None
            if info['state'] == 'need_human':
                why = (before.get('why') if before['state'] == 'need_human' else None) or (
                    'stop' if self.cancel.is_set() else 'fault')
            info = self.trucks[name] = {**info, 'why': why}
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
        if cmd not in NO_TRUCK and name not in self.trucks:
            self._say(f'모르는 트럭입니다: {name}', warn=True)
            return
        handler = {'charge': self._charge, 'stopped': self._stopped, 'go': self._go,
                   'stop': self._stop, 'resume': self._resume, 'ack': self._ack,
                   'order': self._order,
                   'cancel': self._cancel_mission}.get(cmd)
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
                reason = '전체 정지 중입니다. resume 으로 푼 뒤 다시 보냅니다'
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

    def _order(self, name, command):
        try:
            made = self.board.order(command.get('count', self.plan.get('order_count', 1)),
                                    command.get('item'), command.get('to'))
        except OrderError as error:
            self._say(str(error), warn=True)
            return
        what = (f" ({made[0].item or '종류 미정'} → 창고 칸 {made[0].to or '미정'})"
                if made[0].item or made[0].to else '')
        self._say(f'주문 {made[0].order}{what}: 임무 ' + ', '.join(m.id for m in made)
                  + (' (전체 정지 중이라 정지를 푼 뒤 배차합니다)' if self.cancel.is_set() else ''))

    def _cancel_mission(self, name, command):
        if self.cancel.is_set() and any(m['id'] == command.get('mission') and m['state'] == 'need_human'
                                        for m in self.board.snapshot()):
            self._say('전체 정지 중입니다. resume 으로 푼 뒤 취소합니다', warn=True)
            return
        try:
            mission = self.board.cancel(command.get('mission'))
        except OrderError as error:
            self._say(str(error), warn=True)
            return
        self._say(f'{mission.id} 취소' + (f'. {mission.truck} 은 ack 로 풉니다' if mission.truck else ''))

    def _charge(self, name, command):
        station = self.stations['charge']
        task = self.charge
        if task is None:
            self._say('충전소를 쓰지 않는 구성입니다 (stations.yaml 의 charge.enabled)', warn=True)
            return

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
        place = (command.get('place') or self.trucks[name].get('place')
                 or self.stations['charge']['place'])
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
        self._say('전체 정지. 사람이 확인한 뒤 resume 으로 풉니다', warn=True)

    def _resume(self, name, command):
        """전체 정지를 푼다. 기다리지 않는다: 아직 멈추는 중인 일이 있으면 거절하고, 사람이 잠시 뒤 다시 보낸다.

        정지로 멈춘 트럭(why 가 stop)만 풀어 멈춘 단계부터 이어 가게 한다. 정지 전에 실패로 사람을
        부른 트럭(fault)은 그대로 둔다. 사람이 따로 보고 ack 해야 한다.
        """
        if not self.cancel.is_set():
            self._say('전체 정지 중이 아닙니다', warn=True)
            return
        arms = self._read_arms(list(self.trucks))
        with self._lock:
            if any(t.is_alive() for t in self.busy.values()):
                names = None
            else:
                stopped = [n for n, info in self.trucks.items()
                           if info['state'] == 'need_human' and info.get('why') == 'stop']
                names, resumed = [], []
                for n in stopped:
                    station, state = arms.get(n, (None, {'clear': True}))
                    if state is None or not state.get('clear'):
                        # 팔이 트럭에 걸쳐 있을 수 있다(INT-2). 풀지 않고, 사람이 팔을 정리한 뒤 ack 하게 한다
                        why = '제어기 응답 없음' if state is None else f"팔이 {state.get('state')} 상태"
                        self.trucks[n] = {**self.trucks[n], 'why': 'fault', 'note':
                                          f'{station} 팔이 물러났는지 알 수 없습니다 ({why}). 팔을 정리한 뒤 확인합니다'}
                        continue
                    names.append(n)
                    self.trucks[n] = idle(self.trucks[n].get('place'))   # 트럭은 그 자리에 그대로 서 있다
                    resumed.append(self.dispatcher.confirm(n))
                left = [n for n, info in self.trucks.items() if info['state'] == 'need_human']
                self.cancel.clear()
        if names is None:
            self._say('아직 멈추는 중인 일이 있습니다. 잠시 뒤 다시 resume 합니다', warn=True)
            return
        for n in names:
            self.truck.show(n, 'off')
        self._say('전체 정지를 풀었습니다' + ''.join(f'. {text}' for text in resumed if text)
                  + (f". {', '.join(left)} 은 사람의 확인을 기다립니다 (ack)" if left else ''))

    def _ack(self, name, command):
        """사람을 부른 트럭을 사람이 확인함. 전체 정지는 풀지 않는다(resume).

        멈춘 팔은 새 작업을 마치기 전까지 물러났다고 알리지 못하므로(clear 가 거짓으로 남는다), 그 자리의 팔이
        물러나 있는지는 ack 하는 사람이 보고 책임진다. 팔이 아직 움직이는 중일 때만 받지 않는다.
        """
        station, state = self._read_arms([name]).get(name, (None, None))
        with self._lock:
            if self.cancel.is_set():
                reason = '전체 정지 중입니다. resume 으로 푼 뒤 ack 합니다'
            elif (name in self.busy and self.busy[name].is_alive()) or self.trucks[name]['state'] != 'need_human':
                reason = f'{name} 은 사람을 기다리고 있지 않아 ack 할 것이 없습니다'
            elif state is not None and state.get('state') == 'busy':
                reason = f'{station} 팔이 아직 움직이는 중입니다. 끝나거나 멈춘 뒤 ack 합니다'
            else:
                reason = None
                place = self.trucks[name].get('place')
                self.trucks[name] = idle(place)    # 트럭은 그 자리에 그대로 서 있다
                resumed = self.dispatcher.confirm(name, bool(command.get('skip')), place)
        if reason:
            self._say(reason, warn=True)
            return
        self.truck.show(name, 'off')
        self._say(f'{name}: 사람이 확인함' + (f'. {resumed}' if resumed else ''))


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

"""임무 관리자에게 명령을 보내고 상태를 읽는 터미널 도구. 조종판에 충전 패널이 생기기 전까지 쓴다.

    ros2 run tinyhaul_mission mission_cmd charge pinky1          충전 (충전 자리로 보내는 것부터)
    ros2 run tinyhaul_mission mission_cmd charge pinky1 --here   이미 충전 자리에 있음
    ros2 run tinyhaul_mission mission_cmd charge pinky1 --wait   트럭이 준비될 때까지(Nav2 가 켜질 때까지) 기다렸다 보냄
    ros2 run tinyhaul_mission mission_cmd stopped pinky1         가짜 트럭: 충전 자리에 섰음
    ros2 run tinyhaul_mission mission_cmd go pinky1 garage_a_road
    ros2 run tinyhaul_mission mission_cmd stop                   전체 정지
    ros2 run tinyhaul_mission mission_cmd ack pinky1             사람이 확인함
    ros2 run tinyhaul_mission mission_cmd state                  상태 한 번 출력
    ros2 run tinyhaul_mission mission_cmd watch                  상태가 바뀔 때마다 한 줄씩 (Ctrl+C 로 끝)
"""

import argparse
import json
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import String

LATCHED = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)


def parse(argv):
    parser = argparse.ArgumentParser(prog='mission_cmd', description='임무 관리자에게 명령을 보냅니다')
    sub = parser.add_subparsers(dest='cmd', required=True)
    charge = sub.add_parser('charge', help='충전')
    charge.add_argument('truck')
    charge.add_argument('--here', action='store_true', help='이미 충전 자리에 있음 (보내지 않음)')
    charge.add_argument('--wait', action='store_true', help='트럭이 준비될 때까지 기다렸다 보냄')
    sub.add_parser('stopped', help='가짜 트럭이 섰음').add_argument('truck')
    go = sub.add_parser('go', help='자리로 보냄')
    go.add_argument('truck')
    go.add_argument('place')
    go.add_argument('--wait', action='store_true', help='트럭이 준비될 때까지 기다렸다 보냄')
    sub.add_parser('stop', help='전체 정지')
    sub.add_parser('ack', help='사람이 확인함').add_argument('truck')
    sub.add_parser('state', help='상태 한 번 출력')
    sub.add_parser('watch', help='상태가 바뀔 때마다 출력')
    return parser.parse_args(argv)


def to_command(args):
    command = {'cmd': args.cmd}
    if getattr(args, 'truck', None):
        command['truck'] = args.truck
    if args.cmd == 'charge':
        command['go'] = not args.here
    if args.cmd == 'go':
        command['place'] = args.place
    return command


def summary(body):
    trucks = body.get('trucks', {})
    parts = []
    for name, info in trucks.items():
        text = f"{name} {info['state']}"
        if info.get('ready') is False:
            text += ' (준비 안 됨)'
        if info.get('step'):
            text += f" [{info['step']}{', ' + info['phase'] if info.get('phase') else ''}]"
        if info.get('result'):
            text += f" 결과 {info['result']}"
        if info.get('note'):
            text += f" ({info['note']})"
        parts.append(text)
    head = '전체 정지 | ' if body.get('stopped') else ''
    return head + ' | '.join(parts)


def wait_ready(node, truck):
    """/mission/state 에서 truck 의 ready 가 참이 될 때까지 기다린다. 10초마다 한 줄 알린다."""
    seen = {'ready': None, 'known': True}

    def on_state(msg):
        info = json.loads(msg.data).get('trucks', {}).get(truck)
        seen['known'] = info is not None
        seen['ready'] = bool(info and info.get('ready', True))

    sub = node.create_subscription(String, '/mission/state', on_state, LATCHED)
    start = told = time.monotonic()
    try:
        while rclpy.ok() and not seen['ready']:
            rclpy.spin_once(node, timeout_sec=0.2)
            if not seen['known']:
                print(f'모르는 트럭입니다: {truck}')
                return False
            if time.monotonic() - told >= 10.0:
                told = time.monotonic()
                what = '임무 관리자를' if seen['ready'] is None else f'{truck} 이 준비되기를(Nav2 가 켜지는 중)'
                print(f'{what} 기다리는 중... {told - start:.0f}초', flush=True)
        return bool(seen['ready'])
    finally:
        node.destroy_subscription(sub)


def main(argv=None):
    args = parse(argv)
    rclpy.init()
    node = Node('mission_cmd')
    try:
        if args.cmd in ('state', 'watch'):
            last = {'text': None}

            def on_state(msg):
                text = summary(json.loads(msg.data))
                if text != last['text']:
                    last['text'] = text
                    print(text, flush=True)

            node.create_subscription(String, '/mission/state', on_state, LATCHED)
            end = time.monotonic() + 3.0
            while rclpy.ok() and (args.cmd == 'watch' or (last['text'] is None and time.monotonic() < end)):
                rclpy.spin_once(node, timeout_sec=0.2)
            if last['text'] is None:
                print('임무 관리자의 상태가 오지 않습니다 (ros2 run tinyhaul_mission mission 이 떠 있는지)')
                return 1
            return 0

        if getattr(args, 'wait', False) and not wait_ready(node, args.truck):
            return 1
        pub = node.create_publisher(String, '/mission/command', 10)
        end = time.monotonic() + 3.0                   # 임무 관리자가 구독할 때까지 기다림
        while pub.get_subscription_count() == 0 and time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=0.1)
        if pub.get_subscription_count() == 0:
            print('임무 관리자가 없습니다 (ros2 run tinyhaul_mission mission 이 떠 있는지)')
            return 1
        command = to_command(args)
        pub.publish(String(data=json.dumps(command, ensure_ascii=False)))
        rclpy.spin_once(node, timeout_sec=0.3)         # 보내기를 마칠 시간
        print('보냄:', json.dumps(command, ensure_ascii=False))
        return 0
    except (KeyboardInterrupt, ExternalShutdownException):
        return 0
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

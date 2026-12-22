"""임무 관리자에게 명령을 보내고 상태를 읽는 터미널 도구.

    ros2 run tinyhaul_mission mission_cmd order                  주문. 정해진 개수의 임무가 된다
    ros2 run tinyhaul_mission mission_cmd order --count 1        임무 1개만
    ros2 run tinyhaul_mission mission_cmd order --item hazard --to A   화물 종류와 창고 칸을 정해서
    ros2 run tinyhaul_mission mission_cmd cancel m-0002          기다리는 임무나 사람을 기다리는 임무를 취소
    ros2 run tinyhaul_mission mission_cmd charge pinky1          충전 (충전 자리로 보내는 것부터)
    ros2 run tinyhaul_mission mission_cmd charge pinky1 --here   이미 충전 자리에 있음
    ros2 run tinyhaul_mission mission_cmd charge pinky1 --wait   트럭이 준비될 때까지(Nav2 가 켜질 때까지) 기다렸다 보냄
    ros2 run tinyhaul_mission mission_cmd stopped pinky1         가짜 트럭: 가던 자리에 섰음
    ros2 run tinyhaul_mission mission_cmd go pinky1 garage_a_road
    ros2 run tinyhaul_mission mission_cmd stop                   전체 정지
    ros2 run tinyhaul_mission mission_cmd resume                 전체 정지를 풂. 정지로 멈춘 트럭만 이어서 감
    ros2 run tinyhaul_mission mission_cmd ack pinky1             실패로 사람을 부른 트럭을 확인함. 멈춘 임무는 그 단계부터 다시
    ros2 run tinyhaul_mission mission_cmd ack pinky1 --skip      그 단계를 된 것으로 보고 다음 단계부터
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
    order = sub.add_parser('order', help='주문')
    order.add_argument('--count', type=int, help='화물 수. 그만큼의 임무가 된다. 비우면 config/dispatch.yaml 의 order_count')
    order.add_argument('--item', help='화물 종류 (config/dispatch.yaml 의 items). 비우면 적재소가 정한다')
    order.add_argument('--to', help='창고 칸. 비우면 적재소가 정한다')
    sub.add_parser('cancel', help='임무 취소').add_argument('mission')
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
    sub.add_parser('resume', help='전체 정지를 풂')
    ack = sub.add_parser('ack', help='실패로 사람을 부른 트럭을 확인함')
    ack.add_argument('truck')
    ack.add_argument('--skip', action='store_true', help='멈춘 단계를 된 것으로 보고 다음 단계부터')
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
    if args.cmd == 'order':
        command.update({k: v for k, v in (('count', args.count), ('item', args.item), ('to', args.to))
                        if v is not None})
    if args.cmd == 'cancel':
        command['mission'] = args.mission
    if args.cmd == 'ack' and args.skip:
        command['skip'] = True
    return command


def summary(body):
    trucks = body.get('trucks', {})
    parts = []
    for name, info in trucks.items():
        text = f"{name} {info['state']}"
        if info.get('mission'):
            text += f" {info['mission']}"
        if info.get('place'):
            text += f" @{info['place']}"
        if info.get('ready') is False:
            text += ' (준비 안 됨)'
        if info.get('step'):
            text += f" [{info['step']}{', ' + info['phase'] if info.get('phase') else ''}]"
        if info.get('result'):
            text += f" 결과 {info['result']}"
        if info.get('note'):
            text += f" ({info['note']})"
        if info.get('why') == 'fault':
            text += ' → ack'
        parts.append(text)
    missions = body.get('missions', [])
    open_ones = [m for m in missions if m['state'] not in ('done', 'failed')]
    if missions:
        parts.append(f"임무 {len(missions) - len(open_ones)}/{len(missions)} 끝"
                     + ''.join(f", {m['id']} {m['state']}" for m in open_ones))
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

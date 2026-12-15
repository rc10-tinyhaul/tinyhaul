"""Connection to one real Pinky (real mode only).

ROS 2 has no "connect to IP:port": machines find each other by DDS discovery
inside the same ROS_DOMAIN_ID, and the ports follow from the domain ID. So a
Pinky connection is
    domain_id   ROS_DOMAIN_ID of that Pinky (each Pinky may have its own)
    ip          optional; added as a unicast peer (ROS_STATIC_PEERS) for networks
                where automatic discovery (multicast) does not get through
    namespace   topic prefix; '' means /cmd_vel, /odom like the stock Pinky bringup

Each link owns its own rclpy Context, so two Pinkies can sit on different
domains in one window. Settings are kept in ~/.config/loading_ui/real_pinkies.json.
"""

import json
import os
from pathlib import Path

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

SETTINGS_FILE = Path.home() / '.config' / 'loading_ui' / 'real_pinkies.json'


def default_settings(name):
    return {'ip': '', 'domain_id': int(os.environ.get('ROS_DOMAIN_ID', '0') or 0),
            'namespace': name}


def load_settings(names):
    try:
        saved = json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        saved = {}
    return {n: {**default_settings(n), **saved.get(n, {})} for n in names}


def save_settings(all_settings):
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(all_settings, ensure_ascii=False, indent=2))


def topic(namespace, name):
    ns = namespace.strip('/')
    return f'/{ns}/{name}' if ns else f'/{name}'


class PinkyLink:
    def __init__(self, name, settings, on_odom, on_image):
        self.settings = dict(settings)
        ip = self.settings.get('ip', '').strip()
        # rcl reads the static peers from the environment when a context starts.
        if ip:
            os.environ['ROS_STATIC_PEERS'] = ip
        else:
            os.environ.pop('ROS_STATIC_PEERS', None)

        self.context = Context()
        rclpy.init(context=self.context, domain_id=int(self.settings['domain_id']))
        self.node = Node(f'loading_ui_{name}', context=self.context)
        ns = self.settings.get('namespace', '')
        self.cmd_vel = self.node.create_publisher(Twist, topic(ns, 'cmd_vel'), 10)
        self.node.create_subscription(Odometry, topic(ns, 'odom'), on_odom, 10)
        self.node.create_subscription(Image, topic(ns, 'camera/image_raw'), on_image,
                                      qos_profile_sensor_data)
        self.executor = SingleThreadedExecutor(context=self.context)
        self.executor.add_node(self.node)

    def describe(self):
        s = self.settings
        return (f"domain {s['domain_id']} · {topic(s.get('namespace', ''), 'cmd_vel')}"
                + (f" · IP {s['ip']}" if s.get('ip') else ''))

    def spin_once(self):
        self.executor.spin_once(timeout_sec=0)

    def close(self):
        try:
            self.cmd_vel.publish(Twist())          # leave the robot stopped
            self.executor.shutdown()
            self.node.destroy_node()
        finally:
            rclpy.shutdown(context=self.context)

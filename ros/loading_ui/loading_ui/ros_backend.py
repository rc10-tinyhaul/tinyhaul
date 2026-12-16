"""ROS 2 side of the control panel.

The window only calls the methods of `RosBackend` and reads its state, so a
backend for the real robots can replace this class later with the same methods
(e.g. the OMX through omx_loading's `omx-station` /load /state /stop).

Topics (same names as loading_sim; the real Pinky bringup uses cmd_vel/odom too):
    /<pinky>/cmd_vel                         geometry_msgs/Twist      out
    /<pinky>/odom                            nav_msgs/Odometry        in
    /<pinky>/camera/image_raw                sensor_msgs/Image        in  [확인 필요: real Pinky topic]
    /<pinky>/trailer/detach, .../attach      std_msgs/Empty           out
    /<pinky>/trailer/state                   std_msgs/String          in
    /<pinky>/lane, /<pinky>/lane/debug_image String (JSON) / Image    in  (sim, loading_lane)
    /<pinky>/lane_follow/enable              std_msgs/Bool            out (sim, loading_lane)
    /<pinky>/lane_follow/state, /<pinky>/lane_score  String (JSON)    in  (sim, loading_lane)
    /omxN/arm_controller/joint_trajectory    trajectory_msgs/JointTrajectory out   (N = 1, 2)
    /omxN/gripper_controller/gripper_cmd     control_msgs/GripperCommand (action)
    /omxN/joint_states                       sensor_msgs/JointState   in
    /omxN/wrist_camera/image_raw             sensor_msgs/Image        in  (sim only for now)
    /omxN/camera_tilt                        std_msgs/Float64         out (rad, + = down)
"""

import json
import math
import time
from dataclasses import dataclass, field

from builtin_interfaces.msg import Duration
from control_msgs.action import GripperCommand
from nav2_msgs.action import NavigateToPose
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image, JointState
from std_msgs.msg import Bool, Empty, Float64, String
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

from .pinky_link import PinkyLink, load_settings, save_settings

ARM_JOINTS = ['joint1', 'joint2', 'joint3', 'joint4', 'joint5']
GRIPPER_JOINT = 'gripper_joint_1'
GRIPPER_OPEN = 1.1      # omx_f_teleop.py gripper_max
GRIPPER_CLOSED = 0.0    # omx_f_teleop.py gripper_min
CAMERA_TILT_RANGE = (-0.3, 1.5)   # loading_sim urdf/omx_f_station.urdf.xacro
CAMERA_TILT_INITIAL = 0.6


@dataclass
class PinkyState:
    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0
    trailer: str = '-'
    cmd: tuple = (0.0, 0.0)          # (linear, angular) currently commanded
    image: object = None             # latest sensor_msgs/Image
    image_time: float = 0.0          # wall time it arrived
    odom_time: float = 0.0           # wall time the last odom arrived (connection check)
    nav: str = ''                    # Nav2 goal status text ('' = no goal yet)
    follow: dict = None              # loading_lane lane_follow state (JSON), sim only
    score: dict = None               # loading_lane lane_score (JSON), sim only
    lane: dict = None                # latest loading_lane result (JSON), sim only
    lane_time: float = 0.0
    lane_image: object = None        # camera image with the found lines drawn
    lane_image_time: float = 0.0


ARMS = ('omx1', 'omx2')     # sim OMX namespaces


@dataclass
class ArmState:
    joints: dict = field(default_factory=dict)
    image: object = None
    image_time: float = 0.0


class RosBackend(Node):
    """sim: every topic on this node. real: each Pinky on its own PinkyLink
    (own domain / peer / namespace, set from the window), the rest stays here."""

    def __init__(self, pinkies, trailer_pinkies, real=False):
        super().__init__('loading_ui')
        self.real = real
        self.pinkies = {}
        self.links = {}
        self.link_settings = load_settings(pinkies) if real else {}
        for name in pinkies:
            st = PinkyState()
            if real:
                self.pinkies[name] = {'state': st, 'cmd_vel': None}
                self.connect_pinky(name, self.link_settings[name], save=False)
                continue
            pub = self.create_publisher(Twist, f'/{name}/cmd_vel', 10)
            self.create_subscription(Odometry, f'/{name}/odom',
                                     lambda m, s=st: self._on_odom(s, m), 10)
            self.create_subscription(Image, f'/{name}/camera/image_raw',
                                     lambda m, s=st: self._on_image(s, m),
                                     qos_profile_sensor_data)
            self.create_subscription(String, f'/{name}/lane',
                                     lambda m, s=st: self._on_lane(s, m), 10)
            self.create_subscription(Image, f'/{name}/lane/debug_image',
                                     lambda m, s=st: self._on_lane_image(s, m),
                                     qos_profile_sensor_data)
            self.create_subscription(String, f'/{name}/lane_follow/state',
                                     lambda m, s=st: self._on_json(s, 'follow', m), 10)
            self.create_subscription(String, f'/{name}/lane_score',
                                     lambda m, s=st: self._on_json(s, 'score', m), 10)
            entry = {'state': st, 'cmd_vel': pub,
                     'follow': self.create_publisher(Bool, f'/{name}/lane_follow/enable', 10),
                     'nav': ActionClient(self, NavigateToPose, f'/{name}/navigate_to_pose'),
                     'nav_goal': None}
            if name in trailer_pinkies:
                entry['detach'] = self.create_publisher(Empty, f'/{name}/trailer/detach', 10)
                entry['attach'] = self.create_publisher(Empty, f'/{name}/trailer/attach', 10)
                self.create_subscription(String, f'/{name}/trailer/state',
                                         lambda m, s=st: setattr(s, 'trailer', m.data), 10)
            self.pinkies[name] = entry

        # both sim OMX arms, same topics under /omx1 and /omx2 (loading_sim config/robots/omxN.yaml)
        self.arms = {}
        for ns in ARMS:
            st = ArmState()
            self.arms[ns] = {
                'state': st,
                'pub': self.create_publisher(JointTrajectory, f'/{ns}/arm_controller/joint_trajectory', 10),
                'gripper': ActionClient(self, GripperCommand, f'/{ns}/gripper_controller/gripper_cmd'),
                'tilt': self.create_publisher(Float64, f'/{ns}/camera_tilt', 10),
            }
            self.create_subscription(JointState, f'/{ns}/joint_states',
                                     lambda m, s=st: s.joints.update(zip(m.name, m.position)), 10)
            self.create_subscription(Image, f'/{ns}/wrist_camera/image_raw',
                                     lambda m, s=st: self._on_image(s, m), qos_profile_sensor_data)
        self.arm = self.arms['omx1']['state']     # the loading arm (map, scenarios)
        self.arm2 = self.arms['omx2']['state']

        # Re-send drive commands at 10 Hz while a button is held.
        self.create_timer(0.1, self._repeat_drive)

    # ---- inputs
    @staticmethod
    def _on_odom(state, msg):
        state.odom_time = time.monotonic()
        state.x = msg.pose.pose.position.x
        state.y = msg.pose.pose.position.y
        q = msg.pose.pose.orientation
        state.yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))

    @staticmethod
    def _on_image(state, msg):
        state.image = msg
        state.image_time = time.monotonic()

    @staticmethod
    def _on_lane(state, msg):
        try:
            state.lane = json.loads(msg.data)
        except ValueError:
            return
        state.lane_time = time.monotonic()

    @staticmethod
    def _on_json(state, attr, msg):
        try:
            setattr(state, attr, json.loads(msg.data))
        except ValueError:
            pass

    def lane_follow(self, name, on):
        """Turn loading_lane's lane_follow on/off for a Pinky (sim)."""
        pub = self.pinkies[name].get('follow')
        if pub is None:
            return False
        if on:
            self.nav_cancel(name)
            self.pinkies[name]['state'].cmd = (0.0, 0.0)
        pub.publish(Bool(data=bool(on)))
        return True

    def following(self, name):
        f = self.pinkies[name]['state'].follow
        return bool(f and f.get('on'))

    @staticmethod
    def _on_lane_image(state, msg):
        state.lane_image = msg
        state.lane_image_time = time.monotonic()

    # ---- real Pinky links
    def connect_pinky(self, name, settings, save=True):
        """(Re)connect one real Pinky. Returns (ok, text)."""
        old = self.links.pop(name, None)
        if old is not None:
            old.close()
        st = self.pinkies[name]['state']
        st.cmd, st.odom_time, st.image = (0.0, 0.0), 0.0, None
        try:
            link = PinkyLink(name, settings,
                             lambda m, s=st: self._on_odom(s, m),
                             lambda m, s=st: self._on_image(s, m))
        except Exception as e:                     # bad domain id etc.
            self.pinkies[name]['cmd_vel'] = None
            return False, f'연결 실패: {e}'
        self.links[name] = link
        self.pinkies[name]['cmd_vel'] = link.cmd_vel
        self.link_settings[name] = dict(settings)
        if save:
            save_settings(self.link_settings)
        return True, link.describe()

    def spin_links(self):
        for link in list(self.links.values()):
            link.spin_once()

    def close_links(self):
        for name in list(self.links):
            self.links.pop(name).close()

    # ---- Pinky
    def drive(self, name, linear, angular):
        if linear or angular:
            self.nav_cancel(name)                  # a person takes over from Nav2
            if self.following(name):
                self.lane_follow(name, False)
        self.pinkies[name]['state'].cmd = (linear, angular)
        self._publish_twist(name, linear, angular)

    def _publish_twist(self, name, linear, angular):
        t = Twist()
        t.linear.x = float(linear)
        t.angular.z = float(angular)
        pub = self.pinkies[name]['cmd_vel']
        if pub is not None:
            pub.publish(t)

    def _repeat_drive(self):
        for name, entry in self.pinkies.items():
            lin, ang = entry['state'].cmd
            if lin or ang:
                self._publish_twist(name, lin, ang)

    def trailer(self, name, attach):
        self.pinkies[name]['attach' if attach else 'detach'].publish(Empty())

    # ---- OMX
    def move_arm(self, positions, seconds, arm='omx1'):
        traj = JointTrajectory()
        traj.joint_names = ARM_JOINTS
        pt = JointTrajectoryPoint()
        pt.positions = [float(p) for p in positions]
        pt.time_from_start = Duration(sec=int(seconds), nanosec=int((seconds % 1) * 1e9))
        traj.points = [pt]
        self.arms[arm]['pub'].publish(traj)

    def set_gripper(self, position, arm='omx1'):
        client = self.arms[arm]['gripper']
        if not client.server_is_ready():
            self.get_logger().warn(f'{arm} gripper action server not ready')
            return False
        goal = GripperCommand.Goal()
        goal.command.position = float(position)
        goal.command.max_effort = 10.0
        client.send_goal_async(goal)
        return True

    def set_camera_tilt(self, radians, arm='omx1'):
        lo, hi = CAMERA_TILT_RANGE
        self.arms[arm]['tilt'].publish(Float64(data=max(lo, min(hi, float(radians)))))

    def arm_positions(self, arm='omx1'):
        return [self.arms[arm]['state'].joints.get(j, 0.0) for j in ARM_JOINTS]

    # ---- all
    # ---- Nav2 (sim, loading_bringup nav:=true)
    def nav_ready(self, name):
        client = self.pinkies[name].get('nav')
        return client is not None and client.server_is_ready()

    def nav_goal(self, name, x, y, yaw):
        """Send a NavigateToPose goal in the map (= arena) frame. Returns (ok, text)."""
        entry = self.pinkies[name]
        if not self.nav_ready(name):
            return False, 'Nav2가 없습니다 (nav:=true로 실행)'
        self.nav_cancel(name)
        if self.following(name):
            self.lane_follow(name, False)
        entry['state'].cmd = (0.0, 0.0)
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = 'map'
        goal.pose.header.stamp = self.get_clock().now().to_msg()
        goal.pose.pose.position.x, goal.pose.pose.position.y = float(x), float(y)
        goal.pose.pose.orientation.z = math.sin(yaw / 2.0)
        goal.pose.pose.orientation.w = math.cos(yaw / 2.0)
        st = entry['state']
        st.nav = '목표 보내는 중'

        def feedback(msg):
            st.nav = f'이동 중 · 남은 거리 {msg.feedback.distance_remaining:.2f} m'

        def accepted(future):
            handle = future.result()
            if not handle.accepted:
                st.nav = '목표 거절됨'
                return
            entry['nav_goal'] = handle
            handle.get_result_async().add_done_callback(lambda f: finished(handle, f))

        def finished(handle, future):
            if entry['nav_goal'] is handle:
                entry['nav_goal'] = None
            status = future.result().status          # 4 succeeded, 5 canceled, 6 aborted
            st.nav = {4: '도착', 5: '취소됨', 6: '실패 (경로 없음 또는 막힘)'}.get(status, f'끝 ({status})')

        entry['nav'].send_goal_async(goal, feedback_callback=feedback).add_done_callback(accepted)
        return True, ''

    def nav_cancel(self, name):
        entry = self.pinkies[name]
        handle = entry.get('nav_goal')
        if handle is not None:
            handle.cancel_goal_async()
            entry['nav_goal'] = None

    def stop_all(self):
        """Stop every Pinky and hold the arms where they are."""
        for name in self.pinkies:
            self.nav_cancel(name)
            self.lane_follow(name, False)
            self.drive(name, 0.0, 0.0)
        for ns, a in self.arms.items():
            if a['state'].joints:
                self.move_arm(self.arm_positions(ns), 0.1, ns)

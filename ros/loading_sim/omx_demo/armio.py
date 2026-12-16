"""Small ROS helper for the sim OMX: move joints, gripper, read joints/TF, part poses."""
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import rclpy
import yaml
from builtin_interfaces.msg import Duration
from control_msgs.action import GripperCommand
from rclpy.action import ActionClient
from rclpy.node import Node
from sensor_msgs.msg import JointState
from tf2_ros import Buffer, TransformListener
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

import threading

from gz.msgs10.pose_v_pb2 import Pose_V
from gz.transport13 import Node as GzNode
from gz.msgs10.pose_pb2 import Pose as GzPose
from gz.msgs10.boolean_pb2 import Boolean as GzBool

# Station places come from config/base.yaml (mm; origin = south-west corner of the board), the
# file the world is generated from (scripts/make_base.py).
with open(Path(__file__).resolve().parents[1] / 'config' / 'base.yaml') as _f:
    BASE = yaml.safe_load(_f)
_LOAD = BASE['stations']['load']
# bin turned 90 deg, +x edge flush with the OMX base plate; on the trailer's side of the arm (+y)
# so the carry is a short straight line [사용자 지정, 2026-12-15]
BIN_CENTRE = tuple(v / 1000.0 for v in _LOAD['supply_bin']['centre'])
# trailer body centre when the truck stands at the loading stop (places.load, facing -y)
_STOP = BASE['places']['load']
DOCK = (_STOP[0] / 1000.0 + BASE['truck']['bed_centre'] / 1000.0 * math.cos(math.radians(_STOP[2])),
        _STOP[1] / 1000.0 + BASE['truck']['bed_centre'] / 1000.0 * math.sin(math.radians(_STOP[2])))

# Parts [사용자 지정, 2026-12-15 저녁]: 5 green parts anywhere in the bin (no slots, no white ones);
# a demo moves the one nearest the arm; the round ends when all 5 are in the bed.
N_PARTS = 5
PART_NAMES = [f'part_{i:02d}' for i in range(1, N_PARTS + 1)]
# Where a part centre may go: x +-50, y +-75 mm about BIN_CENTRE, the old 4 x 3 grid's outer slots.
# 30 mm from the inner walls (open fingertips ~49 mm apart clear them, GRIP_OPEN) and reachable
# everywhere [계산].
PART_AREA = (0.050, 0.075)
MIN_GAP = 0.045       # part centres at least this apart: open fingers do not hit a neighbour [계산]
MIN_STEP = 0.010      # distances from the arm base differ by this much: "nearest" is never a tie
# Default layout (world file, pickplace tests): the bin centre and the area's corners (the far +x
# one 10 mm in: at the corner its distance from the arm was 9 mm off the far -x one's)
PART_HOME = dict(zip(PART_NAMES, [
    (BIN_CENTRE[0] + 0.050, BIN_CENTRE[1] - 0.075), (BIN_CENTRE[0] - 0.050, BIN_CENTRE[1] - 0.075),
    BIN_CENTRE,
    (BIN_CENTRE[0] + 0.050, BIN_CENTRE[1] + 0.065), (BIN_CENTRE[0] - 0.050, BIN_CENTRE[1] + 0.075)]))


def base_dist(xy):
    return float(np.hypot(xy[0] - ARM_BASE[0], xy[1] - ARM_BASE[1]))


def layout_ok(xys):
    """Spacing rules above for a list of (x, y)."""
    for i in range(len(xys)):
        for j in range(i):
            if np.hypot(xys[i][0] - xys[j][0], xys[i][1] - xys[j][1]) < MIN_GAP:
                return False
            if abs(base_dist(xys[i]) - base_dist(xys[j])) < MIN_STEP:
                return False
    return True


def random_layout(tries=10000):
    """{name: (x, y, yaw)}: N_PARTS places drawn uniformly over PART_AREA (np.random), yaw over
    one hexagon period (+-30 deg), redrawn until layout_ok."""
    for _ in range(tries):
        xys = []
        for _ in range(N_PARTS):
            for _ in range(200):
                xy = (BIN_CENTRE[0] + np.random.uniform(-PART_AREA[0], PART_AREA[0]),
                      BIN_CENTRE[1] + np.random.uniform(-PART_AREA[1], PART_AREA[1]))
                if layout_ok(xys + [xy]):
                    xys.append(xy)
                    break
            else:
                break
        if len(xys) == N_PARTS:
            yaws = np.random.uniform(-np.pi / 6, np.pi / 6, N_PARTS)
            return {n: (x, y, float(w)) for n, (x, y), w in zip(PART_NAMES, xys, yaws)}
    raise RuntimeError('no part layout found')


def part_yaw(p):
    w, x, y, z = p[3:7]
    return float(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


class Parts:
    """Model poses (x, y, z, qw, qx, qy, qz) from Gazebo's dynamic_pose/info."""
    def __init__(self, world='loading_station'):
        self.lock = threading.Lock()
        self.models = {}
        self.node = GzNode()
        self.node.subscribe(Pose_V, f'/world/{world}/dynamic_pose/info', self._cb)
        # every model's pose (also at rest): only to watch the docked Pinky and trailer
        self.vehicles = {}
        self.node.subscribe(Pose_V, f'/world/{world}/pose/info', self._cb_all)

    VEHICLES = ('pinky1', 'pinky1_trailer')

    def _cb_all(self, msg):
        d = {}
        for p in msg.pose:
            if p.name in self.VEHICLES:
                o = p.orientation
                d[p.name] = np.array([p.position.x, p.position.y, p.position.z, o.w, o.x, o.y, o.z])
        with self.lock:
            self.vehicles.update(d)

    def get_vehicles(self):
        with self.lock:
            return dict(self.vehicles)

    def _cb(self, msg):
        d = {}
        for p in msg.pose:
            if p.name.startswith('part_'):
                o = p.orientation
                d[p.name] = np.array([p.position.x, p.position.y, p.position.z, o.w, o.x, o.y, o.z])
        with self.lock:
            self.models.update(d)

    def get(self):
        with self.lock:
            return dict(self.models)

    def set_pose(self, name, x, y, z, yaw=0.0):
        req = GzPose()
        req.name = name
        req.position.x, req.position.y, req.position.z = x, y, z
        req.orientation.w, req.orientation.z = np.cos(yaw / 2), np.sin(yaw / 2)
        ok, rep = self.node.request('/world/loading_station/set_pose', req, GzPose, GzBool, 2000)
        # a part at rest is not republished on dynamic_pose, so remember where it was put
        with self.lock:
            self.models[name] = np.array([x, y, z, np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)])
        return ok and rep.data

ARM_JOINTS = ['joint1', 'joint2', 'joint3', 'joint4', 'joint5']
ARM_NS = '/omx1'     # config/robots/omx1.yaml namespace: this script drives omx1
# Datasets, weights and logs of this arm: ~/omx_data/omx1/{sim, outputs/train, outputs/eval}.
DATA_ROOT = Path.home() / 'omx_data' / ARM_NS.strip('/')
ARM_BASE = np.array([_LOAD['arm'][0] / 1000.0, _LOAD['arm'][1] / 1000.0, 0.0])   # x, y, z of the base


class Arm(Node):
    def __init__(self):
        super().__init__('arm_script', parameter_overrides=[
            rclpy.parameter.Parameter('use_sim_time', value=True)])
        self.pub = self.create_publisher(JointTrajectory, f'{ARM_NS}/arm_controller/joint_trajectory', 10)
        self.grip = ActionClient(self, GripperCommand, f'{ARM_NS}/gripper_controller/gripper_cmd')
        self.joints = {}
        self.create_subscription(JointState, f'{ARM_NS}/joint_states', self._js, 10)
        self.tf = Buffer()
        self.tfl = TransformListener(self.tf, self)
        self.parts = Parts()

    def _js(self, m):
        self.joints.update(zip(m.name, m.position))

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def spin_for(self, sim_s):
        t0 = self.now()
        while self.now() - t0 < sim_s:
            rclpy.spin_once(self, timeout_sec=0.05)

    def move(self, q, sec):
        t = JointTrajectory()
        t.joint_names = ARM_JOINTS
        p = JointTrajectoryPoint()
        p.positions = [float(v) for v in q]
        p.time_from_start = Duration(sec=int(sec), nanosec=int((sec % 1) * 1e9))
        t.points = [p]
        self.pub.publish(t)

    def gripper(self, pos, effort=10.0):
        if not self.grip.server_is_ready():   # waiting blocks spinning (the recorder would miss frames)
            self.grip.wait_for_server(timeout_sec=5)
        g = GripperCommand.Goal()
        g.command.position = float(pos)
        g.command.max_effort = float(effort)
        self._grip_future = self.grip.send_goal_async(g)

    def q(self):
        return np.array([self.joints.get(j, np.nan) for j in ARM_JOINTS])

    def ee_world(self, frame='end_effector_link'):
        """Tool point in the arm frame (the URDF's world link sits on the arm base)."""
        p = ARM_NS.strip('/') + '/'
        t = self.tf.lookup_transform(p + 'world', p + frame, rclpy.time.Time())
        v = t.transform.translation
        return np.array([v.x, v.y, v.z])


def go(arm, q, sec=1.0, tol_deg=1.5, timeout=8.0, resend=True):
    """Command q (unless resend=False: already sent) and spin until every joint is within
    tol_deg (sim time timeout)."""
    q = np.asarray(q, float)
    if resend:
        arm.move(q, sec)
    t0 = arm.now()
    while arm.now() - t0 < timeout:
        rclpy.spin_once(arm, timeout_sec=0.05)
        if np.all(np.abs(np.degrees(arm.q() - q)) < tol_deg):
            return True
    return False

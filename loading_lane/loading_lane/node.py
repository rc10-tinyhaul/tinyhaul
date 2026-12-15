"""lane_detector: Pinky front camera -> lane position.

    ros2 run loading_lane lane_detector --ros-args -p robot:=pinky1
    ros2 run loading_lane lane_detector --ros-args -p robot:=pinky1 -p truth:=true -p log:=/tmp/lane.csv

Topics (robot = pinky1)
    /pinky1/camera/image_raw     sensor_msgs/Image        in
    /pinky1/camera/camera_info   sensor_msgs/CameraInfo   in  (focal length, if published)
    /pinky1/lane                 std_msgs/String          out JSON, fields in detect.py
    /pinky1/lane/debug_image     sensor_msgs/Image        out camera image + found lines (rgb8)

truth:=true (sim only) adds the pose-based answer from Gazebo to the JSON
("truth": {lane, offset_m, heading_rad at the robot; centre_ahead_m, angle_ahead_rad,
lane_ahead at the look-ahead point}) and, with log:=FILE, writes both to a CSV for comparison.
"""

import csv
import json
import math
import time

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo, Image
from std_msgs.msg import String

from .camera import SIM_TILT_DEG, Camera, mount_pose
from .detect import LaneDetector
from .track import lane_truth, lane_truth_ahead

CSV_FIELDS = ['t', 'confidence', 'ahead_m', 'centre_ahead_m', 'angle_ahead_rad', 'offset_m',
              'heading_rad', 'curvature_1pm', 'left_m', 'right_m',
              'truth_lane', 'truth_centre_ahead_m', 'truth_angle_ahead_rad', 'truth_lane_ahead',
              'truth_offset_m', 'truth_heading_rad', 'x', 'y', 'yaw']


class LaneNode(Node):
    def __init__(self):
        super().__init__('lane_detector')
        self.robot = self.declare_parameter('robot', 'pinky1').value
        self.scale = float(self.declare_parameter('scale', 0.5).value)
        self.tilt_deg = float(self.declare_parameter('tilt_deg', SIM_TILT_DEG).value)
        self.period = 1.0 / float(self.declare_parameter('rate', 10.0).value)
        self.debug = bool(self.declare_parameter('debug_image', True).value)
        truth = bool(self.declare_parameter('truth', False).value)
        log = self.declare_parameter('log', '').value

        self.detector = None
        self.size = None
        self.info_k = None
        self.last = 0.0

        self.poses = None
        if truth:
            try:
                from loading_ui.sim_poses import SimPoses
                self.poses = SimPoses()
            except ImportError:
                self.get_logger().warn('truth:=true needs loading_ui (Gazebo poses); ignored')
        self.csv = None
        if log:
            f = open(log, 'w', newline='')
            self.csv = (f, csv.DictWriter(f, CSV_FIELDS))
            self.csv[1].writeheader()

        base = f'/{self.robot}'
        self.create_subscription(Image, f'{base}/camera/image_raw', self.on_image,
                                 qos_profile_sensor_data)
        self.create_subscription(CameraInfo, f'{base}/camera/camera_info', self.on_info,
                                 qos_profile_sensor_data)
        self.pub = self.create_publisher(String, f'{base}/lane', 10)
        self.debug_pub = self.create_publisher(Image, f'{base}/lane/debug_image', 1)
        self.get_logger().info(f'{base}/camera/image_raw -> {base}/lane (tilt {self.tilt_deg} deg)')

    def on_info(self, msg):
        if msg.k[0] > 0 and self.info_k is None:
            self.info_k = (msg.width, msg.height, msg.k[0], msg.k[4], msg.k[2], msg.k[5])
            self.detector = None            # rebuild with the real focal length

    def make_detector(self, width, height):
        cam_x, cam_z = mount_pose(self.tilt_deg)
        cam = Camera(width, height, cam_x=cam_x, cam_z=cam_z, tilt=math.radians(self.tilt_deg))
        if self.info_k and self.info_k[:2] == (width, height):
            cam = Camera(width, height, cam_x=cam_x, cam_z=cam_z, tilt=cam.tilt,
                         fx=self.info_k[2], fy=self.info_k[3], cx=self.info_k[4], cy=self.info_k[5])
        w, h = int(width * self.scale), int(height * self.scale)
        self.size = (w, h)
        self.detector = LaneDetector(cam.scaled(w, h))

    def on_image(self, msg):
        now = time.monotonic()
        if now - self.last < self.period:
            return
        self.last = now
        rgb = to_rgb(msg)
        if rgb is None:
            self.get_logger().warn(f'unsupported encoding {msg.encoding}', once=True)
            return
        if self.detector is None:
            self.make_detector(msg.width, msg.height)
        small = cv2.resize(rgb, self.size, interpolation=cv2.INTER_AREA)
        gray = line_gray(small)
        result, dbg = self.detector.process(gray)
        result['stamp'] = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9

        truth, pose = None, None
        if self.poses is not None:
            pose = self.poses.snapshot()[0].get(self.robot)
            if pose is not None:
                truth = lane_truth(*pose)
                ahead = lane_truth_ahead(*pose, result['ahead_m'])
                if truth is not None and ahead is not None:
                    truth = dict(truth, centre_ahead_m=ahead[0], angle_ahead_rad=ahead[1],
                                 lane_ahead=ahead[2])
                result['truth'] = truth
        self.pub.publish(String(data=json.dumps(result)))
        if self.csv is not None:
            self.write_row(result, truth, pose)

        if self.debug and self.debug_pub.get_subscription_count():
            out = self.detector.draw(small, result, dbg)
            img = Image(header=msg.header, height=out.shape[0], width=out.shape[1],
                        encoding='rgb8', step=out.shape[1] * 3, data=out.tobytes())
            self.debug_pub.publish(img)

    def write_row(self, result, truth, pose):
        row = {k: result.get(k) for k in CSV_FIELDS if k in result}
        row['t'] = result['stamp']
        if truth:
            row.update(truth_lane=truth['lane'], truth_offset_m=truth['offset_m'],
                       truth_heading_rad=truth['heading_rad'],
                       truth_centre_ahead_m=truth.get('centre_ahead_m'),
                       truth_angle_ahead_rad=truth.get('angle_ahead_rad'),
                       truth_lane_ahead=truth.get('lane_ahead'))
        if pose:
            row.update(x=pose[0], y=pose[1], yaw=pose[2])
        self.csv[1].writerow(row)
        self.csv[0].flush()


def line_gray(rgb):
    """Brightest channel per pixel. The lane lines are black, so they stay dark;
    coloured marks (red dimension arrows, blue waiting line, green parking) turn
    bright and are not taken for lines, unlike with a plain gray conversion."""
    return rgb.max(axis=2)


def to_rgb(msg):
    if msg.encoding not in ('rgb8', 'bgr8'):
        return None
    a = np.frombuffer(bytes(msg.data), np.uint8).reshape(msg.height, msg.step)
    a = a[:, :msg.width * 3].reshape(msg.height, msg.width, 3)
    return a if msg.encoding == 'rgb8' else cv2.cvtColor(a, cv2.COLOR_BGR2RGB)


def main():
    rclpy.init()
    node = LaneNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node.csv is not None:
            node.csv[0].close()
        node.destroy_node()
        rclpy.try_shutdown()

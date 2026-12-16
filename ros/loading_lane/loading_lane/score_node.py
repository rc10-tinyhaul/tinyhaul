"""lane_score: grade lane driving from Gazebo's true poses (sim only).

    ros2 run loading_lane lane_score --ros-args -p robot:=pinky1 -p log:=/tmp/score.csv

For the truck and its trailer it measures, every 0.05 s, the smallest gap
between each body and the lines of the lane the truck is in (< 0 = on a line),
and counts laps (counter-clockwise turns around the track centre).

Topics
    /pinky1/lane_score   std_msgs/String (JSON) out
        now:  lane, offset_m, gap_truck_m, gap_trailer_m, touching
        laps: [{lap, lane_time_s, touch_ratio, min_gap_truck_m, min_gap_trailer_m,
                mean_abs_offset_m, max_abs_offset_m}, ...]
A lap's numbers count only the time the truck was on the track (not parking or the
fuel zone). touch_ratio = share of that time with the truck or trailer on a line.
"""

import csv
import json
import math

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

from .track import PINKY_BOX, TRAILER_BOX, box_points, clearance, lane_truth

FIELDS = ['t', 'x', 'y', 'yaw', 'lane', 'offset_m', 'gap_truck_m', 'gap_trailer_m', 'touching']


def compose(a, b):
    ax, ay, at = a
    bx, by, bt = b
    c, s = math.cos(at), math.sin(at)
    return ax + c * bx - s * by, ay + s * bx + c * by, at + bt


class ScoreNode(Node):
    def __init__(self):
        super().__init__('lane_score')
        self.robot = self.declare_parameter('robot', 'pinky1').value
        log = self.declare_parameter('log', '').value
        from loading_ui.sim_poses import SimPoses
        self.poses = SimPoses()
        self.pub = self.create_publisher(String, f'/{self.robot}/lane_score', 10)
        self.csv = None
        if log:
            f = open(log, 'w', newline='')
            self.csv = (f, csv.DictWriter(f, FIELDS))
            self.csv[1].writeheader()
        self.angle = None           # unwrapped angle around the track centre
        self.start_angle = None
        self.laps = []
        self.cur = self.new_lap()
        self.last_t = None
        self.create_timer(0.05, self.tick)

    @staticmethod
    def new_lap():
        return {'time': 0.0, 'touch': 0.0, 'min_truck': 9.0, 'min_trailer': 9.0,
                'abs_off': 0.0, 'max_off': 0.0}

    def tick(self):
        models, body = self.poses.snapshot()
        pose = models.get(self.robot)
        t = self.get_clock().now().nanoseconds * 1e-9
        if pose is None:
            return
        dt = 0.0 if self.last_t is None else max(0.0, t - self.last_t)
        self.last_t = t
        now = {'lane': None}
        truth = lane_truth(*pose)
        if truth is not None:
            lane = truth['lane']
            g_truck = min(clearance(box_points(pose, PINKY_BOX), lane))
            g_trailer = None
            trailer = models.get(f'{self.robot}_trailer')
            if trailer is not None and body is not None:
                g_trailer = min(clearance(box_points(compose(trailer, body), TRAILER_BOX), lane))
            touching = g_truck < 0 or (g_trailer is not None and g_trailer < 0)
            now = {'lane': lane, 'offset_m': truth['offset_m'], 'gap_truck_m': g_truck,
                   'gap_trailer_m': g_trailer, 'touching': touching}
            c = self.cur
            c['time'] += dt
            c['touch'] += dt if touching else 0.0
            c['min_truck'] = min(c['min_truck'], g_truck)
            if g_trailer is not None:
                c['min_trailer'] = min(c['min_trailer'], g_trailer)
            c['abs_off'] += dt * abs(truth['offset_m'])
            c['max_off'] = max(c['max_off'], abs(truth['offset_m']))
            self.count_lap(pose)
        if self.csv is not None:
            self.csv[1].writerow({'t': t, 'x': pose[0], 'y': pose[1], 'yaw': pose[2], **now})
            self.csv[0].flush()
        self.pub.publish(String(data=json.dumps({'now': now, 'laps': self.laps})))

    def count_lap(self, pose):
        a = math.atan2(pose[1], pose[0])
        if self.angle is None:
            self.angle = self.start_angle = a
            return
        d = math.atan2(math.sin(a - self.angle), math.cos(a - self.angle))
        self.angle += d
        if self.angle - self.start_angle >= 2 * math.pi * (len(self.laps) + 1):
            c = self.cur
            lap = {'lap': len(self.laps) + 1, 'lane_time_s': round(c['time'], 1),
                   'touch_ratio': round(c['touch'] / c['time'], 3) if c['time'] else None,
                   'min_gap_truck_m': round(c['min_truck'], 4),
                   'min_gap_trailer_m': round(c['min_trailer'], 4) if c['min_trailer'] < 9 else None,
                   'mean_abs_offset_m': round(c['abs_off'] / c['time'], 4) if c['time'] else None,
                   'max_abs_offset_m': round(c['max_off'], 4)}
            self.laps.append(lap)
            self.get_logger().info(f'lap {lap}')
            self.cur = self.new_lap()


def main():
    rclpy.init()
    node = ScoreNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node.csv is not None:
            node.csv[0].close()
        node.destroy_node()
        rclpy.try_shutdown()

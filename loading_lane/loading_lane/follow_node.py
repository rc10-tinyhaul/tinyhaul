"""lane_follow: drive in the lane with the camera's lane numbers (step 2, rule-based).

    ros2 run loading_lane lane_follow --ros-args -p robot:=pinky1
    ros2 topic pub --once /pinky1/lane_follow/enable std_msgs/msg/Bool "{data: true}"

Starts disabled; the panel's 차선 주행 button (or the topic above) turns it on.
While on it owns /pinky1/cmd_vel. It stops and turns itself off when the lane is
lost for max_lost_s, and sends one zero command whenever it is turned off.

Topics (robot = pinky1)
    /pinky1/lane                 std_msgs/String (JSON)  in   from lane_detector
    /pinky1/lane_follow/enable   std_msgs/Bool           in
    /pinky1/cmd_vel              geometry_msgs/Twist     out  (only while on)
    /pinky1/lane_follow/state    std_msgs/String (JSON)  out  {on, state, v, w, centre_ahead_m, ahead_m, curvature_1pm}
"""

import json

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from std_msgs.msg import Bool, String

from .follow import FollowParams, LaneFollower


class FollowNode(Node):
    def __init__(self):
        super().__init__('lane_follow')
        self.robot = self.declare_parameter('robot', 'pinky1').value
        p = FollowParams()
        for name in vars(p):
            setattr(p, name, float(self.declare_parameter(name, getattr(p, name)).value))
        self.follower = LaneFollower(p)
        self.on = False
        base = f'/{self.robot}'
        self.cmd = self.create_publisher(Twist, f'{base}/cmd_vel', 10)
        self.state_pub = self.create_publisher(String, f'{base}/lane_follow/state', 10)
        self.create_subscription(String, f'{base}/lane', self.on_lane, 10)
        self.create_subscription(Bool, f'{base}/lane_follow/enable', self.on_enable, 10)
        self.create_timer(0.05, self.tick)
        self.last_v = self.last_w = 0.0

    def on_enable(self, msg):
        if msg.data and not self.on:
            self.follower.reset(self.now())
            self.get_logger().info('lane follow on')
        if not msg.data and self.on:
            self.send(0.0, 0.0)
            self.get_logger().info('lane follow off')
        self.on = bool(msg.data)

    def on_lane(self, msg):
        try:
            lane = json.loads(msg.data)
        except ValueError:
            return
        self.follower.update(lane, self.now())

    def now(self):
        # node clock: Gazebo's time with use_sim_time (the sim may run slower than
        # real time, and the lost-lane limits are meant in the robot's time)
        return self.get_clock().now().nanoseconds * 1e-9

    def send(self, v, w):
        t = Twist()
        t.linear.x, t.angular.z = float(v), float(w)
        self.cmd.publish(t)
        self.last_v, self.last_w = v, w

    def tick(self):
        state = 'off'
        if self.on:
            v, w = self.follower.command(self.now())
            state = self.follower.state
            self.send(v, w)
            if state == 'lost':
                self.on = False
                self.get_logger().warn('lane lost: stopped, lane follow off')
        est = self.follower.est or (None, None, None)
        self.state_pub.publish(String(data=json.dumps({
            'on': self.on, 'state': state, 'v': self.last_v, 'w': self.last_w,
            'centre_ahead_m': est[0], 'ahead_m': est[1], 'curvature_1pm': est[2]})))


def main():
    rclpy.init()
    node = FollowNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node.on:
            node.send(0.0, 0.0)
        node.destroy_node()
        rclpy.try_shutdown()

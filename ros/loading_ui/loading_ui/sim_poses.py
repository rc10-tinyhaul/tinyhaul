"""World poses straight from Gazebo (sim mode only).

The ROS bridge drops entity names from Pose_V, so this reads the Gazebo topic
with Gazebo's own Python bindings. In dynamic_pose/info, model poses are in the
world frame and link poses are relative to their model.
"""

import math
import threading


def _yaw(q):
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))


class SimPoses:
    def __init__(self, world='loading_station'):
        self._lock = threading.Lock()
        self._models = {}
        self._trailer_bodies = {}
        self.ok = False
        try:
            from gz.msgs10.pose_v_pb2 import Pose_V
            from gz.transport13 import Node
        except ImportError:
            return
        self._node = Node()      # keep a reference, or the subscription ends
        self.ok = self._node.subscribe(Pose_V, f'/world/{world}/dynamic_pose/info',
                                       self._on_poses)

    def _on_poses(self, msg):
        models, bodies = {}, []
        for p in msg.pose:
            pose = (p.position.x, p.position.y, _yaw(p.orientation))
            if p.name == 'body':                 # each trailer's only link named body
                bodies.append(pose)
            elif p.name in ('omx1', 'omx2') or p.name.startswith(('pinky', 'part_')):
                models[p.name] = pose
        with self._lock:
            self._models = models
            # models come first, then every model's links in the same order: the k-th body is the k-th trailer's
            trailers = [n for n in models if n.endswith('_trailer')]
            if bodies and len(bodies) == len(trailers):
                self._trailer_bodies = dict(zip(trailers, bodies))

    def snapshot(self):
        """(models {name: (x, y, yaw)}, {trailer model: its body pose relative to the model})."""
        with self._lock:
            return dict(self._models), dict(self._trailer_bodies)

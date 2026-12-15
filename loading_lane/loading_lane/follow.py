"""Lane keeping from the detector's numbers. No ROS here.

Rule-based baseline (step 2). Step 3 (reinforcement learning) replaces or corrects
the steering of this controller, and is compared with it.

Pure pursuit on the lane centre at the look-ahead point (ahead_m, centre_ahead_m),
the one thing the camera measures well (its nearest floor is ~0.16 m ahead, so the
lane beside the robot is only an estimate):

    curvature  k = 2 c / (L^2 + c^2)       c = centre_ahead_m, L = ahead_m
    w          = v k  (+ target_offset shifts the point sideways)

If the robot is on the lane centre and heading along it, the arc through the robot
and the look-ahead point is the lane itself, so this does not cut bends.

    filter    a running estimate of c; frames whose c jumps by more than max_jump
              with only one line seen are skipped (probably the next lane); the last
              estimate is held through short gaps; after max_lost_s the robot stops
    start     the first estimate comes from a frame with both lines, or from
              start_frames one-line frames in a row that agree within max_jump
              (one line alone may be a mark on the floor taken for a line)
    speed     v = speed / (1 + slowdown * |curvature seen ahead|)
"""

from dataclasses import dataclass


@dataclass
class FollowParams:
    speed: float = 0.08           # m/s on straights
    slowdown: float = 0.15        # v = speed / (1 + slowdown * |k|)
    max_angular: float = 1.5      # rad/s
    max_jump: float = 0.06        # m, a centre this far from the estimate is another lane
    smooth: float = 0.6           # 0..1, weight of a new frame in the estimate
    max_lost_s: float = 1.0       # s without a usable frame -> stop
    target_offset: float = 0.0    # m, + = drive left of the lane centre
    start_frames: int = 3         # one-line frames that must agree before the first estimate


class LaneFollower:
    def __init__(self, params=None):
        self.p = params or FollowParams()
        self.est = None           # (centre_ahead, ahead, curvature)
        self.last_good = None
        self.state = 'idle'
        self.pending = []         # one-line frames before the first estimate
        self.started = None

    def reset(self, now=None):
        """Forget the lane (when turned on). Until the first estimate the robot waits,
        and gives up as lost after max_lost_s."""
        self.est, self.last_good, self.state, self.pending = None, None, 'idle', []
        self.started = now

    def update(self, lane, now):
        """Feed one detector result (dict). Returns True when it was used."""
        if lane is None or lane.get('centre_ahead_m') is None or lane.get('confidence', 0) <= 0:
            return False
        meas = (lane['centre_ahead_m'], lane['ahead_m'], lane.get('curvature_1pm') or 0.0)
        if self.est is None and lane.get('confidence', 0) < 1.0:
            self.pending = [m for m in self.pending if abs(m[0] - meas[0]) <= self.p.max_jump]
            self.pending.append(meas)
            if len(self.pending) < int(self.p.start_frames):
                return False
            meas = tuple(sum(v) / len(v) for v in zip(*self.pending))
        if self.est is not None and abs(meas[0] - self.est[0]) > self.p.max_jump:
            if lane.get('confidence', 0) < 1.0:
                return False
        a = self.p.smooth if self.est is not None else 1.0
        self.est = meas if self.est is None else tuple(
            (1 - a) * e + a * m for e, m in zip(self.est, meas))
        self.last_good = now
        return True

    def command(self, now):
        """(linear, angular) to send now; self.state is 'wait', 'follow', 'hold' or 'lost'."""
        if self.est is None and self.started is not None and now - self.started <= self.p.max_lost_s:
            self.state = 'wait'
            return 0.0, 0.0
        if self.est is None or self.last_good is None or now - self.last_good > self.p.max_lost_s:
            self.state = 'lost'
            return 0.0, 0.0
        self.state = 'follow' if now - self.last_good < 0.3 else 'hold'
        centre, ahead, curvature = self.est
        p = self.p
        c = centre + p.target_offset
        v = p.speed / (1.0 + p.slowdown * abs(curvature))
        k = 2.0 * c / (ahead * ahead + c * c)
        w = max(-p.max_angular, min(p.max_angular, v * k))
        if self.state == 'hold':
            v *= 0.5
            w *= 0.5
        return v, w

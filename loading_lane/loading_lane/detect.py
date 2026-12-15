"""Black lane lines -> where the robot is in its lane. No ROS here.

    image (camera) --remap--> bird's-eye floor grid --dark runs--> line points
    --follow from near to far--> left / right line --fit--> offset, heading

Output (robot frame, metres / radians). The camera's nearest floor is about 0.16 m
ahead, so the lane is MEASURED at a look-ahead point and only ESTIMATED at the robot:
    ahead_m          look-ahead distance (0.22)
    centre_ahead_m   lane centre at the look-ahead, sideways, + = left of the robot's heading
    angle_ahead_rad  lane direction there, + = lane turns/points left of the robot
    heading_rad      estimate: robot heading minus lane direction at the robot, + = left
    curvature_1pm    lane curvature ahead (arc fit), + = turns left; rough near bends
    offset_m         estimate: robot centre minus lane centre at the robot, + = left,
                     following the lane back from the look-ahead along the curvature
    left_m/right_m   each line's sideways position at the look-ahead
    clear_left_m / clear_right_m
                     estimated gap between the body side and the line edge (< 0 = on it)
    width_m        measured line-to-line distance when both lines were found
    confidence     1 both lines agree, 0.5 one line (or two that disagree: the nearer is used), 0 none
"""

import math
from dataclasses import dataclass

import cv2
import numpy as np

from .camera import Grid, birdseye_maps

LINE_PITCH = 0.190      # [문서] arena: line centre to line centre
LINE_WIDTH = 0.020      # [문서]
ROBOT_HALF_WIDTH = 0.065  # [문서] Pinky 130 mm


@dataclass
class Params:
    # a line pixel is darker than dark_max and than dark_ratio x the floor's median.
    # In Gazebo the lines are ~0, the floor ~200 and the gray arrows printed in the
    # lanes ~100 (taken for a line with 110 / 0.6), so the cut sits between them [실물 확인 필요]
    dark_max: int = 70
    dark_ratio: float = 0.35
    run_min: float = 0.008       # accepted dark run width on the floor [m]
    run_max: float = 0.050
    follow_tol: float = 0.015    # max sideways jump between neighbouring rows [m]
    max_gap_rows: int = 12       # rows a line may vanish for and still be followed
    seed_max: float = 0.26       # a line must start this close [m]: on a curve the far part of
                                 # the outer line swings across the middle and would be taken
                                 # for the other side's line
    min_points: int = 6
    width_tol: float = 0.040     # |measured pitch - LINE_PITCH| allowed for confidence 1
    ahead: float = 0.22          # m, where the lane is measured (look-ahead point)


class LineFit:
    """One line on the floor as a single arc, in the robot frame (used for drawing and
    for the curvature ahead). The arc is anchored where it crosses x = 0:
        a, angle   y and direction there; curvature 1/m, + = turns left
    Do not use a / angle as the line's place beside the robot: the camera's nearest
    floor is about 0.16 m ahead, and extrapolating back with a free curvature can be off
    by centimetres where a straight runs into a bend. LaneDetector.at() measures the
    lane at the look-ahead distance instead.
    """

    def __init__(self, pts, try_circle=True):
        x, y = pts[:, 0], pts[:, 1]
        self.x_max = float(x.max())
        self.near = float(x.min())
        b, a = np.polyfit(x, y, 1)
        params = np.array([a, math.atan(b), 0.0])
        if try_circle:
            for _ in range(15):
                res = self._residual(params, x, y)
                J = np.empty((len(x), 3))
                for j in range(3):
                    q = params.copy()
                    q[j] += 1e-5
                    J[:, j] = (self._residual(q, x, y) - res) / 1e-5
                step = np.linalg.lstsq(J, -res, rcond=None)[0]
                params += step
                if not np.all(np.isfinite(params)) or np.abs(step).max() < 1e-7:
                    break
        if not (np.all(np.isfinite(params)) and abs(params[1]) < 1.2 and abs(params[2]) < 6.0):
            params = np.array([a, math.atan(b), 0.0])
        self.a, self.angle, self.curvature = (float(v) for v in params)

    @staticmethod
    def _residual(params, x, y):
        a, th, k = params
        c, s = math.cos(th), math.sin(th)
        dy = y - a
        u = x * c + dy * s
        v = -x * s + dy * c
        return 0.5 * k * (u * u + v * v) - v

    def curve(self, length=0.7, n=40):
        """Points (x, y) along the arc from x = 0 onward, for drawing."""
        s = np.linspace(0.0, length, n)
        k, th = self.curvature, self.angle
        if abs(k) < 1e-6:
            xs, ys = s * math.cos(th), self.a + s * math.sin(th)
        else:
            xs = (np.sin(th + k * s) - math.sin(th)) / k
            ys = self.a - (np.cos(th + k * s) - math.cos(th)) / k
        pts = np.stack([xs, ys], axis=1)
        return pts[pts[:, 0] <= self.x_max + 0.05]


def local_line(pts, x_ref, half=0.06):
    """(y, slope, seen_there) of one line at x_ref from its own points around there; None if
    not seen. Falls back to the nearest points (straight, seen_there False) when x_ref itself
    is just out of view."""
    if len(pts) < 4:
        return None
    x, y = pts[:, 0], pts[:, 1]
    win = np.abs(x - x_ref) <= half
    if win.sum() >= 6:
        # a bend term only when points lie on both sides of x_ref (else it extrapolates)
        both_sides = x[win].min() < x_ref - 0.03 and x[win].max() > x_ref + 0.03
        deg = 2 if both_sides else 1
        c = np.polyfit(x[win] - x_ref, y[win], deg)
        return float(c[-1]), float(c[-2]), True
    order = np.argsort(np.abs(x - x_ref))[:10]
    if abs(x[order[0]] - x_ref) > 0.10 or len(order) < 4:
        return None
    b, a = np.polyfit(x[order] - x_ref, y[order], 1)
    return float(a), float(b), False


class LaneDetector:
    def __init__(self, camera, grid=None, params=None):
        self.camera = camera
        self.grid = grid or Grid()
        self.p = params or Params()
        self.map_u, self.map_v, self.valid = birdseye_maps(camera, self.grid)
        self.xs, self.ys = self.grid.xs, self.grid.ys

    # ---- steps
    def birdseye(self, gray):
        return cv2.remap(gray, self.map_u, self.map_v, cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=255)

    def dark_mask(self, bev):
        floor = bev[self.valid]
        if floor.size == 0:
            return np.zeros_like(self.valid)
        thr = min(self.p.dark_max, self.p.dark_ratio * float(np.median(floor)))
        return (bev < thr) & self.valid

    def runs(self, mask):
        """Per row: centres (y) of dark runs with a line-like width."""
        step = self.grid.step
        n = mask.shape[1]
        rows = []
        for i in range(mask.shape[0]):
            row = mask[i].astype(np.int8)
            edges = np.flatnonzero(np.diff(np.concatenate(([0], row, [0]))))
            starts, ends = edges[0::2], edges[1::2]
            widths = (ends - starts) * step
            ok = (widths >= self.p.run_min) & (widths <= self.p.run_max)
            # a run that ends at the edge of the camera's view may be a cut-off line,
            # and its centre would be off: keep only runs with seen floor on both sides
            valid = self.valid[i]
            before = valid[np.maximum(starts - 1, 0)] & (starts > 0)
            after = valid[np.minimum(ends, n - 1)] & (ends < n)
            ok &= before & after
            centres = (starts[ok] + ends[ok] - 1) / 2.0
            rows.append(self.grid.y_max - centres * step)
        return rows

    def follow(self, rows, side):
        """Points of the line nearest the robot on one side, followed from near to far."""
        pts, gap, slope = [], 0, 0.0
        for i in range(len(rows) - 1, -1, -1):          # last row = nearest
            ys = rows[i]
            if not pts:
                if self.xs[i] > self.p.seed_max:
                    break
                cand = ys[ys >= 0] if side == 'left' else ys[ys < 0]
                if cand.size:
                    pts.append((self.xs[i], cand.min() if side == 'left' else cand.max()))
                continue
            gap += 1
            x0, y0 = pts[-1]
            guess = y0 + slope * (self.xs[i] - x0)
            if ys.size:
                j = np.argmin(np.abs(ys - guess))
                if abs(ys[j] - guess) <= self.p.follow_tol + 0.002 * gap:
                    pts.append((self.xs[i], ys[j]))
                    if len(pts) >= 6:
                        (xa, ya), (xb, yb) = pts[-6], pts[-1]
                        slope = (yb - ya) / (xb - xa)
                    gap = 0
                    continue
            if gap > self.p.max_gap_rows:
                break
        return np.array(pts).reshape(-1, 2)

    @staticmethod
    def untangle(left, right):
        """Both sides may end up on one line (a line crossing in front of the robot, or a
        track that jumped). The side that started on it later did not own it: drop that
        side; when they started together, cut both where they meet."""
        if not len(left) or not len(right):
            return left, right
        rl = {round(x, 4): y for x, y in right}
        for x, y in left:
            yr = rl.get(round(x, 4))
            if yr is None or abs(y - yr) >= 0.03:
                continue
            empty = left[:0]
            if left[0, 0] > right[0, 0] + 0.02:
                return empty, right
            if right[0, 0] > left[0, 0] + 0.02:
                return left, empty
            return left[left[:, 0] < x], right[right[:, 0] < x]
        return left, right

    def fit(self, pts):
        if len(pts) < self.p.min_points:
            return None
        long_enough = len(pts) >= 3 * self.p.min_points and np.ptp(pts[:, 0]) > 0.10
        return LineFit(pts, try_circle=long_enough)

    # ---- all together
    def process(self, gray):
        """gray: HxW uint8 at the camera's resolution. Returns (result dict, debug dict)."""
        bev = self.birdseye(gray)
        mask = self.dark_mask(bev)
        rows = self.runs(mask)
        left, right = self.untangle(self.follow(rows, 'left'), self.follow(rows, 'right'))
        pts = {'left': left, 'right': right}
        fits = {side: self.fit(pts[side]) for side in pts}
        return self.summarise(pts, fits), {'bev': bev, 'mask': mask, 'points': pts, 'fits': fits}

    def summarise(self, pts, fits):
        p, half = self.p, LINE_PITCH / 2.0
        xr = p.ahead
        r = {'confidence': 0.0, 'ahead_m': xr, 'centre_ahead_m': None, 'angle_ahead_rad': None,
             'offset_m': None, 'heading_rad': None, 'curvature_1pm': None,
             'left_m': None, 'right_m': None, 'width_m': None,
             'clear_left_m': None, 'clear_right_m': None}
        lines = {side: local_line(pts[side], xr) if fits[side] is not None else None
                 for side in ('left', 'right')}
        left, right = lines['left'], lines['right']
        if left is not None:
            r['left_m'] = left[0]
        if right is not None:
            r['right_m'] = right[0]
        if left is not None and right is not None:
            slope = (left[1] + right[1]) / 2.0
            width = (left[0] - right[0]) / math.sqrt(1.0 + slope * slope)
            r['width_m'] = float(width)
            if abs(width - LINE_PITCH) > p.width_tol:
                # one of them is wrong; the line seen closer to the robot is the safer one
                if pts['left'][:, 0].min() <= pts['right'][:, 0].min():
                    right = None
                else:
                    left = None
        if left is None and right is None:
            return r
        if left is not None and right is not None:
            centre = (left[0] + right[0]) / 2.0
            # a line seen only beyond the look-ahead gives its slope from farther on,
            # maybe already in a bend: take the direction from lines seen right there
            seen = [l for l in (left, right) if l[2]] or [left, right]
            slope = sum(l[1] for l in seen) / len(seen)
            r['confidence'] = 1.0
        else:
            y, slope, _ = left if left is not None else right
            shift = half * math.sqrt(1.0 + slope * slope)      # half a lane, measured along y
            centre = y - shift if left is not None else y + shift
            r['confidence'] = 0.5
        alpha = math.atan(slope)
        # lane centre curvature from each line's: on a bend the lines are concentric
        # with the centre, a line delta to its left has radius 1/k_c - delta
        ks = []
        for side, line, delta in (('left', left, half), ('right', right, -half)):
            if line is not None:
                kl = fits[side].curvature
                ks.append(kl / max(1.0 + delta * kl, 0.2))
        k = sum(ks) / len(ks)
        r['centre_ahead_m'] = float(centre)
        r['angle_ahead_rad'] = float(alpha)
        r['curvature_1pm'] = float(k)
        # estimate at the robot: follow the lane centre back from the look-ahead point
        # along an arc of the curvature seen ahead (on lane 1 a straight line back would
        # be ~6 cm off; near a straight/bend joint the curvature is rough)
        kc = max(-4.0, min(4.0, k))
        d = xr / max(math.cos(alpha), 0.3)               # arc length back, about
        a0 = alpha - kc * d                              # lane direction at the robot
        if abs(kc) > 1e-6:
            x0 = xr - (math.sin(alpha) - math.sin(a0)) / kc
            y0 = centre + (math.cos(alpha) - math.cos(a0)) / kc
        else:
            x0, y0 = xr - d * math.cos(alpha), centre - d * math.sin(alpha)
        y0 -= x0 * math.tan(a0)                          # slide to x = 0 along the lane
        r['heading_rad'] = float(-a0)
        r['offset_m'] = float(-y0 * math.cos(a0))
        edge = half - LINE_WIDTH / 2 - ROBOT_HALF_WIDTH
        r['clear_left_m'] = float(edge - r['offset_m'])
        r['clear_right_m'] = float(edge + r['offset_m'])
        return r

    # ---- drawing
    def draw(self, rgb, result, debug):
        """Lines and numbers on a copy of the RGB camera image (same size)."""
        out = rgb.copy()
        xs = np.linspace(self.grid.x_min, self.grid.x_max, 30)
        colours = {'left': (80, 220, 80), 'right': (255, 160, 60)}
        curves = {}
        for side, f in debug['fits'].items():
            if f is not None:
                curves[side] = f.curve()
                self._polyline(out, curves[side][:, 0], curves[side][:, 1], colours[side])
        if len(curves) == 2:
            n = min(len(c) for c in curves.values())
            centre = (curves['left'][:n] + curves['right'][:n]) / 2.0
            self._polyline(out, centre[:, 0], centre[:, 1], (0, 220, 255))
        if result['centre_ahead_m'] is not None:          # the look-ahead point
            u, v, front = self.camera.project([result['ahead_m']], [result['centre_ahead_m']])
            if front[0]:
                sx, sy = out.shape[1] / self.camera.width, out.shape[0] / self.camera.height
                cv2.circle(out, (int(u[0] * sx), int(v[0] * sy)), max(4, out.shape[1] // 100),
                           (0, 220, 255), -1)
        scale = out.shape[1] / 640.0
        text = 'no lines'
        if result['offset_m'] is not None:
            text = (f"ahead {result['centre_ahead_m'] * 100:+.1f}cm  "
                    f"head {math.degrees(result['heading_rad']):+.1f}deg  "
                    f"conf {result['confidence']:.1f}")
        cv2.putText(out, text, (int(10 * scale), int(28 * scale)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7 * scale, (255, 40, 40), max(1, int(2 * scale)))
        # bird's-eye mask in the top right corner
        mask = (debug['mask'] * 255).astype(np.uint8)
        inset = cv2.cvtColor(mask, cv2.COLOR_GRAY2RGB)
        h = int(out.shape[0] * 0.35)
        w = int(h * inset.shape[1] / inset.shape[0])
        out[0:h, -w:] = cv2.resize(inset, (w, h), interpolation=cv2.INTER_NEAREST)
        return out

    def _polyline(self, img, xs, ys, colour):
        cam = self.camera
        u, v, front = cam.project(xs, ys)
        sx, sy = img.shape[1] / cam.width, img.shape[0] / cam.height
        ok = front & np.isfinite(u) & np.isfinite(v)
        pts = np.stack([u * sx, v * sy], axis=1)[ok].astype(np.int32)
        if len(pts) > 1:
            cv2.polylines(img, [pts], False, colour, max(2, img.shape[1] // 320))

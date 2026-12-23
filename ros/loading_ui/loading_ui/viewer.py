"""Top-down 2D view of the station: Pinkies, trailer, parts and the OMX arm."""

import math

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import QWidget

from . import layout as L
from .ros_backend import ARM_JOINTS, GRIPPER_JOINT, GRIPPER_OPEN

MARGIN = 0.05
VIEW = (L.AREA[0] - MARGIN, L.AREA[1] + MARGIN,      # x min, x max, y min, y max shown
        L.AREA[2] - MARGIN, L.AREA[3] + MARGIN)
GRID = 0.5


def _load_map():
    """SVG renderer for the arena drawing, or None if the package/file is missing."""
    import os
    try:
        from ament_index_python.packages import get_package_share_directory
        path = os.path.join(get_package_share_directory(L.MAP_SVG[0]), L.MAP_SVG[1])
    except Exception:
        return None
    r = QSvgRenderer(path)
    return r if r.isValid() else None

C_FLOOR = QColor('#e6e6e6')
C_BOARD = QColor('#d9cdb3')
C_DOCK = QColor('#f2d04b')
C_DOCK_IN = QColor('#f29b38')
C_BIN = QColor('#d32f2f')
C_PINKY = {'pinky1': QColor('#ec6fa6'), 'pinky2': QColor('#9c7bd1')}
C_TRAILER = QColor('#8c8c99')
C_BED = QColor('#2f5bb7')
C_GREEN = QColor('#2e9e44')
C_WHITE = QColor('#fafafa')
C_ARM = QColor('#37474f')


def compose(a, b):
    """2D pose a * b."""
    ax, ay, at = a
    bx, by, bt = b
    c, s = math.cos(at), math.sin(at)
    return (ax + c * bx - s * by, ay + s * bx + c * by, at + bt)


def arm_points(base, joints):
    """Top-down points of the OMX chain: joint1, joint2, joint3, joint4, joint5, tip."""
    q = [joints.get(j, 0.0) for j in ARM_JOINTS]
    r, z, pitch = 0.0, L.OMX_J1[1], 0.0
    pts_r = [0.0]
    for i, (dr, dz) in enumerate(L.OMX_LINKS):
        if i in (1, 2, 3):
            pitch += q[i]            # joint2..joint4 pitch about y; joint5 only rolls
        c, s = math.cos(pitch), math.sin(pitch)
        r += c * dr + s * dz
        z += -s * dr + c * dz
        pts_r.append(r)
    j1 = compose(base, (L.OMX_J1[0], 0.0, q[0]))
    return [compose(j1, (pr, 0.0, 0.0))[:2] for pr in pts_r]


ZOOM_STEP = 1.2               # per wheel notch
ZOOM_MIN, ZOOM_MAX = 0.5, 8.0

class StationView(QWidget):
    def __init__(self, backend, pinkies, sim_poses=None):
        super().__init__()
        self.backend, self.pinkies, self.sim = backend, pinkies, sim_poses
        self.setMinimumSize(420, 320)
        self.map = _load_map()
        # wheel = zoom about the cursor, left drag = pan, double click = fit again
        self.zoom, self.pan = 1.0, QPointF(0.0, 0.0)
        self._drag = None
        self.setCursor(Qt.OpenHandCursor)

    # ---- world <-> screen
    def _setup(self):
        x0, x1, y0, y1 = VIEW
        k = min(self.width() / (x1 - x0), self.height() / (y1 - y0))
        ox = (self.width() - k * (x1 - x0)) / 2 - k * x0
        oy = (self.height() + k * (y1 - y0)) / 2 + k * y0
        # fit view, then scaled by zoom about the widget centre and shifted by pan
        cx, cy = self.width() / 2, self.height() / 2
        self.k = k * self.zoom
        self.ox = cx + (ox - cx) * self.zoom + self.pan.x()
        self.oy = cy + (oy - cy) * self.zoom + self.pan.y()

    # ---- mouse: zoom and pan
    def wheelEvent(self, e):
        z = min(ZOOM_MAX, max(ZOOM_MIN, self.zoom * ZOOM_STEP ** (e.angleDelta().y() / 120)))
        m = e.pos()
        c = QPointF(self.width() / 2, self.height() / 2)
        # keep the world point under the cursor where it is
        self.pan = (QPointF(m) - c) - (QPointF(m) - c - self.pan) * (z / self.zoom)
        self.zoom = z
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = (QPointF(e.pos()), QPointF(self.pan))
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            start, pan0 = self._drag
            self.pan = pan0 + QPointF(e.pos()) - start
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = None
            self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, e):
        self.zoom, self.pan = 1.0, QPointF(0.0, 0.0)
        self.update()

    def P(self, x, y):
        return QPointF(self.ox + self.k * x, self.oy - self.k * y)

    def _rect(self, p, cx, cy, sx, sy, pen, brush):
        p.setPen(pen)
        p.setBrush(brush)
        p.drawRect(QRectF(self.P(cx - sx / 2, cy + sy / 2), self.P(cx + sx / 2, cy - sy / 2)))

    def _poly(self, p, pose, pts, pen, brush):
        p.setPen(pen)
        p.setBrush(brush)
        p.drawPolygon(QPolygonF([self.P(*compose(pose, (x, y, 0))[:2]) for x, y in pts]))

    # ---- poses
    def _poses(self):
        """{name: (x, y, yaw)}, trailers [(hitch, body, estimated)], source text."""
        if self.sim is not None and self.sim.ok:
            models, body_rel = self.sim.snapshot()
            if models:
                trailers = []
                for name, rel in body_rel.items():
                    if name in models:
                        hitch = models[name]
                        trailers.append((hitch, compose(hitch, rel), False))
                return models, trailers, 'Gazebo 월드 위치'
        poses, trailers = {}, []
        for name in self.pinkies:
            st = self.backend.pinkies[name]['state']
            start = L.PINKY_START.get(name, (0.0, 0.0, 0.0))
            poses[name] = compose(start, (st.x, st.y, st.yaw))
            if name in L.TRUCKS:
                # no trailer sensor: assume it trails straight behind
                hitch = compose(poses[name], (L.PINKY_HITCH_X, 0.0, 0.0))
                trailers.append((hitch, compose(hitch, (-L.TRAILER_HITCH_X, 0.0, 0.0)), True))
        poses['omx1'] = L.ARM_BASE
        return poses, trailers, '주행 기록(odom) + 시작 위치'

    # ---- drawing
    def paintEvent(self, _):
        self._setup()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), C_FLOOR)
        thin = QPen(QColor('#555'), 1)
        none = Qt.NoPen

        # arena drawing (the SVG covers exactly AREA); grid only if it is missing
        ax0, ax1, ay0, ay1 = L.AREA
        area = QRectF(self.P(ax0, ay1), self.P(ax1, ay0))
        p.fillRect(area, QColor('white'))
        if self.map is not None:
            self.map.render(p, area)
        else:
            p.setPen(QPen(QColor('#dddddd'), 1))
            for i in range(1, int(round((ax1 - ax0) / GRID))):
                p.drawLine(self.P(ax0 + i * GRID, ay0), self.P(ax0 + i * GRID, ay1))
            for i in range(1, int(round((ay1 - ay0) / GRID))):
                p.drawLine(self.P(ax0, ay0 + i * GRID), self.P(ax1, ay0 + i * GRID))
        p.setPen(QPen(QColor('#888'), 1, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRect(area)

        dx0, dx1, dy0, dy1 = L.DOCK_BOX
        self._rect(p, (dx0 + dx1) / 2, (dy0 + dy1) / 2, dx1 - dx0, dy1 - dy0,
                   QPen(C_DOCK_IN, 3, Qt.DashLine), Qt.NoBrush)
        self._rect(p, *L.BIN, QPen(C_BIN, 3), Qt.NoBrush)

        poses, trailers, source = self._poses()

        # parts
        hexagon = [(L.PART_RADIUS * math.cos(a * math.pi / 3),
                    L.PART_RADIUS * math.sin(a * math.pi / 3)) for a in range(6)]
        for name, pose in sorted(poses.items()):
            if name.startswith('part_'):
                green = True        # all parts green since 2026-12-15 (loading_sim: 5 green, no white)
                self._poly(p, pose, hexagon, QPen(QColor('#333'), 1),
                           QBrush(C_GREEN if green else C_WHITE))

        # trailers (estimated ones: dashed outline, lighter, labelled)
        hx, hy = L.TRAILER_SIZE[0] / 2, L.TRAILER_SIZE[1] / 2
        ox0, ox1, oy = L.TRAILER_OPEN
        for hitch, body, estimated in trailers:
            front = compose(body, (hx, 0, 0))
            p.setPen(QPen(QColor('#333'), 3))
            p.drawLine(self.P(*hitch[:2]), self.P(*front[:2]))
            outline = QPen(QColor('#333'), 1, Qt.DashLine if estimated else Qt.SolidLine)
            fill = QColor(C_TRAILER)
            bed = QColor(C_BED)
            if estimated:
                fill.setAlpha(120)
                bed.setAlpha(120)
            self._poly(p, body, [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)], outline, QBrush(fill))
            self._poly(p, body, [(ox0, -oy), (ox1, -oy), (ox1, oy), (ox0, oy)], none, QBrush(bed))
            if estimated:
                p.setPen(QColor('#555'))
                p.setFont(QFont('Sans', 7))
                p.drawText(self.P(body[0] + 0.06, body[1]), '추정')

        # pinkies
        x0, x1, y0, y1 = L.PINKY_BODY
        wr, wy = L.PINKY_WHEEL
        for name in self.pinkies:
            if name not in poses:
                continue
            pose = poses[name]
            for side in (-1, 1):
                self._poly(p, pose, [(-wr, side * wy - 0.006), (wr, side * wy - 0.006),
                                     (wr, side * wy + 0.006), (-wr, side * wy + 0.006)],
                           none, QBrush(QColor('#222')))
            self._poly(p, pose, [(x0, y0), (x1, y0), (x1 + 0.012, 0), (x1, y1), (x0, y1)],
                       QPen(QColor('#333'), 1), QBrush(C_PINKY.get(name, QColor('#ccc'))))
            p.setPen(QColor('#000'))
            p.setFont(QFont('Sans', 8, QFont.Bold))
            p.drawText(self.P(pose[0] - 0.06, pose[1] + 0.09), name)

        # arms: the station OMX, and the second sim OMX (/omx2) once it reports joints
        arms = [(self.backend.arm.joints, poses.get('omx1', L.ARM_BASE), 'omx1')]
        arm2 = getattr(self.backend, 'arm2', None)
        if arm2 is not None and (arm2.joints or 'omx2' in poses):
            arms.append((arm2.joints, poses.get('omx2', L.ARM2_BASE), 'omx2'))
        for joints, base, label in arms:
            p.setPen(QPen(QColor('#333'), 1))
            p.setBrush(QBrush(QColor('#90a4ae')))
            p.drawEllipse(self.P(*base[:2]), 0.028 * self.k, 0.028 * self.k)
            pts = arm_points(base, joints)
            p.setPen(QPen(C_ARM, max(3.0, 0.018 * self.k), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(QPolygonF([self.P(*xy) for xy in pts]))
            opening = joints.get(GRIPPER_JOINT, 0.0) / GRIPPER_OPEN
            p.setPen(QPen(QColor('#333'), 1))
            p.setBrush(QBrush(QColor('#4caf50') if opening > 0.5 else QColor('#ff7043')))
            p.drawEllipse(self.P(*pts[-1]), 5, 5)
            if len(arms) > 1:
                p.setPen(QColor('#000'))
                p.setFont(QFont('Sans', 8, QFont.Bold))
                p.drawText(self.P(base[0] - 0.03, base[1] - 0.05), label)

        # legend
        p.setPen(QColor('#333'))
        p.setFont(QFont('Sans', 9))
        w = ax1 - ax0
        p.drawText(8, 16, f'위에서 본 모습 · 바닥 {w * 1000:.0f} × {(ay1 - ay0) * 1000:.0f} mm'
                   f' · 위치 출처: {source}')
        p.drawText(8, self.height() - 8, '빨강 테두리 = 공급 상자 · 주황 점선 = 정차 자리(적재구역) · '
                   '팔 끝 점: 초록 열림 / 주황 닫힘 · '
                   '휠 = 확대, 끌기 = 이동, 두 번 클릭 = 처음대로')
        p.end()
